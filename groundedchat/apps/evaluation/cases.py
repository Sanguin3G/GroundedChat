"""The v1 grounding dataset and the fixture providers that answer from it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from groundedchat.apps.chat.providers import (
    GenerationRequest,
    GenerationResult,
    StructuredGenerationRequest,
)
from groundedchat.apps.chat.services import generation

DATASET_PATH = (
    Path(__file__).resolve().parents[3]
    / "evaluation"
    / "cases"
    / "groundedchat_v1.yaml"
)


@dataclass(frozen=True)
class EvaluationCase:
    id: str
    knowledge_base: str
    question: str
    category: str
    expected_status: str
    expected_facts: list[str]
    forbidden_facts: list[str]
    expected_source_documents: list[str]
    acceptable_source_documents: list[str]
    forbidden_source_documents: list[str]
    should_abstain: bool
    should_correct_premise: bool
    partial_expected: bool
    general_context_allowed: bool
    notes: str
    split: str


def load_cases(path: Path = DATASET_PATH) -> list[EvaluationCase]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("cases"), list):
        raise ValueError("Evaluation dataset must contain a cases list.")
    cases: list[EvaluationCase] = []
    seen: set[str] = set()
    required = {
        "id",
        "knowledge_base",
        "question",
        "category",
        "expected_status",
        "expected_facts",
        "forbidden_facts",
        "expected_source_documents",
        "acceptable_source_documents",
        "forbidden_source_documents",
        "should_abstain",
        "should_correct_premise",
        "partial_expected",
        "general_context_allowed",
        "notes",
        "split",
    }
    for raw in payload["cases"]:
        if not isinstance(raw, dict) or not required.issubset(raw):
            raise ValueError("Every evaluation case must satisfy the v1 schema.")
        case_id = str(raw["id"])
        if case_id in seen:
            raise ValueError(f"Duplicate evaluation case ID: {case_id}")
        if raw["split"] not in {"calibration", "holdout"}:
            raise ValueError(f"Invalid split for {case_id}")
        if raw["expected_status"] not in generation.ANSWER_STATUSES:
            raise ValueError(f"Invalid expected status for {case_id}")
        seen.add(case_id)
        cases.append(
            EvaluationCase(
                id=case_id,
                knowledge_base=str(raw["knowledge_base"]),
                question=str(raw["question"]),
                category=str(raw["category"]),
                expected_status=str(raw["expected_status"]),
                expected_facts=_strings(raw["expected_facts"]),
                forbidden_facts=_strings(raw["forbidden_facts"]),
                expected_source_documents=_strings(raw["expected_source_documents"]),
                acceptable_source_documents=_strings(
                    raw["acceptable_source_documents"]
                ),
                forbidden_source_documents=_strings(raw["forbidden_source_documents"]),
                should_abstain=bool(raw["should_abstain"]),
                should_correct_premise=bool(raw["should_correct_premise"]),
                partial_expected=bool(raw["partial_expected"]),
                general_context_allowed=bool(raw["general_context_allowed"]),
                notes=str(raw["notes"]),
                split=str(raw["split"]),
            )
        )
    if not 30 <= len(cases) <= 40:
        raise ValueError(
            "The v1 evaluation dataset should contain roughly 30–40 cases."
        )
    return cases


def _strings(value: object) -> list[str]:
    if not isinstance(value, list):
        raise ValueError("Dataset list field is not a list.")
    return [str(item) for item in value]


class FixtureGenerationProvider:
    def __init__(self, case: EvaluationCase) -> None:
        self.case = case

    def generate(self, request: GenerationRequest) -> GenerationResult:
        evidence = request.grounding.get("evidence", []) if request.grounding else []
        evidence_id = str(evidence[0].get("evidence_id", "")) if evidence else ""
        status = self.case.expected_status
        if status == "insufficient":
            content = generation.ABSTENTION_TEXT
            citations: list[str] = []
        else:
            facts = (
                "; ".join(self.case.expected_facts)
                or "The supplied evidence supports this answer."
            )
            content = facts + (f" [{evidence_id}]" if evidence_id else "")
            citations = [evidence_id] if evidence_id else []
        general = ""
        if self.case.general_context_allowed:
            general = "General context: this is a domain concept; the company-specific instruction is limited to the supplied evidence."
        return GenerationResult(
            content=content,
            provider="fake",
            model=request.model,
            thinking_level=request.thinking_level,
            grounding={
                "status": status,
                "citations": citations,
                "general_context_markdown": general,
                "explore_questions": [],
            },
        )


class FixtureVerifierProvider:
    def generate_structured(
        self, request: StructuredGenerationRequest
    ) -> dict[str, object]:
        evidence_ids = re.findall(r"\bE\d+:", request.prompt)
        ids = [item[:-1] for item in evidence_ids[:3]]
        claims = [
            {
                "claim": "The generated factual answer follows the supplied evidence.",
                "kind": "company_specific",
                "support": "supported",
                "evidence_ids": ids[:1],
            }
        ]
        return {
            "verdict": "supported",
            "claims": claims,
            "citation_issues": [],
            "unsupported_company_claims": [],
            "notes": "Fixture verifier used; no hidden reasoning is produced.",
        }
