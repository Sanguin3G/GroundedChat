"""Run Settings: validation rules, normalization, and targeted HTMX fragments."""

from __future__ import annotations

import pytest
from django.urls import reverse

from groundedchat.apps.chat.services import generation
from groundedchat.testing import FakeEmbeddings, StaticVectorStore, vector_match

pytestmark = pytest.mark.django_db


def save(client, conversation, htmx=True, **data):
    headers = {"HTTP_HX_REQUEST": "true"} if htmx else {}
    response = client.post(
        reverse("chat:update_settings", args=(conversation.pk,)), data, **headers
    )
    conversation.refresh_from_db()
    return response


def test_full_page_save_persists_model_and_thinking(client, conversation):
    response = save(
        client,
        conversation,
        htmx=False,
        model="gemini-4-hydrogen",
        thinking_level="xhigh",
    )

    assert response["X-GroundedChat-Result"] == "success"
    assert (conversation.model, conversation.thinking_level) == (
        "gemini-4-hydrogen",
        "xhigh",
    )
    assert b"Gemini 4 Hydrogen" in response.content
    assert b"Changes save automatically" in response.content
    # Controls swapped in by New Chat must still save, to the conversation shown.
    assert b'hx-trigger="change[target.matches(' in response.content
    assert (
        f'data-settings-url="/conversation/{conversation.pk}/settings/"'.encode()
        in response.content
    )


def test_unsupported_thinking_level_falls_back_to_default(client, conversation):
    conversation.thinking_level = "minimal"
    conversation.save()

    response = save(
        client, conversation, model="gemini-4-hydrogen", thinking_level="minimal"
    )

    assert conversation.thinking_level == "default"
    assert b'value="xhigh"' in response.content
    assert b'value="minimal"' not in response.content


def test_htmx_save_returns_only_the_affected_fragments(
    client, conversation, knowledge_base
):
    response = save(client, conversation, knowledge_base=str(knowledge_base.pk))

    assert response["X-GroundedChat-Result"] == "success"
    html = response.content
    assert b'id="settings-capabilities"' in html
    assert b'id="generation-indicator"' in html
    assert "MacroSoft Vietnam · Balanced".encode() in html
    assert b'id="message-list"' not in html
    assert b'id="conversation-sidebar-region"' not in html


def test_unknown_knowledge_base_is_rejected(client, conversation):
    response = save(client, conversation, knowledge_base="999")

    assert response["X-GroundedChat-Result"] == "error"
    assert b"Unable to save" in response.content
    assert conversation.knowledge_base_id is None


def test_choosing_none_turns_off_retrieval_and_exploration(
    client, grounded_conversation, fake_provider
):
    conversation = grounded_conversation
    conversation.rag_strategy, conversation.exploration_enabled = "hybrid", True
    conversation.save()

    response = save(
        client,
        conversation,
        htmx=False,
        knowledge_base="none",
        rag_strategy="hybrid",
        exploration_enabled="on",
    )

    assert conversation.knowledge_base_id is None
    assert conversation.exploration_enabled is False
    assert b'id="rag-strategy"' not in response.content
    assistant = generation.send_message(
        conversation,
        "General answer only.",
        [],
        provider=fake_provider,
        retrieval_provider=FakeEmbeddings(forbidden=True),
        vector_store=StaticVectorStore(vector_match()),
    )
    assert fake_provider.request.grounding is None
    assert assistant.generation_metadata.get("grounding") is None


def test_strict_mode_ignores_a_crafted_explore_request(
    client, conversation, knowledge_base
):
    response = save(
        client,
        conversation,
        htmx=False,
        knowledge_base=str(knowledge_base.pk),
        rag_strategy="strict",
        exploration_enabled="on",
    )

    assert (conversation.rag_strategy, conversation.exploration_enabled) == (
        "strict",
        False,
    )
    assert b"Unavailable in Strict mode" in response.content


def test_empty_state_follows_the_selected_source(client, conversation, knowledge_base):
    knowledge_base.generated_starter_questions = ["What does this base cover?"]
    knowledge_base.save()

    response = save(
        client,
        conversation,
        knowledge_base=str(knowledge_base.pk),
        exploration_enabled="on",
    )
    assert b'id="empty-state-region"' in response.content
    assert b"Knowledge exploration" in response.content

    response = save(client, conversation, knowledge_base="none")
    assert b"Knowledge exploration" not in response.content
    assert b"Ask with sources." in response.content
