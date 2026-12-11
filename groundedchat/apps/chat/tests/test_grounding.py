"""Grounded generation: retrieve -> cite -> verify -> repair, end to end with fakes."""

from __future__ import annotations

import pytest
from django.urls import reverse

from groundedchat.apps.chat.models import Message
from groundedchat.apps.chat.providers import GenerationRequest, MessageInput
from groundedchat.apps.chat.services import generation
from groundedchat.apps.chat.services.verification import (
    VerificationFormatError,
    parse_verification,
)
from groundedchat.apps.knowledge.services.retrieval import retrieve
from groundedchat.testing import (
    FakeEmbeddings,
    FakeGenerationProvider,
    FakeStructuredProvider,
    StaticVectorStore,
    grounded_result,
    vector_match,
)

pytestmark = pytest.mark.django_db

AUDIO_MATCH = vector_match(
    "The Phoenix reimbursement deadline is seventeen days.",
    chunk_id="kb:1:doc:7:chunk:0",
    document_id="7",
    document_title="Quarterly HR Meeting",
    original_filename="quarterly-hr-meeting.wav",
    document_type="audio",
    source_kind="audio",
    source_url="/media/knowledge/quarterly-hr-meeting.wav",
    start_seconds=194.0,
    end_seconds=226.0,
)


def ask(conversation, prompt, provider, store=None, embeddings=None):
    return generation.send_message(
        conversation,
        prompt,
        [],
        provider=provider,
        retrieval_provider=embeddings or FakeEmbeddings(),
        vector_store=store or StaticVectorStore(vector_match()),
    )


# Retrieval and citation checks in send_message ----------------------------


def test_valid_citations_are_persisted(grounded_conversation):
    provider = FakeGenerationProvider(grounded_result())

    assistant = ask(grounded_conversation, "What is the expense deadline?", provider)

    assert provider.request.grounding["evidence"][0]["evidence_id"] == "E1"
    assert assistant.generation_metadata["grounding"]["citations"] == ["E1"]
    assert assistant.content == "The deadline is 30 days. [E1]"


def test_weak_evidence_abstains_before_generation(grounded_conversation):
    provider = FakeGenerationProvider()

    assistant = ask(
        grounded_conversation,
        "What is the leave policy?",
        provider,
        store=StaticVectorStore(vector_match(distance=1.1)),
    )

    assert provider.calls == 0
    assert assistant.content == generation.ABSTENTION_TEXT
    assert assistant.generation_metadata["status"] == "abstained"


def test_unknown_citation_fails_safe(grounded_conversation):
    provider = FakeGenerationProvider(
        grounded_result("Confident but unsupported.", citations=("E99",))
    )

    assistant = ask(grounded_conversation, "What is the expense deadline?", provider)

    grounding = assistant.generation_metadata["grounding"]
    assert assistant.content == generation.ABSTENTION_TEXT
    assert grounding["citations"] == []
    assert grounding["citation_validation_failed"] is True


def test_social_turn_skips_retrieval(grounded_conversation):
    provider = FakeGenerationProvider()

    assistant = ask(
        grounded_conversation,
        "Thanks!",
        provider,
        embeddings=FakeEmbeddings(forbidden=True),
    )

    assert assistant.content == "You're welcome."
    assert provider.calls == 0
    assert assistant.generation_metadata["grounding"]["retrieval_skipped"] == (
        "conversational_turn"
    )


def test_audio_evidence_keeps_timestamps_from_retrieval_to_page(
    client, grounded_conversation
):
    Message.objects.create(
        conversation=grounded_conversation, role="user", content="Hi"
    )
    Message.objects.create(
        conversation=grounded_conversation, role="assistant", content="Hello"
    )
    provider = FakeGenerationProvider(grounded_result("Seventeen days. [E1]"))

    ask(
        grounded_conversation,
        "What is the Phoenix reimbursement deadline?",
        provider,
        store=StaticVectorStore(AUDIO_MATCH),
    )

    evidence = provider.request.grounding["evidence"][0]
    assert provider.request.attachments == []
    assert (evidence["source_kind"], evidence["start_seconds"]) == ("audio", 194.0)
    html = client.get(
        reverse("chat:conversation", args=(grounded_conversation.pk,))
    ).content
    assert b"[E1] Quarterly HR Meeting" in html
    assert b"Play from 03:14" in html
    assert b"03:46" in html


# Claim verification and the single repair pass -----------------------------


def verdict(name="supported", *unsupported):
    return {
        "verdict": name,
        "claims": [
            {
                "claim": "The deadline is documented.",
                "kind": "company_specific",
                "support": "unsupported" if unsupported else "supported",
                "evidence_ids": ["E1"],
            }
        ],
        "citation_issues": [],
        "unsupported_company_claims": list(unsupported),
        "notes": "Short safe note.",
    }


SUPPORTED = verdict()
UNSUPPORTED = verdict("unsupported", "The deadline is 45 days.")


@pytest.mark.parametrize(
    ("mode", "answers", "verdicts", "content", "state", "generations"),
    [
        pytest.param(
            "balanced",
            [grounded_result()],
            [SUPPORTED],
            "The deadline is 30 days. [E1]",
            "passed",
            1,
            id="supported-passes-without-repair",
        ),
        pytest.param(
            "strict",
            [grounded_result("The deadline is 45 days. [E1]"), grounded_result()],
            [UNSUPPORTED, SUPPORTED],
            "The deadline is 30 days. [E1]",
            "repaired",
            2,
            id="strict-repairs-once",
        ),
        pytest.param(
            "strict",
            [grounded_result("Unsupported. [E1]"), grounded_result("Still. [E1]")],
            [UNSUPPORTED, UNSUPPORTED],
            generation.ABSTENTION_TEXT,
            "failed",
            2,
            id="strict-fails-closed",
        ),
        pytest.param(
            "balanced",
            [grounded_result()],
            [{"verdict": "not-a-verdict"}],
            "The deadline is 30 days. [E1]",
            "unavailable",
            1,
            id="balanced-keeps-answer-when-verifier-breaks",
        ),
        pytest.param(
            "hybrid",
            [
                grounded_result("VinaQuick uses a 75 kWh battery. [E1]"),
                grounded_result(
                    "General context only. [E1]",
                    status="partial",
                    general_context_markdown="General context.",
                ),
            ],
            [UNSUPPORTED, UNSUPPORTED],
            generation.ABSTENTION_TEXT,
            "failed",
            2,
            id="hybrid-never-passes-company-claims-as-general",
        ),
    ],
)
def test_verify_and_repair(
    knowledge_base, mode, answers, verdicts, content, state, generations
):
    retrieval = retrieve(
        knowledge_base,
        "What is the deadline?",
        mode,
        embedding_provider=FakeEmbeddings(),
        vector_store=StaticVectorStore(vector_match()),
    )
    request = GenerationRequest(
        messages=[MessageInput(role="user", content="What is the deadline?")],
        model="gemini-3.5-flash-lite",
        thinking_level="low",
        grounding=generation.grounding_payload(knowledge_base, mode, retrieval),
    )
    provider = FakeGenerationProvider(*answers)
    verifier = FakeStructuredProvider(*verdicts)

    answer, metadata = generation.answer_request(
        request,
        inputs=["text"],
        knowledge_base=knowledge_base,
        mode=mode,
        retrieval_result=retrieval,
        generation_provider=provider,
        verifier_provider=verifier,
    )

    assert answer == content
    assert metadata["grounding"]["verification"]["state"] == state
    assert provider.calls == generations
    assert verifier.calls == len(verdicts)


def test_verifier_parser_rejects_malformed_claim():
    with pytest.raises(VerificationFormatError):
        parse_verification({"verdict": "supported", "claims": [{}]})


def test_offline_provider_quotes_the_best_matching_evidence():
    from groundedchat.apps.chat.providers.fake import BrowserFakeGenerationProvider

    evidence = [
        {"evidence_id": "E1", "text": "## Parking\n\nVisitors park on level B2."},
        {
            "evidence_id": "E2",
            "text": "| Leave | Days |\n\nFull-time employees receive 15 annual leave days.",
        },
    ]
    result = BrowserFakeGenerationProvider().generate(
        GenerationRequest(
            messages=[MessageInput(role="user", content="How many annual leave days?")],
            model="gemini-3.5-flash-lite",
            thinking_level="low",
            grounding={"evidence": evidence},
        )
    )

    assert result.content.startswith(
        "Full-time employees receive 15 annual leave days."
    )
    assert result.grounding["citations"][0] == "E2"
