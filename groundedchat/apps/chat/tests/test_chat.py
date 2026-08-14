from __future__ import annotations

from pathlib import Path

import pytest
from django.apps import apps
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from groundedchat.apps.chat.models import Conversation, Message, MessageAttachment
from groundedchat.apps.chat.providers import (
    GenerationRequest,
    GenerationResult,
    ProviderConfigurationError,
    ProviderRateLimitError,
)
from groundedchat.apps.chat.services import generation
from groundedchat.apps.chat.services.conversations import active_conversations
from groundedchat.apps.knowledge.models import KnowledgeBase
from groundedchat.apps.knowledge.services.vector_store import VectorMatch


class FakeProvider:
    def __init__(self, result: GenerationResult | None = None) -> None:
        self.request: GenerationRequest | None = None
        self.result = result or GenerationResult(
            content="A **safe** answer with a [link](https://example.com).",
            provider="fake",
            model="gemini-3.5-flash-lite",
            thinking_level="low",
            thought_summary="I checked the request and selected a concise answer.",
            latency_ms=42,
            usage={"input_tokens": 12, "output_tokens": 8},
        )

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.request = request
        return self.result


class GroundedFakeProvider(FakeProvider):
    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.request = request
        return GenerationResult(
            content="The deadline is 30 days. [E1]",
            provider="fake",
            model=request.model,
            thinking_level=request.thinking_level,
            grounding={"status": "supported", "citations": ["E1"]},
        )


class TestEmbeddingProvider:
    def embed_query(self, _text: str) -> list[float]:
        return [1.0] + [0.0] * 767


class FakeVectorStore:
    def __init__(self, distance: float = 0.1) -> None:
        self.distance = distance

    def search(self, _knowledge_base, _query_embedding, _limit) -> list[VectorMatch]:
        return [
            VectorMatch(
                chunk_id="kb:1:doc:1:chunk:0",
                text="Eligible expense claims must be submitted within 30 days.",
                metadata={
                    "document_id": "1",
                    "document_title": "Expense Policy",
                    "original_filename": "expense.md",
                    "page_number": None,
                    "chunk_index": 0,
                    "authority_rank": 30,
                },
                distance=self.distance,
                embedding=[1.0] + [0.0] * 767,
            ),
        ]


class FakeAudioVectorStore(FakeVectorStore):
    def search(self, _knowledge_base, _query_embedding, _limit) -> list[VectorMatch]:
        return [
            VectorMatch(
                chunk_id="kb:1:doc:7:chunk:0",
                text="The Phoenix reimbursement deadline is seventeen days.",
                metadata={
                    "document_id": "7",
                    "document_title": "Quarterly HR Meeting",
                    "original_filename": "quarterly-hr-meeting.wav",
                    "document_type": "audio",
                    "source_kind": "audio",
                    "source_url": "/media/knowledge/quarterly-hr-meeting.wav",
                    "start_seconds": 194.0,
                    "end_seconds": 226.0,
                    "page_number": None,
                    "chunk_index": 0,
                    "authority_rank": 30,
                },
                distance=self.distance,
                embedding=[1.0] + [0.0] * 767,
            ),
        ]


@pytest.fixture
def conversation(db) -> Conversation:
    return Conversation.objects.create()


@pytest.fixture
def fake_provider(monkeypatch) -> FakeProvider:
    provider = FakeProvider()
    monkeypatch.setattr(generation, "get_generation_provider", lambda: provider)
    return provider


def png_upload(name: str = "diagram.png") -> SimpleUploadedFile:
    return SimpleUploadedFile(
        name,
        b"\x89PNG\r\n\x1a\n" + b"tiny-image",
        content_type="image/png",
    )


def pdf_upload(name: str = "notes.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(
        name,
        b"%PDF-1.7\nsmall document",
        content_type="application/pdf",
    )


@pytest.mark.django_db
def test_root_page_returns_workbench_and_creates_conversation(client) -> None:
    response = client.get(reverse("chat:home"))

    assert response.status_code == 200
    assert "chat/workbench.html" in {
        template.name for template in response.templates if template.name
    }
    assert Conversation.objects.count() == 1
    assert b"Run Settings" in response.content
    assert b'id="message-scroll"' in response.content
    assert b'id="message-list"' in response.content
    assert b'hx-target="#message-list"' in response.content
    assert b'hx-target="#app-shell"' not in response.content


@pytest.mark.django_db
def test_message_actions_render_for_user_and_assistant(client, conversation) -> None:
    user_message = Message.objects.create(
        conversation=conversation, role="user", content="Original question"
    )
    assistant_message = Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="Original response",
        generation_metadata={"status": "success"},
    )

    response = client.get(reverse("chat:conversation", args=(conversation.pk,)))

    assert response.status_code == 200
    assert b'aria-label="Copy message"' in response.content
    assert b'aria-label="Edit message"' in response.content
    assert b'aria-label="Copy response"' in response.content
    assert b'aria-label="Try again"' in response.content
    assert (
        reverse(
            "chat:retry_message", args=(conversation.pk, assistant_message.pk)
        ).encode()
        in response.content
    )
    assert (
        f'data-edit-message="message-body-{user_message.pk}"'.encode()
        in response.content
    )


@pytest.mark.django_db
def test_retry_replaces_answer_without_duplicating_user_turn(
    client,
    conversation,
    fake_provider,
) -> None:
    user_message = Message.objects.create(
        conversation=conversation,
        role="user",
        content="Retry this answer",
    )
    assistant_message = Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="Old response",
        generation_metadata={"status": "success"},
    )

    response = client.post(
        reverse("chat:retry_message", args=(conversation.pk, assistant_message.pk)),
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert response["X-GroundedChat-Result"] == "success"
    assert conversation.messages.filter(role="user").count() == 1
    assert conversation.messages.filter(role="assistant").count() == 1
    assistant_message.refresh_from_db()
    assert assistant_message.content == fake_provider.result.content
    assert fake_provider.request is not None
    assert [item.content for item in fake_provider.request.messages] == [
        user_message.content
    ]


@pytest.mark.django_db
def test_django_apps_and_urls_load() -> None:
    assert apps.get_app_config("chat").name == "groundedchat.apps.chat"
    assert apps.get_app_config("knowledge").name == "groundedchat.apps.knowledge"
    assert reverse("chat:home") == "/"
    assert reverse("chat:conversation", args=(7,)) == "/conversation/7/"


@pytest.mark.django_db
def test_conversation_defaults_and_message_ordering(conversation) -> None:
    first = Message.objects.create(
        conversation=conversation, role="user", content="one"
    )
    second = Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="two",
    )

    conversation.refresh_from_db()
    assert conversation.model == "gemini-3.5-flash-lite"
    assert conversation.thinking_level == "default"
    assert conversation.is_pinned is False
    assert conversation.archived_at is None
    assert list(conversation.messages.all()) == [first, second]
    assert second.created_at >= first.created_at


@pytest.mark.django_db
def test_new_conversation_does_not_call_provider(client) -> None:
    response = client.post(reverse("chat:new_conversation"))

    assert response.status_code == 302
    assert Conversation.objects.count() == 1
    assert response["Location"].endswith("/conversation/1/")


@pytest.mark.django_db
def test_htmx_new_conversation_updates_center_without_redirect(client) -> None:
    response = client.post(reverse("chat:new_conversation"), HTTP_HX_REQUEST="true")

    assert response.status_code == 200
    assert "HX-Redirect" not in response
    assert response["HX-Push-Url"].endswith("/conversation/1/")
    assert b'id="conversation-region"' in response.content
    assert b'id="settings-knowledge-controls"' in response.content


@pytest.mark.django_db
def test_settings_persist_model_and_thinking(client, conversation) -> None:
    response = client.post(
        reverse("chat:update_settings", args=(conversation.pk,)),
        {"model": "gemini-3.6-flash", "thinking_level": "high"},
    )

    assert response.status_code == 200
    assert response["X-GroundedChat-Result"] == "success"
    conversation.refresh_from_db()
    assert conversation.model == "gemini-3.6-flash"
    assert conversation.thinking_level == "high"
    assert b"Gemini 3.6 Flash" in response.content
    assert b'id="settings-region"' in response.content
    assert b'id="composer-settings"' in response.content
    assert b"Apply run settings" not in response.content
    assert b'hx-target="#settings-save-status"' in response.content
    assert (
        b'hx-trigger="change from:select, change from:input[type=checkbox]"'
        in response.content
    )
    assert b'hx-sync="this:queue last"' in response.content
    assert b'id="settings-save-status"' in response.content
    assert b'id="save-settings-button"' not in response.content
    assert b"Changes save automatically" in response.content


@pytest.mark.django_db
def test_attachment_menu_starts_closed_before_alpine_hydrates(client, conversation):
    response = client.get(reverse("chat:conversation", args=(conversation.pk,)))

    assert response.status_code == 200
    assert b'aria-label="Add an attachment"' in response.content
    assert b'id="attachment-menu-panel"' in response.content
    assert b'x-cloak style="display: none"' in response.content


@pytest.mark.django_db
def test_send_does_not_request_settings_panel_replacement(client, conversation):
    response = client.get(reverse("chat:conversation", args=(conversation.pk,)))

    assert response.status_code == 200
    assert (
        b"#settings-region:outerHTML"
        not in response.content.split(b'data-chat-action="send"', 1)[1].split(
            b"</form>", 1
        )[0]
    )
    assert b"#composer-settings:outerHTML" in response.content


@pytest.mark.django_db
def test_process_and_sidebar_disclosures_use_stable_native_state(client, conversation):
    Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="A response with inspectable process metadata.",
        generation_metadata={"thinking_level": "low", "latency_ms": 10},
    )

    response = client.get(reverse("chat:conversation", args=(conversation.pk,)))

    assert response.status_code == 200
    assert b"data-process-message-id=" in response.content
    assert b'x-data="processPanel()"' not in response.content
    assert b'data-sidebar-section="conversations"' in response.content
    assert b'data-sidebar-section="knowledge"' in response.content
    assert (
        b'<details class="sidebar-disclosure sidebar-disclosure--conversations" data-sidebar-section="conversations" open>'
        in response.content
    )
    assert (
        b'<details class="sidebar-disclosure sidebar-disclosure--knowledge" data-sidebar-section="knowledge" open>'
        in response.content
    )
    assert b'data-sidebar-scroll="conversations"' in response.content
    assert b'data-sidebar-scroll="knowledge"' in response.content


@pytest.mark.django_db
def test_send_message_persists_user_assistant_metadata_and_title(
    client,
    conversation,
    fake_provider,
) -> None:
    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "  Explain   the idea simply.  ", "model": conversation.model},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert response["X-GroundedChat-Result"] == "success"
    messages = list(conversation.messages.order_by("created_at", "id"))
    assert [message.role for message in messages] == ["user", "assistant"]
    assert messages[0].content == "Explain the idea simply."
    assert messages[1].generation_metadata["provider"] == "fake"
    assert messages[1].generation_metadata["thought_summary"]
    assert messages[1].generation_metadata["latency_ms"] == 42
    conversation.refresh_from_db()
    assert conversation.title == "Explain the idea simply."
    assert fake_provider.request is not None
    assert len(fake_provider.request.messages) == 1
    assert "chat/partials/app_shell.html" in {
        template.name for template in response.templates if template.name
    }


@pytest.mark.django_db
def test_send_error_returns_error_result_without_replacing_workbench(
    client,
    conversation,
    monkeypatch,
) -> None:
    class BrokenProvider:
        def generate(self, request: GenerationRequest) -> GenerationResult:
            raise ProviderRateLimitError()

    monkeypatch.setattr(generation, "get_generation_provider", lambda: BrokenProvider())
    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "Keep this draft visible", "model": conversation.model},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert response["X-GroundedChat-Result"] == "error"
    assert b"currently rate limited" in response.content
    assert b'id="message-list"' in response.content
    assert b'id="chat-alert-region"' in response.content


@pytest.mark.django_db
def test_send_message_applies_thinking_level_before_generation(
    client,
    conversation,
    fake_provider,
) -> None:
    settings_response = client.post(
        reverse("chat:update_settings", args=(conversation.pk,)),
        {"model": conversation.model, "thinking_level": "high"},
    )

    assert settings_response.status_code == 200

    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "Use the selected thinking level."},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    conversation.refresh_from_db()
    assert conversation.thinking_level == "high"
    assert fake_provider.request is not None
    assert fake_provider.request.thinking_level == "high"


@pytest.mark.django_db
def test_attachment_is_persisted_and_passed_to_fake_provider(
    client,
    conversation,
    fake_provider,
    settings,
    tmp_path: Path,
) -> None:
    settings.MEDIA_ROOT = tmp_path
    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "What is in this?", "attachments": png_upload()},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    attachment = conversation.messages.get(role="user").attachments.get()
    assert attachment.original_name == "diagram.png"
    assert attachment.mime_type == "image/png"
    assert fake_provider.request is not None
    assert fake_provider.request.attachments[0].name == "diagram.png"
    assert fake_provider.request.attachments[0].data.startswith(b"\x89PNG")


@pytest.mark.django_db
def test_pdf_attachment_only_message_gets_local_title(
    client, conversation, fake_provider
):
    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "", "attachments": pdf_upload()},
    )

    assert response.status_code == 200
    conversation.refresh_from_db()
    assert conversation.title == "notes.pdf"
    assert response.context["error_message"] == ""
    assert fake_provider.request is not None
    assert fake_provider.request.attachments[0].mime_type == "application/pdf"


@pytest.mark.django_db
def test_unsupported_attachment_is_rejected(client, conversation, fake_provider):
    upload = SimpleUploadedFile(
        "script.exe", b"MZ not an image", content_type="application/octet-stream"
    )

    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "Read this", "attachments": upload},
    )

    assert response.status_code == 200
    assert b"not supported" in response.content
    assert Message.objects.count() == 0
    assert fake_provider.request is None


@pytest.mark.django_db
def test_empty_submission_is_rejected(client, conversation, fake_provider):
    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "   "},
    )

    assert response.status_code == 200
    assert b"Write a message" in response.content
    assert Message.objects.count() == 0
    assert fake_provider.request is None


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("provider_error", "expected"),
    [
        (ProviderConfigurationError(), b"Gemini is not configured yet"),
        (ProviderRateLimitError(), b"currently rate limited"),
    ],
)
def test_provider_errors_are_rendered_without_stack_traces(
    client,
    conversation,
    monkeypatch,
    provider_error,
    expected,
) -> None:
    class BrokenProvider:
        def generate(self, request: GenerationRequest) -> GenerationResult:
            raise provider_error

    monkeypatch.setattr(generation, "get_generation_provider", lambda: BrokenProvider())
    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "Try this"},
    )

    assert response.status_code == 200
    assert expected in response.content
    assert b"Traceback" not in response.content


@pytest.mark.django_db
def test_markdown_output_is_sanitized(client, conversation, fake_provider):
    fake_provider.result = GenerationResult(
        content='<script>alert("x")</script> **bold** [bad](javascript:alert(1))',
        provider="fake",
        model=conversation.model,
        thinking_level="default",
    )
    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "Render safely"},
    )

    assert b"<script>" not in response.content
    assert b"<strong>bold</strong>" in response.content
    assert b"javascript" not in response.content


@pytest.mark.django_db
def test_grounded_generation_persists_validated_citations(conversation):
    knowledge_base = KnowledgeBase.objects.create(
        name="MacroSoft Test",
        slug="macrosoft-chat-test",
    )
    conversation.knowledge_base = knowledge_base
    conversation.save(update_fields=("knowledge_base", "updated_at"))
    provider = GroundedFakeProvider()

    assistant = generation.send_message(
        conversation,
        "What is the expense deadline?",
        [],
        provider=provider,
        retrieval_provider=TestEmbeddingProvider(),
        vector_store=FakeVectorStore(),
    )

    assert provider.request is not None
    assert provider.request.grounding is not None
    assert provider.request.grounding["evidence"][0]["evidence_id"] == "E1"
    assert assistant.generation_metadata["grounding"]["citations"] == ["E1"]
    assert assistant.content == "The deadline is 30 days. [E1]"


@pytest.mark.django_db
def test_later_turn_retrieves_audio_evidence_without_turn_attachment(conversation):
    knowledge_base = KnowledgeBase.objects.create(
        name="Audio Chat Test",
        slug="audio-chat-test",
    )
    conversation.knowledge_base = knowledge_base
    conversation.save(update_fields=("knowledge_base", "updated_at"))
    Message.objects.create(
        conversation=conversation,
        role="user",
        content="Earlier turn in this conversation.",
    )
    Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="The earlier turn is complete.",
    )
    provider = GroundedFakeProvider()

    assistant = generation.send_message(
        conversation,
        "What is the Phoenix reimbursement deadline?",
        [],
        provider=provider,
        retrieval_provider=TestEmbeddingProvider(),
        vector_store=FakeAudioVectorStore(),
    )

    assert provider.request is not None
    assert provider.request.attachments == []
    evidence = provider.request.grounding["evidence"][0]
    assert evidence["source_kind"] == "audio"
    assert evidence["start_seconds"] == 194.0
    assert evidence["end_seconds"] == 226.0
    assert assistant.generation_metadata["grounding"]["citations"] == ["E1"]


@pytest.mark.django_db
def test_audio_evidence_renders_in_normal_conversation_page(client, conversation):
    Message.objects.create(
        conversation=conversation,
        role="user",
        content="What is the Phoenix reimbursement deadline?",
    )
    Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="The deadline is seventeen days. [E1]",
        generation_metadata={
            "status": "success",
            "provider": "fake",
            "model": conversation.model,
            "thinking_level": conversation.thinking_level,
            "grounding": {
                "knowledge_base": "Audio Chat Test",
                "mode": "balanced",
                "strategy": "balanced",
                "generation_skipped": False,
                "candidate_count": 1,
                "retained_count": 1,
                "embedding_model": "gemini-embedding-2",
                "embedding_dimensions": 768,
                "citations": ["E1"],
                "retained": [
                    {
                        "evidence_id": "E1",
                        "title": "Quarterly HR Meeting",
                        "original_filename": "quarterly-hr-meeting.wav",
                        "page_number": None,
                        "source_kind": "audio",
                        "source_url": "/media/knowledge/quarterly-hr-meeting.wav",
                        "start_seconds": 194.0,
                        "end_seconds": 226.0,
                        "excerpt": "The Phoenix reimbursement deadline is seventeen days.",
                        "full_text": "The Phoenix reimbursement deadline is seventeen days.",
                    }
                ],
            },
        },
    )

    response = client.get(reverse("chat:conversation", args=(conversation.pk,)))

    assert response.status_code == 200
    assert b"[E1] Quarterly HR Meeting" in response.content
    assert b"03:14" in response.content
    assert b"03:46" in response.content
    assert b"Play from 03:14" in response.content
    assert b"audio-" in response.content


@pytest.mark.django_db
def test_grounded_generation_abstains_before_provider_when_evidence_is_weak(
    conversation,
):
    knowledge_base = KnowledgeBase.objects.create(
        name="VinaQuick Test",
        slug="vinaquick-chat-test",
    )
    conversation.knowledge_base = knowledge_base
    conversation.save(update_fields=("knowledge_base", "updated_at"))
    provider = FakeProvider()

    assistant = generation.send_message(
        conversation,
        "What is the MacroSoft leave policy?",
        [],
        provider=provider,
        retrieval_provider=TestEmbeddingProvider(),
        vector_store=FakeVectorStore(distance=1.1),
    )

    assert provider.request is None
    assert assistant.content == generation.ABSTENTION_TEXT
    assert assistant.generation_metadata["status"] == "abstained"
    assert assistant.generation_metadata["grounding"]["generation_skipped"] is True


@pytest.mark.django_db
def test_invalid_grounding_citation_fails_safe(conversation):
    knowledge_base = KnowledgeBase.objects.create(
        name="MacroSoft Citation Test",
        slug="macrosoft-citation-test",
    )
    conversation.knowledge_base = knowledge_base
    conversation.save(update_fields=("knowledge_base", "updated_at"))
    provider = FakeProvider()
    provider.result = GenerationResult(
        content="Confident but unsupported.",
        provider="fake",
        model=conversation.model,
        thinking_level=conversation.thinking_level,
        grounding={"status": "supported", "citations": ["E99"]},
    )

    assistant = generation.send_message(
        conversation,
        "What is the expense deadline?",
        [],
        provider=provider,
        retrieval_provider=TestEmbeddingProvider(),
        vector_store=FakeVectorStore(),
    )

    assert assistant.content == generation.ABSTENTION_TEXT
    assert assistant.generation_metadata["grounding"]["citations"] == []
    assert (
        assistant.generation_metadata["grounding"]["citation_validation_failed"] is True
    )


@pytest.mark.django_db
def test_general_gemini_mode_does_not_call_embeddings(conversation, fake_provider):
    class ExplodingEmbeddingProvider:
        def embed_query(self, _text: str) -> list[float]:
            raise AssertionError("General Gemini mode must not embed queries")

    assistant = generation.send_message(
        conversation,
        "Stay in general Gemini mode.",
        [],
        provider=fake_provider,
        retrieval_provider=ExplodingEmbeddingProvider(),
        vector_store=FakeVectorStore(),
    )

    assert assistant.generation_metadata.get("grounding") is None


@pytest.mark.django_db
def test_none_source_normalizes_exploration_and_hides_grounding_controls(
    client, conversation, fake_provider
):
    knowledge_base = KnowledgeBase.objects.create(
        name="VinaQuick State Test",
        slug="vinaquick-state-test",
    )
    conversation.knowledge_base = knowledge_base
    conversation.rag_strategy = "hybrid"
    conversation.exploration_enabled = True
    conversation.save(
        update_fields=(
            "knowledge_base",
            "rag_strategy",
            "exploration_enabled",
            "updated_at",
        )
    )

    response = client.post(
        reverse("chat:update_settings", args=(conversation.pk,)),
        {
            "knowledge_base": "none",
            "rag_strategy": "hybrid",
            "exploration_enabled": "on",
        },
    )

    conversation.refresh_from_db()
    assert conversation.knowledge_base_id is None
    assert conversation.exploration_enabled is False
    assert b'id="rag-strategy"' not in response.content
    assert b"Explore knowledge" not in response.content

    class ExplodingEmbeddingProvider:
        def embed_query(self, _text: str) -> list[float]:
            raise AssertionError("General Gemini must not query embeddings")

    assistant = generation.send_message(
        conversation,
        "General answer only.",
        [],
        provider=fake_provider,
        retrieval_provider=ExplodingEmbeddingProvider(),
        vector_store=FakeVectorStore(),
    )
    assert fake_provider.request is not None
    assert fake_provider.request.grounding is None
    assert assistant.generation_metadata.get("grounding") is None


@pytest.mark.django_db
def test_strict_source_normalizes_crafted_explore_request(client, conversation):
    knowledge_base = KnowledgeBase.objects.create(
        name="Strict State Test",
        slug="strict-state-test",
    )
    response = client.post(
        reverse("chat:update_settings", args=(conversation.pk,)),
        {
            "knowledge_base": str(knowledge_base.pk),
            "rag_strategy": "strict",
            "exploration_enabled": "on",
        },
    )

    conversation.refresh_from_db()
    assert response.status_code == 200
    assert conversation.knowledge_base_id == knowledge_base.pk
    assert conversation.rag_strategy == "strict"
    assert conversation.exploration_enabled is False
    assert b"Unavailable in Strict mode" in response.content
    assert b"data-exploration-hint" in response.content


@pytest.mark.django_db
def test_knowledge_explore_empty_state_is_targeted_and_general_mode_removes_it(
    client, conversation
):
    knowledge_base = KnowledgeBase.objects.create(
        name="Explore State Test",
        slug="explore-state-test",
        generated_starter_questions=["What does this base cover?"],
    )
    response = client.post(
        reverse("chat:update_settings", args=(conversation.pk,)),
        {
            "knowledge_base": str(knowledge_base.pk),
            "rag_strategy": "balanced",
            "exploration_enabled": "on",
        },
        HTTP_HX_REQUEST="true",
    )
    assert b'id="message-list"' in response.content
    assert b"Knowledge exploration" in response.content

    response = client.post(
        reverse("chat:update_settings", args=(conversation.pk,)),
        {
            "knowledge_base": "none",
            "rag_strategy": "hybrid",
            "exploration_enabled": "on",
        },
        HTTP_HX_REQUEST="true",
    )
    assert b"Knowledge exploration" not in response.content
    assert b"General Gemini" in response.content


@pytest.mark.django_db
def test_social_turn_skips_retrieval_even_with_a_selected_knowledge_base(conversation):
    knowledge_base = KnowledgeBase.objects.create(
        name="Social Turn Test",
        slug="social-turn-test",
    )
    conversation.knowledge_base = knowledge_base
    conversation.save(update_fields=("knowledge_base", "updated_at"))
    provider = FakeProvider()

    class ExplodingEmbeddingProvider:
        def embed_query(self, _text: str) -> list[float]:
            raise AssertionError("A social turn must not query embeddings")

    assistant = generation.send_message(
        conversation,
        "Thanks!",
        [],
        provider=provider,
        retrieval_provider=ExplodingEmbeddingProvider(),
        vector_store=FakeVectorStore(),
    )

    assert assistant.content == "You're welcome."
    assert provider.request is None
    assert assistant.generation_metadata["turn_type"] == "conversational"
    assert assistant.generation_metadata["grounding"]["retrieval_skipped"] == (
        "conversational_turn"
    )


@pytest.mark.django_db
def test_manual_rename_survives_first_message_and_emits_targeted_update(
    client, conversation, fake_provider
):
    response = client.post(
        reverse("chat:rename", args=(conversation.pk,)),
        {"title": "  Warranty research  "},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert b"Warranty research" in response.content
    assert "conversation-renamed" in response["HX-Trigger"]
    conversation.refresh_from_db()
    assert conversation.title == "Warranty research"
    assert conversation.title_is_custom is True

    client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {"prompt": "Keep this name."},
        HTTP_HX_REQUEST="true",
    )
    conversation.refresh_from_db()
    assert conversation.title == "Warranty research"


@pytest.mark.django_db
def test_empty_rename_is_rejected(client, conversation):
    response = client.post(
        reverse("chat:rename", args=(conversation.pk,)),
        {"title": "   "},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert b"cannot be empty" in response.content
    conversation.refresh_from_db()
    assert conversation.title_is_custom is False


@pytest.mark.django_db
def test_pinning_updates_sidebar_without_replacing_workbench(client, conversation):
    other = Conversation.objects.create(title="Pinned later")

    response = client.post(
        reverse("chat:toggle_pin", args=(other.pk,)),
        {"current_conversation": conversation.pk},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert response["X-GroundedChat-Result"] == "success"
    assert b'id="conversation-sidebar-region"' in response.content
    assert b'id="conversation-region"' not in response.content
    other.refresh_from_db()
    assert other.is_pinned is True
    assert list(active_conversations()[:2]) == [other, conversation]


@pytest.mark.django_db
def test_archive_and_restore_keep_conversation_data(client, conversation):
    Message.objects.create(
        conversation=conversation,
        role="user",
        content="Keep this history",
    )
    other = Conversation.objects.create(title="Replacement")

    response = client.post(
        reverse("chat:archive", args=(conversation.pk,)),
        {"current_conversation": other.pk},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert b"Archived" in response.content
    conversation.refresh_from_db()
    assert conversation.archived_at is not None
    assert conversation.messages.count() == 1

    response = client.post(
        reverse("chat:restore", args=(conversation.pk,)),
        {"current_conversation": other.pk},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    conversation.refresh_from_db()
    assert conversation.archived_at is None
    assert b"Archived" not in response.content


@pytest.mark.django_db
def test_archiving_current_conversation_redirects_to_active_replacement(
    client,
    conversation,
):
    response = client.post(
        reverse("chat:archive", args=(conversation.pk,)),
        {"current_conversation": conversation.pk},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 204
    replacement_url = response["HX-Redirect"]
    conversation.refresh_from_db()
    assert conversation.archived_at is not None
    assert replacement_url != reverse("chat:conversation", args=(conversation.pk,))
    replacement = Conversation.objects.exclude(pk=conversation.pk).get()
    assert replacement_url == reverse("chat:conversation", args=(replacement.pk,))


@pytest.mark.django_db
def test_delete_removes_chat_attachments_but_not_knowledge_data(
    client,
    conversation,
    settings,
    tmp_path: Path,
):
    settings.MEDIA_ROOT = tmp_path
    message = Message.objects.create(
        conversation=conversation,
        role="user",
        content="Attached note",
    )
    attachment = MessageAttachment.objects.create(
        message=message,
        original_name="note.txt",
        mime_type="text/plain",
        size_bytes=4,
    )
    attachment.file.save("note.txt", ContentFile(b"note"), save=True)
    attachment_path = Path(attachment.file.path)
    other = Conversation.objects.create(title="Keep me")

    response = client.post(
        reverse("chat:delete", args=(conversation.pk,)),
        {"current_conversation": other.pk},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert not Conversation.objects.filter(pk=conversation.pk).exists()
    assert not Message.objects.filter(pk=message.pk).exists()
    assert not attachment_path.exists()
    assert Conversation.objects.filter(pk=other.pk).exists()
