from __future__ import annotations

from types import SimpleNamespace

import pytest

from groundedchat.apps.chat.providers import (
    GenerationRequest,
    GenerationResult,
    StructuredGenerationRequest,
)
from groundedchat.apps.chat.services import generation
from groundedchat.apps.chat.services.verification import (
    VerificationFormatError,
    parse_verification,
)
from groundedchat.apps.knowledge.services.retrieval import (
    RetrievalResult,
    RetrievedEvidence,
)


class FakeVerifier:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = 0

    def generate_structured(self, _request: StructuredGenerationRequest):
        self.calls += 1
        return self.responses.pop(0)


class RepairProvider:
    def __init__(self, result: GenerationResult):
        self.result = result
        self.calls = 0

    def generate(self, _request: GenerationRequest):
        self.calls += 1
        return self.result


def verifier_payload(verdict="supported", *, unsupported=None):
    return {
        "verdict": verdict,
        "claims": [
            {
                "claim": "The deadline is documented.",
                "kind": "company_specific",
                "support": "supported" if not unsupported else "unsupported",
                "evidence_ids": ["E1"],
            }
        ],
        "citation_issues": [],
        "unsupported_company_claims": unsupported or [],
        "notes": "Short safe note.",
    }


def retrieval_result():
    evidence = RetrievedEvidence(
        evidence_id="E1",
        chunk_id="kb:1:0",
        text="Eligible expenses must be submitted within 30 calendar days.",
        title="Expense Policy",
        original_filename="05-expense-reimbursement.md",
        page_number=None,
        section_title="Submission deadline",
        distance=0.1,
        similarity=0.9,
        metadata={"authority_rank": 30, "effective_date": "2025-01-15"},
    )
    return RetrievalResult(
        query="deadline",
        mode="balanced",
        candidate_count=1,
        retained=[evidence],
        candidates=[evidence.as_metadata()],
        generation_skipped=False,
        threshold=0.45,
        best_similarity=0.9,
        gate_reason="evidence_retained",
        embedding_model="fake",
        embedding_dimensions=768,
    )


def metadata_for(result):
    kb = SimpleNamespace(pk=1, name="MacroSoft Vietnam", slug="macrosoft-vietnam")
    metadata = {"grounding": result.as_metadata(kb)}
    metadata["grounding"].update(
        {
            "citations": ["E1"],
            "answer_status": "supported",
            "general_context_markdown": "",
            "explore_questions": [],
        }
    )
    return metadata


def request():
    return GenerationRequest(
        messages=[],
        model="gemini-3.5-flash-lite",
        thinking_level="low",
        grounding={"evidence": [{"evidence_id": "E1", "text": "deadline"}]},
    )


def conversation(mode="balanced"):
    return SimpleNamespace(
        knowledge_base=SimpleNamespace(
            pk=1, name="MacroSoft Vietnam", slug="macrosoft-vietnam"
        ),
        rag_strategy=mode,
    )


def test_verifier_parser_rejects_malformed_claim():
    with pytest.raises(VerificationFormatError):
        parse_verification({"verdict": "supported", "claims": [{}]})


def test_supported_claim_passes_without_repair():
    retrieval = retrieval_result()
    verifier = FakeVerifier(verifier_payload())
    repair = RepairProvider(
        GenerationResult(
            content="never used",
            provider="fake",
            model="gemini-3.5-flash-lite",
            thinking_level="low",
        )
    )

    content, metadata, status = generation._verify_and_repair(
        content="The deadline is 30 days. [E1]",
        answer_status="supported",
        request=request(),
        result_metadata=metadata_for(retrieval),
        retrieval_result=retrieval,
        conversation=conversation(),
        verifier_provider=verifier,
        generation_provider=repair,
    )

    assert content.startswith("The deadline")
    assert status == "supported"
    assert metadata["grounding"]["verification"]["state"] == "passed"
    assert verifier.calls == 1
    assert repair.calls == 0


def test_strict_unsupported_claim_repairs_and_verifies_again():
    retrieval = retrieval_result()
    verifier = FakeVerifier(
        verifier_payload("unsupported", unsupported=["The deadline is 45 days."]),
        verifier_payload(),
    )
    repair = RepairProvider(
        GenerationResult(
            content="The deadline is 30 days. [E1]",
            provider="fake",
            model="gemini-3.5-flash-lite",
            thinking_level="low",
            grounding={"status": "supported", "citations": ["E1"]},
        )
    )

    content, metadata, status = generation._verify_and_repair(
        content="The deadline is 45 days. [E1]",
        answer_status="supported",
        request=request(),
        result_metadata=metadata_for(retrieval),
        retrieval_result=retrieval,
        conversation=conversation("strict"),
        verifier_provider=verifier,
        generation_provider=repair,
    )

    assert content == "The deadline is 30 days. [E1]"
    assert status == "supported"
    assert metadata["grounding"]["verification"]["state"] == "repaired"
    assert verifier.calls == 2
    assert repair.calls == 1


def test_strict_still_unsupported_fails_closed():
    retrieval = retrieval_result()
    verifier = FakeVerifier(
        verifier_payload("unsupported", unsupported=["bad claim"]),
        verifier_payload("unsupported", unsupported=["still bad"]),
    )
    repair = RepairProvider(
        GenerationResult(
            content="Still unsupported. [E1]",
            provider="fake",
            model="gemini-3.5-flash-lite",
            thinking_level="low",
            grounding={"status": "supported", "citations": ["E1"]},
        )
    )

    content, metadata, status = generation._verify_and_repair(
        content="Unsupported. [E1]",
        answer_status="supported",
        request=request(),
        result_metadata=metadata_for(retrieval),
        retrieval_result=retrieval,
        conversation=conversation("strict"),
        verifier_provider=verifier,
        generation_provider=repair,
    )

    assert content == generation.ABSTENTION_TEXT
    assert status == "insufficient"
    assert metadata["grounding"]["verification"]["state"] == "failed"
    assert repair.calls == 1


def test_balanced_verifier_failure_keeps_structurally_grounded_answer():
    retrieval = retrieval_result()
    verifier = FakeVerifier({"verdict": "not-a-verdict"})
    repair = RepairProvider(
        GenerationResult(
            content="never used",
            provider="fake",
            model="gemini-3.5-flash-lite",
            thinking_level="low",
        )
    )

    content, metadata, status = generation._verify_and_repair(
        content="The deadline is 30 days. [E1]",
        answer_status="supported",
        request=request(),
        result_metadata=metadata_for(retrieval),
        retrieval_result=retrieval,
        conversation=conversation(),
        verifier_provider=verifier,
        generation_provider=repair,
    )

    assert content == "The deadline is 30 days. [E1]"
    assert status == "supported"
    assert metadata["grounding"]["verification"]["state"] == "unavailable"


def test_hybrid_unsupported_company_claim_does_not_pass_as_general_context():
    retrieval = retrieval_result()
    verifier = FakeVerifier(
        verifier_payload(
            "unsupported", unsupported=["VinaQuick uses a 75 kWh battery."]
        ),
        verifier_payload(
            "unsupported", unsupported=["VinaQuick uses a 75 kWh battery."]
        ),
    )
    repair = RepairProvider(
        GenerationResult(
            content="General context only. [E1]",
            provider="fake",
            model="gemini-3.5-flash-lite",
            thinking_level="low",
            grounding={
                "status": "partial",
                "citations": ["E1"],
                "general_context_markdown": "General context.",
            },
        )
    )

    content, metadata, status = generation._verify_and_repair(
        content="VinaQuick uses a 75 kWh battery. [E1]",
        answer_status="supported",
        request=request(),
        result_metadata=metadata_for(retrieval),
        retrieval_result=retrieval,
        conversation=conversation("hybrid"),
        verifier_provider=verifier,
        generation_provider=repair,
    )

    assert content == generation.ABSTENTION_TEXT
    assert status == "insufficient"
    assert metadata["grounding"]["verification"]["final_action"] == "abstained"
