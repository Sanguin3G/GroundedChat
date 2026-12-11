"""Workbench pages, sending, failures, attachments, and conversation management."""

from __future__ import annotations

from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from groundedchat.apps.chat.models import Conversation, Message, MessageAttachment
from groundedchat.apps.chat.providers import (
    ProviderConfigurationError,
    ProviderRateLimitError,
)
from groundedchat.apps.chat.services import generation
from groundedchat.apps.chat.services.conversations import active_conversations
from groundedchat.testing import (
    FakeGenerationProvider,
    generation_result,
    pdf_upload,
    png_upload,
)

pytestmark = pytest.mark.django_db


def send(client, conversation, htmx=True, **data):
    headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
    return client.post(
        reverse("chat:send_message", args=(conversation.pk,)), data, **headers
    )


def use_provider(monkeypatch, provider):
    monkeypatch.setattr(generation, "get_generation_provider", lambda: provider)
    return provider


# Pages and markup --------------------------------------------------------


def test_root_page_creates_conversation_with_stable_workbench_regions(client):
    response = client.get(reverse("chat:home"))

    assert response.status_code == 200
    assert Conversation.objects.count() == 1
    html = response.content
    for fragment in (
        b'id="message-scroll"',
        b'hx-target="#message-list"',
        b'id="settings-save-status"',
        b'hx-sync="this:queue last"',
        # The attachment menu is hidden before Alpine hydrates.
        b'id="attachment-menu-panel" class="attachment-menu__panel" x-show="uploadMenuOpen" x-cloak style="display: none"',
        b'data-sidebar-section="conversations" open>',
        b'data-sidebar-section="knowledge" open>',
        b"<kbd>Enter</kbd> to send",
    ):
        assert fragment in html, fragment
    assert b'hx-target="#app-shell"' not in html
    send_form = html.split(b'data-chat-action="send"', 1)[1].split(b"</form>", 1)[0]
    assert b"#settings-region:outerHTML" not in send_form
    assert b"#composer-settings:outerHTML" in html


def test_message_actions_render_for_user_and_assistant(client, conversation):
    user = Message.objects.create(conversation=conversation, role="user", content="Q")
    assistant = Message.objects.create(
        conversation=conversation,
        role="assistant",
        content="A",
        generation_metadata={"status": "success", "latency_ms": 10},
    )

    html = client.get(reverse("chat:conversation", args=(conversation.pk,))).content

    for label in (b"Copy message", b"Edit message", b"Copy response", b"Try again"):
        assert b'aria-label="' + label + b'"' in html
    assert (
        reverse("chat:retry_message", args=(conversation.pk, assistant.pk)).encode()
        in html
    )
    assert f'data-edit-message="message-body-{user.pk}"'.encode() in html
    assert b"data-process-message-id=" in html


def test_conversation_defaults_and_message_ordering(conversation):
    first = Message.objects.create(conversation=conversation, role="user", content="1")
    second = Message.objects.create(
        conversation=conversation, role="assistant", content="2"
    )

    assert conversation.model == "gemini-3.5-flash-lite"
    assert conversation.thinking_level == "default"
    assert not conversation.is_pinned and conversation.archived_at is None
    assert list(conversation.messages.all()) == [first, second]


# Sending -----------------------------------------------------------------


def test_send_persists_turns_metadata_and_title(client, conversation, fake_provider):
    response = send(client, conversation, prompt="  Explain   the idea simply.  ")

    assert response["X-GroundedChat-Result"] == "success"
    user, assistant = conversation.messages.order_by("created_at", "id")
    assert user.content == "Explain the idea simply."
    assert assistant.generation_metadata["provider"] == "fake"
    assert assistant.generation_metadata["latency_ms"] == 42
    assert assistant.generation_metadata["thought_summary"]
    conversation.refresh_from_db()
    assert conversation.title == "Explain the idea simply."
    assert [m.content for m in fake_provider.request.messages] == [user.content]


def test_send_uses_the_saved_thinking_level(client, conversation, fake_provider):
    client.post(
        reverse("chat:update_settings", args=(conversation.pk,)),
        {"thinking_level": "high"},
    )
    send(client, conversation, prompt="Think hard.")

    assert fake_provider.request.thinking_level == "high"


def test_retry_replaces_answer_without_duplicating_user_turn(
    client, conversation, fake_provider
):
    Message.objects.create(conversation=conversation, role="user", content="Retry")
    old = Message.objects.create(
        conversation=conversation, role="assistant", content="Old"
    )

    response = client.post(
        reverse("chat:retry_message", args=(conversation.pk, old.pk)),
        HTTP_HX_REQUEST="true",
    )

    assert response["X-GroundedChat-Result"] == "success"
    assert conversation.messages.count() == 2
    old.refresh_from_db()
    assert old.content == fake_provider.results[0].content


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (ProviderConfigurationError(), b"Gemini is not configured yet"),
        (ProviderRateLimitError(), b"currently rate limited"),
    ],
)
def test_provider_failure_becomes_a_retryable_error_turn(
    client, conversation, monkeypatch, error, message
):
    use_provider(monkeypatch, FakeGenerationProvider(error))

    response = send(client, conversation, prompt="Answer after a failure")

    assert response["X-GroundedChat-Result"] == "success"
    assert message in response.content
    assert b"Traceback" not in response.content
    user, failed = conversation.messages.order_by("created_at", "id")
    assert failed.generation_metadata["status"] == "error"

    use_provider(monkeypatch, FakeGenerationProvider())
    client.post(
        reverse("chat:retry_message", args=(conversation.pk, failed.pk)),
        HTTP_HX_REQUEST="true",
    )
    failed.refresh_from_db()
    assert failed.generation_metadata["status"] == "success"
    assert conversation.messages.count() == 2


def test_failed_turns_are_left_out_of_model_history(client, conversation, monkeypatch):
    use_provider(monkeypatch, FakeGenerationProvider(ProviderRateLimitError()))
    send(client, conversation, prompt="First try")
    provider = use_provider(monkeypatch, FakeGenerationProvider())
    send(client, conversation, prompt="Second try")

    assert [m.content for m in provider.request.messages] == ["Second try"]


def test_image_attachment_is_persisted_and_sent(client, conversation, fake_provider):
    send(client, conversation, prompt="What is in this?", attachments=png_upload())

    attachment = conversation.messages.get(role="user").attachments.get()
    assert (attachment.original_name, attachment.mime_type) == (
        "diagram.png",
        "image/png",
    )
    assert fake_provider.request.attachments[0].data.startswith(b"\x89PNG")


def test_attachment_only_message_is_titled_after_the_file(
    client, conversation, fake_provider
):
    send(client, conversation, htmx=False, prompt="", attachments=pdf_upload())

    conversation.refresh_from_db()
    assert conversation.title == "notes.pdf"
    assert fake_provider.request.attachments[0].mime_type == "application/pdf"


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ({"prompt": "   "}, b"Write a message"),
        (
            {
                "prompt": "Read this",
                "attachments": SimpleUploadedFile(
                    "script.exe", b"MZ", content_type="application/octet-stream"
                ),
            },
            b"not supported",
        ),
    ],
)
def test_invalid_submission_is_rejected_before_generation(
    client, conversation, fake_provider, data, message
):
    response = send(client, conversation, htmx=False, **data)

    assert message in response.content
    assert Message.objects.count() == 0
    assert fake_provider.calls == 0


def test_markdown_output_is_sanitized(client, conversation, monkeypatch):
    use_provider(
        monkeypatch,
        FakeGenerationProvider(
            generation_result(
                '<script>alert("x")</script> **bold** [bad](javascript:alert(1))'
            )
        ),
    )

    html = send(client, conversation, htmx=False, prompt="Render safely").content

    assert b"<script>" not in html
    assert b"<strong>bold</strong>" in html
    assert b"javascript" not in html


# Conversation management -------------------------------------------------


@pytest.mark.parametrize("htmx", [False, True])
def test_new_conversation_does_not_call_provider(client, fake_provider, htmx):
    headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
    response = client.post(reverse("chat:new_conversation"), **headers)

    assert Conversation.objects.count() == 1
    assert fake_provider.calls == 0
    if htmx:
        assert response["HX-Push-Url"].endswith("/conversation/1/")
        assert b'id="conversation-region"' in response.content
    else:
        assert response["Location"].endswith("/conversation/1/")


def test_manual_rename_survives_first_message(client, conversation, fake_provider):
    url = reverse("chat:rename", args=(conversation.pk,))
    response = client.post(
        url, {"title": "  Warranty research  "}, HTTP_HX_REQUEST="true"
    )

    assert "conversation-renamed" in response["HX-Trigger"]
    send(client, conversation, prompt="Keep this name.")
    conversation.refresh_from_db()
    assert (conversation.title, conversation.title_is_custom) == (
        "Warranty research",
        True,
    )

    response = client.post(url, {"title": "   "}, HTTP_HX_REQUEST="true")
    assert b"cannot be empty" in response.content


def test_pinning_updates_only_the_sidebar(client, conversation):
    other = Conversation.objects.create(title="Pinned later")

    response = client.post(
        reverse("chat:toggle_pin", args=(other.pk,)),
        {"current_conversation": conversation.pk},
        HTTP_HX_REQUEST="true",
    )

    assert b'id="conversation-sidebar-region"' in response.content
    assert b'id="conversation-region"' not in response.content
    assert list(active_conversations()[:2]) == [other, conversation]


def test_archive_and_restore_keep_conversation_data(client, conversation):
    Message.objects.create(conversation=conversation, role="user", content="Keep")
    other = Conversation.objects.create(title="Replacement")
    data = {"current_conversation": other.pk}

    client.post(
        reverse("chat:archive", args=(conversation.pk,)), data, HTTP_HX_REQUEST="true"
    )
    conversation.refresh_from_db()
    assert conversation.archived_at is not None
    assert conversation.messages.count() == 1

    client.post(
        reverse("chat:restore", args=(conversation.pk,)), data, HTTP_HX_REQUEST="true"
    )
    conversation.refresh_from_db()
    assert conversation.archived_at is None


def test_archiving_current_conversation_redirects_to_a_replacement(
    client, conversation
):
    response = client.post(
        reverse("chat:archive", args=(conversation.pk,)),
        {"current_conversation": conversation.pk},
        HTTP_HX_REQUEST="true",
    )

    replacement = Conversation.objects.exclude(pk=conversation.pk).get()
    assert response.status_code == 204
    assert response["HX-Redirect"] == reverse(
        "chat:conversation", args=(replacement.pk,)
    )


def test_delete_removes_chat_attachments_but_not_knowledge_data(
    client, conversation, knowledge_base
):
    message = Message.objects.create(
        conversation=conversation, role="user", content="Attached note"
    )
    attachment = MessageAttachment.objects.create(
        message=message, original_name="note.txt", mime_type="text/plain", size_bytes=4
    )
    attachment.file.save("note.txt", ContentFile(b"note"), save=True)
    path = Path(attachment.file.path)
    other = Conversation.objects.create(title="Keep me")

    client.post(
        reverse("chat:delete", args=(conversation.pk,)),
        {"current_conversation": other.pk},
        HTTP_HX_REQUEST="true",
    )

    assert not Conversation.objects.filter(pk=conversation.pk).exists()
    assert not path.exists()
    assert Conversation.objects.filter(pk=other.pk).exists()
    assert type(knowledge_base).objects.filter(pk=knowledge_base.pk).exists()
