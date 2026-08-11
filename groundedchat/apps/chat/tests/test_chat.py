from __future__ import annotations

from pathlib import Path

import pytest
from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from groundedchat.apps.chat.models import Conversation, Message
from groundedchat.apps.chat.providers import (
    GenerationRequest,
    GenerationResult,
    ProviderConfigurationError,
    ProviderRateLimitError,
)
from groundedchat.apps.chat.services import generation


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
    assert list(conversation.messages.all()) == [first, second]
    assert second.created_at >= first.created_at


@pytest.mark.django_db
def test_new_conversation_does_not_call_provider(client) -> None:
    response = client.post(reverse("chat:new_conversation"))

    assert response.status_code == 302
    assert Conversation.objects.count() == 1
    assert response["Location"].endswith("/conversation/1/")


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
    response = client.post(
        reverse("chat:send_message", args=(conversation.pk,)),
        {
            "prompt": "Use the selected thinking level.",
            "model": conversation.model,
            "thinking_level": "high",
        },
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
