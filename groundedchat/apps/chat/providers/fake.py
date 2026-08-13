"""Deterministic browser-only generation and verifier providers."""

from __future__ import annotations

import re

from . import GenerationRequest, GenerationResult, StructuredGenerationRequest


class BrowserFakeGenerationProvider:
    provider_name = "fake-browser"

    def generate(self, request: GenerationRequest) -> GenerationResult:
        question = request.messages[-1].content.lower() if request.messages else ""
        evidence = request.grounding.get("evidence", []) if request.grounding else []
        evidence_id = str(evidence[0].get("evidence_id", "E1")) if evidence else "E1"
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
        else:
            answer = f"The supplied evidence supports this answer. [{evidence_id}]"
            status = "supported"
        return GenerationResult(
            content=answer,
            provider=self.provider_name,
            model=request.model,
            thinking_level=request.thinking_level,
            latency_ms=1,
            grounding={
                "status": status,
                "citations": [evidence_id],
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
