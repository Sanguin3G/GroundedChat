from __future__ import annotations

import json

from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from groundedchat.apps.knowledge.models import KnowledgeBase

from .forms import RunSettingsForm
from .models import (
    RAG_STRATEGY_CHOICES,
    SUPPORTED_MODEL_CHOICES,
    THINKING_LEVEL_CHOICES,
    Conversation,
    Message,
)
from .providers import GEMINI_MODELS, ProviderError, thinking_levels_for
from .services.conversations import (
    active_conversations,
    archive_conversation,
    archived_conversations,
    delete_conversation,
    replacement_conversation,
    restore_conversation,
)
from .services.generation import (
    AttachmentValidationError,
    EmptyPromptError,
    retry_message,
    send_message,
)

THINKING_LABELS = dict(THINKING_LEVEL_CHOICES)


def home(request: HttpRequest) -> HttpResponse:
    """Render the latest local conversation, creating an empty one if needed."""
    conversation = active_conversations().first()
    if conversation is None:
        conversation = Conversation.objects.create()
    return _render_workspace(request, conversation)


def conversation_page(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Open a persisted conversation."""
    return _render_workspace(request, _get_conversation(conversation_id))


@require_POST
def new_conversation(request: HttpRequest) -> HttpResponse:
    """Create a blank local conversation without calling Gemini."""
    conversation = Conversation.objects.create()
    location = reverse("chat:conversation", args=(conversation.pk,))
    if _is_htmx(request):
        response = _render_workspace(request, conversation, result="success")
        response["HX-Push-Url"] = location
        response["HX-Trigger"] = json.dumps(
            {"groundedchat:conversation-created": {"conversationId": conversation.pk}}
        )
        return response
    return redirect(location)


@require_POST
def update_settings(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Persist Run Settings and return only the fragments they affect."""
    conversation = _get_conversation(conversation_id)
    form = RunSettingsForm(request.POST, conversation=conversation)
    if form.is_valid():
        form.save()
        error_message, result = "", "success"
    else:
        conversation.refresh_from_db()
        error_message, result = form.first_error(), "error"
    if not _is_htmx(request):
        return _render_workspace(
            request, conversation, error_message=error_message, result=result
        )
    response = render(
        request,
        "chat/partials/settings_update.html",
        _workspace_context(conversation, error_message=error_message, result=result),
    )
    response["X-GroundedChat-Result"] = result
    return response


@require_POST
def send_message_view(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Validate, persist, generate, and render one user turn.

    Provider failures are stored as an assistant error turn, so only input
    validation errors keep the draft in the composer.
    """
    conversation = _get_conversation(conversation_id)
    was_archived = conversation.archived_at is not None
    prompt = request.POST.get("prompt", "")
    try:
        send_message(conversation, prompt, request.FILES.getlist("attachments"))
    except (AttachmentValidationError, EmptyPromptError) as error:
        return _render_workspace(
            request,
            conversation,
            error_message=str(error),
            prompt_value=prompt,
            result="error",
        )
    if was_archived:
        restore_conversation(conversation)
    return _render_workspace(request, conversation, result="success")


@require_POST
def retry_message_view(
    request: HttpRequest, conversation_id: int, message_id: int
) -> HttpResponse:
    """Regenerate one assistant answer without adding another user turn."""
    conversation = _get_conversation(conversation_id)
    assistant_message = get_object_or_404(
        Message,
        pk=message_id,
        conversation=conversation,
        role="assistant",
    )
    try:
        retry_message(conversation, assistant_message)
    except (ProviderError, ValueError) as error:
        error_message = (
            error.user_message if isinstance(error, ProviderError) else str(error)
        )
        return _render_workspace(
            request,
            conversation,
            error_message=error_message,
            result="error",
        )
    return _render_workspace(request, conversation, result="success")


@require_POST
def toggle_pin(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Toggle a conversation's pinned state."""
    conversation = _get_conversation(conversation_id)
    conversation.is_pinned = not conversation.is_pinned
    conversation.save(update_fields=("is_pinned", "updated_at"))
    return _render_sidebar(request, conversation, result="success")


@require_POST
def archive(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Archive a conversation, redirecting away if it is currently open."""
    conversation = _get_conversation(conversation_id)
    archive_conversation(conversation)
    if _posted_current_conversation_id(request) == conversation.pk:
        replacement = replacement_conversation(conversation.pk)
        return _redirect_after_lifecycle(request, replacement)
    return _render_sidebar(request, conversation, result="success")


@require_POST
def restore(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Restore an archived conversation to the active list."""
    conversation = _get_conversation(conversation_id)
    restore_conversation(conversation)
    return _render_sidebar(request, conversation, result="success")


@require_POST
def delete(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Permanently delete a conversation and its local chat attachments."""
    conversation = _get_conversation(conversation_id)
    conversation_pk = conversation.pk
    delete_conversation(conversation)
    if _posted_current_conversation_id(request) == conversation_pk:
        replacement = replacement_conversation(conversation_pk)
        return _redirect_after_lifecycle(request, replacement)
    return _render_sidebar(request, None, result="success")


@require_POST
def rename(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Persist a manual conversation title without replacing the workbench."""
    conversation = _get_conversation(conversation_id)
    title = " ".join(request.POST.get("title", "").split())
    error_message = ""
    if not title:
        error_message = "Conversation names cannot be empty."
    elif len(title) > 120:
        error_message = "Conversation names must be 120 characters or fewer."
    if error_message:
        return _render_sidebar(
            request, conversation, error_message=error_message, result="error"
        )
    conversation.title = title
    conversation.title_is_custom = True
    conversation.save(update_fields=("title", "title_is_custom", "updated_at"))
    response = _render_sidebar(request, conversation, result="success")
    response["HX-Trigger"] = json.dumps(
        {
            "groundedchat:conversation-renamed": {
                "conversationId": conversation.pk,
                "title": conversation.title,
            }
        }
    )
    return response


def _get_conversation(conversation_id: int) -> Conversation:
    message_queryset = Message.objects.prefetch_related("attachments").order_by(
        "created_at",
        "id",
    )
    return get_object_or_404(
        Conversation.objects.select_related("knowledge_base").prefetch_related(
            Prefetch("messages", queryset=message_queryset),
        ),
        pk=conversation_id,
    )


def _workspace_context(
    conversation: Conversation,
    *,
    error_message: str = "",
    prompt_value: str = "",
    result: str | None = None,
) -> dict[str, object]:
    knowledge_base = conversation.knowledge_base
    exploration_effective = bool(
        knowledge_base
        and conversation.exploration_enabled
        and conversation.rag_strategy != "strict"
    )
    latest_assistant = (
        conversation.messages.filter(role="assistant")
        .order_by("-created_at", "-id")
        .first()
    )
    latest_grounding = (
        latest_assistant.generation_metadata.get("grounding") or {}
        if latest_assistant
        else {}
    )
    model_spec = GEMINI_MODELS.get(conversation.model)
    return {
        **_sidebar_context(conversation),
        "error_message": error_message,
        "prompt_value": prompt_value,
        "settings_status": "Unable to save" if result == "error" else "Saved",
        "supported_models": SUPPORTED_MODEL_CHOICES,
        "model_note": model_spec.note if model_spec else "",
        "thinking_choices": [
            (level, THINKING_LABELS[level])
            for level in thinking_levels_for(conversation.model)
        ],
        "rag_strategy_choices": RAG_STRATEGY_CHOICES,
        "selected_knowledge_base": knowledge_base,
        "effective_rag_mode": conversation.rag_strategy if knowledge_base else None,
        "model_label": model_spec.label if model_spec else conversation.model,
        "thinking_label": THINKING_LABELS.get(
            conversation.thinking_level, conversation.thinking_level
        ),
        "strategy_label": dict(RAG_STRATEGY_CHOICES).get(
            conversation.rag_strategy, "N/A"
        ),
        "exploration_effective": exploration_effective,
        "starter_questions": (
            list(knowledge_base.generated_starter_questions or [])
            if exploration_effective
            else []
        ),
        "source_label": knowledge_base.name if knowledge_base else "General Gemini",
        "explore_questions": latest_grounding.get("explore_questions", []),
    }


def _render_workspace(
    request: HttpRequest,
    conversation: Conversation,
    *,
    error_message: str = "",
    prompt_value: str = "",
    result: str | None = None,
) -> HttpResponse:
    conversation = _get_conversation(conversation.pk)
    context = _workspace_context(
        conversation,
        error_message=error_message,
        prompt_value=prompt_value,
        result=result,
    )
    template_name = (
        "chat/partials/app_shell.html" if _is_htmx(request) else "chat/workbench.html"
    )
    response = render(request, template_name, context)
    if result:
        response["X-GroundedChat-Result"] = result
    return response


def _render_sidebar(
    request: HttpRequest,
    conversation: Conversation | None,
    *,
    error_message: str = "",
    result: str | None = None,
) -> HttpResponse:
    """Render only the sidebar for narrow lifecycle actions."""
    context = _sidebar_context(conversation)
    context["sidebar_error"] = error_message
    response = render(
        request,
        "chat/partials/conversation_sidebar.html",
        context,
    )
    if result:
        response["X-GroundedChat-Result"] = result
    return response


def _sidebar_context(conversation: Conversation | None) -> dict[str, object]:
    return {
        "conversation": conversation,
        "conversations": active_conversations()[:50],
        "archived_conversations": archived_conversations()[:50],
        "knowledge_bases": KnowledgeBase.objects.prefetch_related("documents"),
    }


def _posted_current_conversation_id(request: HttpRequest) -> int | None:
    value = request.POST.get("current_conversation", "")
    return int(value) if value.isdigit() else None


def _redirect_after_lifecycle(
    request: HttpRequest,
    conversation: Conversation,
) -> HttpResponse:
    location = reverse("chat:conversation", args=(conversation.pk,))
    if _is_htmx(request):
        response = HttpResponse(status=204)
        response["HX-Redirect"] = location
        return response
    return redirect(location)


def _is_htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"
