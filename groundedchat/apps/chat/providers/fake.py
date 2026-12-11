"""Deterministic browser-only generation and verifier providers."""

from __future__ import annotations

import re

from . import GenerationRequest, GenerationResult, StructuredGenerationRequest

STOPWORDS = frozenset(
    "what when where which who whom whose does with from that this have about "
    "into than then they their there your much many most more".split()
)
MARKUP = re.compile(r"^[#>*\-|\s]+|\*\*|`")
LEAD_IN = re.compile(r"^(?:first|second|third|finally|also|next),\s+", re.IGNORECASE)


def _sentences(text: str) -> list[str]:
    sentences = []
    for raw in text.splitlines():
        if raw.lstrip().startswith("#") or set(raw.strip()) <= set("|-: "):
            continue  # headings and table rules are not answers
        line = MARKUP.sub("", raw).strip(" |").replace(" | ", ", ")
        for part in re.split(r"(?<=[.!?])\s+", line):
            part = LEAD_IN.sub("", part.strip())
            # Chunk edges cut sentences; quote only complete ones.
            if part[:1].isupper() and part.endswith((".", "!", "?")):
                sentences.append(part[0].upper() + part[1:])
    return sentences


def _extractive_answer(question: str, evidence: list[dict]) -> tuple[str, list[str]]:
    """Quote the evidence sentences that share the most words with the question."""
    words = {
        word
        for word in re.findall(r"\w+", question)
        if len(word) >= 4 and word not in STOPWORDS
    }
    scored = []
    for rank, item in enumerate(evidence[:4]):
        for sentence in _sentences(str(item.get("text", ""))):
            overlap = len(words & set(re.findall(r"\w+", sentence.lower())))
            if overlap and 20 <= len(sentence) <= 320:
                scored.append((overlap, -rank, sentence, str(item["evidence_id"])))
    if not scored:
        first = str(evidence[0].get("evidence_id", "E1"))
        return f"The supplied evidence supports this answer. [{first}]", [first]
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    best = scored[0]
    # A second sentence only when it is nearly as relevant and not a repeat.
    picked = [best] + [
        row
        for row in scored[1:2]
        if row[0] >= max(2, best[0] - 1) and row[2] != best[2]
    ]
    lines = [f"{sentence} [{evidence_id}]" for _, _, sentence, evidence_id in picked]
    return " ".join(lines), list(dict.fromkeys(row[3] for row in picked))


class BrowserFakeGenerationProvider:
    provider_name = "fake-browser"

    def generate(self, request: GenerationRequest) -> GenerationResult:
        question = request.messages[-1].content.lower() if request.messages else ""
        evidence = request.grounding.get("evidence", []) if request.grounding else []
        evidence_id = str(evidence[0].get("evidence_id", "E1")) if evidence else "E1"
        cited = [evidence_id]
        repair = bool(request.grounding and request.grounding.get("repair"))
        if "strict failure" in question:
            answer = "The MacroSoft deadline is 45 days. [E1]"
            status = "supported"
        elif "strict repair" in question:
            if repair:
                answer = "The current MacroSoft expense deadline is 30 days under the later addendum. [E1]"
                status = "supported"
            else:
                answer = "The MacroSoft deadline is 45 days. [E1]"
                status = "supported"
        elif "partial" in question or "prices" in question:
            if repair:
                answer = "VQ Aero is a light crossover; pricing is not documented. [E1]"
                status = "partial"
            else:
                answer = "VQ Aero is a light crossover and costs 75,000,000 VND. [E1]"
                status = "partial"
        elif "contamination" in question:
            if repair:
                answer = "The supplied VinaQuick evidence does not specify that comparison. [E1]"
                status = "insufficient"
            else:
                answer = "VinaQuick uses the same battery technology as VinFast. [E1]"
                status = "supported"
        elif "version" in question or "deadline" in question:
            answer = "The current deadline is 30 calendar days. [E1]"
            status = "supported"
        elif evidence:
            answer, cited = _extractive_answer(question, evidence)
            status = "supported"
        else:
            answer = (
                "Offline demo mode: General Gemini needs `GEMINI_API_KEY`. "
                "Select a knowledge base to see grounded answers offline."
            )
            status = "supported"
        return GenerationResult(
            content=answer,
            provider=self.provider_name,
            model=request.model,
            thinking_level=request.thinking_level,
            latency_ms=1,
            grounding={
                "status": status,
                "citations": cited,
                "general_context_markdown": (
                    "General context is shown separately from the selected company evidence."
                    if request.grounding
                    and request.grounding.get("allow_general_context")
                    else ""
                ),
                "explore_questions": [],
            },
        )


class BrowserFakeVerifierProvider:
    def generate_structured(
        self, request: StructuredGenerationRequest
    ) -> dict[str, object]:
        answer_match = re.search(
            r"generated answer:\s*(.*?)(?:\n\s*answer citations:|\n\s*retained evidence:|\Z)",
            request.prompt,
            flags=re.IGNORECASE | re.DOTALL,
        )
        lowered = (answer_match.group(1) if answer_match else request.prompt).lower()
        bad = any(
            phrase in lowered
            for phrase in (
                "45 days",
                "75,000,000 vnd",
                "same battery technology as vinfast",
                "microsoft authenticator",
            )
        )
        claim = "The answer contains an unsupported company-specific claim."
        return {
            "verdict": "unsupported" if bad else "supported",
            "claims": [
                {
                    "claim": claim if bad else "The answer uses supplied evidence.",
                    "kind": "company_specific",
                    "support": "unsupported" if bad else "supported",
                    "evidence_ids": ["E1"],
                }
            ],
            "citation_issues": [],
            "unsupported_company_claims": [claim] if bad else [],
            "notes": "Deterministic browser fixture.",
        }
