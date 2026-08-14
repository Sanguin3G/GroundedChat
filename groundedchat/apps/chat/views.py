from __future__ import annotations

import json

from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import (
    RAG_STRATEGY_CHOICES,
    SUPPORTED_MODEL_CHOICES,
    THINKING_LEVEL_CHOICES,
    Conversation,
    Message,
)
from .providers import (
    SUPPORTED_MODELS,
    SUPPORTED_THINKING_LEVELS,
    ProviderError,
)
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


def home(request: HttpRequest) -> HttpResponse:
    """Render the latest local conversation, creating an empty one if needed."""
    conversation = active_conversations().first()
    if conversation is None:
        conversation = Conversation.objects.create()
    return _render_workspace(request, conversation)


def conversation_page(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Open a persisted conversation."""
    conversation = _get_conversation(conversation_id)
    return _render_workspace(request, conversation)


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
    """Persist explicit model and thinking choices for one conversation."""
    conversation = _get_conversation(conversation_id)
    try:
        _apply_settings(
            conversation,
            request.POST.get("model"),
            request.POST.get("thinking_level"),
            request.POST.get("knowledge_base"),
            request.POST.get("rag_strategy"),
            request.POST.get("exploration_enabled"),
        )
    except ValueError as error:
        return _render_workspace(
            request,
            conversation,
            error_message=str(error),
            result="error",
        )
    return _render_workspace(request, conversation, result="success")


@require_POST
def send_message_view(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Validate, persist, generate, and render one user turn."""
    conversation = _get_conversation(conversation_id)
    was_archived = conversation.archived_at is not None
    prompt = request.POST.get("prompt", "")
    uploaded_files = request.FILES.getlist("attachments")
    try:
        send_message(conversation, prompt, uploaded_files)
    except (
        AttachmentValidationError,
        EmptyPromptError,
        ProviderError,
        ValueError,
    ) as error:
        if isinstance(error, ProviderError):
            error_message = error.user_message
        else:
            error_message = str(error)
        return _render_workspace(
            request,
            conversation,
            error_message=error_message,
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
    current_id = _posted_current_conversation_id(request)
    archive_conversation(conversation)
    if current_id == conversation.pk:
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
    current_id = _posted_current_conversation_id(request)
    conversation_pk = conversation.pk
    delete_conversation(conversation)
    if current_id == conversation_pk:
        replacement = replacement_conversation(conversation_pk)
        return _redirect_after_lifecycle(request, replacement)
    return _render_sidebar(request, None, result="success")


@require_POST
def rename(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Persist a manual conversation title without replacing the workbench."""
    conversation = _get_conversation(conversation_id)
    title = " ".join(request.POST.get("title", "").split())
    if not title:
        return _render_sidebar(
            request,
            conversation,
            error_message="Conversation names cannot be empty.",
            result="error",
        )
    if len(title) > 120:
        return _render_sidebar(
            request,
            conversation,
            error_message="Conversation names must be 120 characters or fewer.",
            result="error",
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
        Conversation.objects.prefetch_related(
            Prefetch("messages", queryset=message_queryset),
        ),
        pk=conversation_id,
    )


def _render_workspace(
    request: HttpRequest,
    conversation: Conversation,
    *,
    error_message: str = "",
    prompt_value: str = "",
    result: str | None = None,
) -> HttpResponse:
    conversation = _get_conversation(conversation.pk)
    context = {
        **_sidebar_context(conversation),
        "error_message": error_message,
        "prompt_value": prompt_value,
        "settings_status": (
            "Saved"
            if result == "success"
            else "Unable to save"
            if result == "error"
            else "Saved"
        ),
        "supported_models": SUPPORTED_MODEL_CHOICES,
        "thinking_choices": THINKING_LEVEL_CHOICES,
        "rag_strategy_choices": RAG_STRATEGY_CHOICES,
    }
    context["selected_knowledge_base"] = conversation.knowledge_base
    context["effective_rag_mode"] = (
        conversation.rag_strategy if conversation.knowledge_base_id else None
    )
    context["model_label"] = dict(SUPPORTED_MODEL_CHOICES).get(
        conversation.model,
        conversation.model,
    )
    context["thinking_label"] = dict(THINKING_LEVEL_CHOICES).get(
        conversation.thinking_level,
        conversation.thinking_level,
    )
    context["strategy_label"] = dict(RAG_STRATEGY_CHOICES).get(
        conversation.rag_strategy,
        "N/A",
    )
    context["exploration_effective"] = bool(
        conversation.knowledge_base_id
        and conversation.exploration_enabled
        and conversation.rag_strategy != "strict"
    )
    context["starter_questions"] = (
        list(conversation.knowledge_base.generated_starter_questions or [])
        if context["exploration_effective"]
        else []
    )
    context["source_label"] = (
        conversation.knowledge_base.name
        if conversation.knowledge_base
        else "General Gemini"
    )
    latest_assistant = (
        conversation.messages.filter(role="assistant")
        .order_by("-created_at", "-id")
        .first()
    )
    context["explore_questions"] = (
        (latest_assistant.generation_metadata.get("grounding") or {}).get(
            "explore_questions", []
        )
        if latest_assistant
        else []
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
    from groundedchat.apps.knowledge.models import KnowledgeBase

    return {
        "conversation": conversation,
        "conversations": active_conversations()[:50],
        "archived_conversations": archived_conversations()[:50],
        "knowledge_bases": KnowledgeBase.objects.prefetch_related("documents"),
    }


def _posted_current_conversation_id(request: HttpRequest) -> int | None:
    value = request.POST.get("current_conversation")
    try:
        return int(value) if value else None
    except TypeError:
        return None
    except ValueError:
        return None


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


def _apply_settings(
    conversation: Conversation,
    model: str | None,
    thinking_level: str | None,
    knowledge_base_id: str | None = None,
    rag_strategy: str | None = None,
    exploration_enabled: str | None = None,
) -> None:
    changed_fields: list[str] = []
    if model:
        if model not in SUPPORTED_MODELS:
            raise ValueError("Choose one of the supported Gemini models.")
        if conversation.model != model:
            conversation.model = model
            changed_fields.append("model")
    if thinking_level:
        if thinking_level not in SUPPORTED_THINKING_LEVELS:
            raise ValueError("Choose one of the supported thinking levels.")
        if conversation.thinking_level != thinking_level:
            conversation.thinking_level = thinking_level
            changed_fields.append("thinking_level")
    if knowledge_base_id is not None:
        from groundedchat.apps.knowledge.models import KnowledgeBase

        knowledge_base_id = (
            "" if knowledge_base_id in {"none", "null"} else knowledge_base_id
        )
        knowledge_base = (
            KnowledgeBase.objects.filter(pk=knowledge_base_id).first()
            if knowledge_base_id
            else None
        )
        if knowledge_base_id and knowledge_base is None:
            raise ValueError("Choose one of the available knowledge bases.")
        if conversation.knowledge_base_id != getattr(knowledge_base, "pk", None):
            conversation.knowledge_base = knowledge_base
            changed_fields.append("knowledge_base")
    if rag_strategy:
        if rag_strategy not in dict(RAG_STRATEGY_CHOICES):
            raise ValueError("Choose Balanced, Strict, or Hybrid retrieval.")
        if conversation.rag_strategy != rag_strategy:
            conversation.rag_strategy = rag_strategy
            changed_fields.append("rag_strategy")
        if rag_strategy == "strict" and conversation.exploration_enabled:
            conversation.exploration_enabled = False
            changed_fields.append("exploration_enabled")
    if exploration_enabled is not None:
        enabled = exploration_enabled.lower() in {"1", "true", "on", "yes"}
        if (
            conversation.rag_strategy == "strict"
            or conversation.knowledge_base_id is None
        ):
            enabled = False
        if conversation.exploration_enabled != enabled:
            conversation.exploration_enabled = enabled
            changed_fields.append("exploration_enabled")
    elif conversation.knowledge_base_id is None and conversation.exploration_enabled:
        conversation.exploration_enabled = False
        changed_fields.append("exploration_enabled")
    if changed_fields:
        conversation.save(update_fields=(*changed_fields, "updated_at"))


def _is_htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"
