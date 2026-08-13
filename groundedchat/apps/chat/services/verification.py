"""Claim-level verification for answers produced from retained evidence."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from django.conf import settings

from ..providers import StructuredGenerationProvider, StructuredGenerationRequest
from ..providers.gemini import GeminiGenerationProvider

VERDICTS = {"supported", "partially_supported", "unsupported"}
CLAIM_KINDS = {"company_specific", "general_context"}
SUPPORT_VALUES = {"supported", "unsupported", "contradicted"}

VERIFIER_SCHEMA: dict[str, object] = {
    "type": "OBJECT",
    "properties": {
        "verdict": {
            "type": "STRING",
            "enum": ["supported", "partially_supported", "unsupported"],
        },
        "claims": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "claim": {"type": "STRING"},
                    "kind": {
                        "type": "STRING",
                        "enum": ["company_specific", "general_context"],
                    },
                    "support": {
                        "type": "STRING",
                        "enum": ["supported", "unsupported", "contradicted"],
                    },
                    "evidence_ids": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                    },
                },
                "required": ["claim", "kind", "support", "evidence_ids"],
            },
        },
        "citation_issues": {"type": "ARRAY", "items": {"type": "STRING"}},
        "unsupported_company_claims": {
            "type": "ARRAY",
            "items": {"type": "STRING"},
        },
        "notes": {"type": "STRING"},
    },
    "required": [
        "verdict",
        "claims",
        "citation_issues",
        "unsupported_company_claims",
        "notes",
    ],
}


class VerificationFormatError(ValueError):
    """A verifier response did not satisfy the small safe contract."""


@dataclass(frozen=True)
class ClaimFinding:
    claim: str
    kind: str
    support: str
    evidence_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "claim": self.claim,
            "kind": self.kind,
            "support": self.support,
            "evidence_ids": self.evidence_ids,
        }


@dataclass(frozen=True)
class VerificationResult:
    verdict: str
    claims: list[ClaimFinding] = field(default_factory=list)
    citation_issues: list[str] = field(default_factory=list)
    unsupported_company_claims: list[str] = field(default_factory=list)
    notes: str = ""

    @property
    def fully_supported(self) -> bool:
        return self.verdict == "supported" and not self.material_company_issues

    @property
    def material_company_issues(self) -> list[str]:
        issues = list(self.unsupported_company_claims)
        issues.extend(
            finding.claim
            for finding in self.claims
            if finding.kind == "company_specific"
            and finding.support in {"unsupported", "contradicted"}
            and finding.claim not in issues
        )
        return issues

    @property
    def needs_repair(self) -> bool:
        return self.verdict != "supported" or bool(
            self.citation_issues or self.material_company_issues
        )

    def as_metadata(self) -> dict[str, object]:
        return {
            "verdict": self.verdict,
            "claims": [claim.as_dict() for claim in self.claims],
            "citation_issues": self.citation_issues,
            "unsupported_company_claims": self.unsupported_company_claims,
            "notes": self.notes,
        }


def get_verification_provider() -> StructuredGenerationProvider:
    """Use the same external boundary as generation for verifier requests."""
    if getattr(settings, "GROUNDEDCHAT_FAKE_PROVIDER", False):
        from ..providers.fake import BrowserFakeVerifierProvider

        return BrowserFakeVerifierProvider()
    return GeminiGenerationProvider(api_key=settings.GEMINI_API_KEY)


def verify_claims(
    *,
    question: str,
    knowledge_base: str,
    mode: str,
    answer: str,
    answer_status: str,
    citations: list[str],
    evidence: list[dict[str, object]],
    general_context: str = "",
    provider: StructuredGenerationProvider | None = None,
) -> VerificationResult:
    """Ask a bounded structured provider to classify claims against evidence."""
    request = StructuredGenerationRequest(
        prompt=_verification_prompt(
            question=question,
            knowledge_base=knowledge_base,
            mode=mode,
            answer=answer,
            answer_status=answer_status,
            citations=citations,
            evidence=evidence,
            general_context=general_context,
        ),
        model=getattr(settings, "GEMINI_DEFAULT_MODEL", "gemini-3.5-flash-lite"),
        schema=VERIFIER_SCHEMA,
        system_instruction=(
            "You are a narrow grounding verifier, not a chatbot. Inspect only the "
            "question, answer, citations, and supplied evidence. Classify each "
            "factual claim. A fictional company's claim is company_specific and "
            "requires supplied evidence; never use real-world namesakes as support. "
            "Hybrid general context may be supported without a KB citation only when "
            "it is clearly general and separate. Do not reveal hidden reasoning."
        ),
    )
    payload = (provider or get_verification_provider()).generate_structured(request)
    return parse_verification(payload)


def parse_verification(payload: object) -> VerificationResult:
    """Normalize provider JSON and reject unsafe/malformed shapes."""
    if not isinstance(payload, dict):
        raise VerificationFormatError("Verifier response was not an object.")
    verdict = str(payload.get("verdict", "")).strip()
    if verdict not in VERDICTS:
        raise VerificationFormatError("Verifier returned an unknown verdict.")

    raw_claims = payload.get("claims", [])
    if not isinstance(raw_claims, list):
        raise VerificationFormatError("Verifier claims were not a list.")
    claims: list[ClaimFinding] = []
    for raw_claim in raw_claims[:40]:
        if not isinstance(raw_claim, dict):
            raise VerificationFormatError("Verifier returned an invalid claim.")
        kind = str(raw_claim.get("kind", "")).strip()
        support = str(raw_claim.get("support", "")).strip()
        claim = " ".join(str(raw_claim.get("claim", "")).split())
        if not claim or kind not in CLAIM_KINDS or support not in SUPPORT_VALUES:
            raise VerificationFormatError("Verifier returned an invalid claim.")
        raw_ids = raw_claim.get("evidence_ids", [])
        if not isinstance(raw_ids, list):
            raise VerificationFormatError("Verifier evidence IDs were not a list.")
        claims.append(
            ClaimFinding(
                claim=claim,
                kind=kind,
                support=support,
                evidence_ids=[str(item) for item in raw_ids[:12]],
            )
        )

    def clean_list(value: object) -> list[str]:
        if not isinstance(value, list):
            raise VerificationFormatError("Verifier issue list was not a list.")
        return [" ".join(str(item).split()) for item in value[:20] if str(item).strip()]

    return VerificationResult(
        verdict=verdict,
        claims=claims,
        citation_issues=clean_list(payload.get("citation_issues", [])),
        unsupported_company_claims=clean_list(
            payload.get("unsupported_company_claims", [])
        ),
        notes=" ".join(str(payload.get("notes", "")).split())[:500],
    )


def _verification_prompt(
    *,
    question: str,
    knowledge_base: str,
    mode: str,
    answer: str,
    answer_status: str,
    citations: list[str],
    evidence: list[dict[str, object]],
    general_context: str,
) -> str:
    lines = [
        f"Selected knowledge base: {knowledge_base}",
        f"Mode: {mode}",
        f"Question: {question}",
        f"Generated answer status: {answer_status}",
        f"Generated answer:\n{answer}",
        f"Answer citations: {', '.join(citations) or '(none)'}",
    ]
    if general_context:
        lines.append(f"Clearly separated general context:\n{general_context}")
    lines.append("Supplied retained evidence:")
    for item in evidence:
        lines.append(
            f"{item.get('evidence_id')}: {item.get('title')} "
            f"(authority={item.get('authority_rank', 0)}, "
            f"effective={item.get('effective_date', '')})\n{item.get('text', '')}"
        )
    lines.extend(
        [
            "Return only the requested JSON object.",
            "A company_specific claim unsupported by these excerpts is unsupported, even if plausible.",
            "Mark a claim contradicted when the evidence says the premise or claim is false.",
        ]
    )
    return "\n\n".join(lines)


def verification_from_metadata(value: Any) -> VerificationResult | None:
    """Read persisted verifier metadata for report/UI consumers."""
    if not isinstance(value, dict):
        return None
    try:
        return parse_verification(value)
    except VerificationFormatError:
        return None
