from __future__ import annotations

from django.db.models import Prefetch
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import (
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
from .services.generation import (
    AttachmentValidationError,
    EmptyPromptError,
    send_message,
)


def home(request: HttpRequest) -> HttpResponse:
    """Render the latest local conversation, creating an empty one if needed."""
    conversation = Conversation.objects.order_by("-updated_at", "-id").first()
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
        response = HttpResponse(status=204)
        response["HX-Redirect"] = location
        return response
    return redirect(location)


@require_POST
def update_settings(request: HttpRequest, conversation_id: int) -> HttpResponse:
    """Persist explicit model and thinking choices for one conversation."""
    conversation = _get_conversation(conversation_id)
    try:
        _apply_settings(
            conversation, request.POST.get("model"), request.POST.get("thinking_level")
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
    prompt = request.POST.get("prompt", "")
    uploaded_files = request.FILES.getlist("attachments")
    try:
        _apply_settings(
            conversation,
            request.POST.get("model"),
            request.POST.get("thinking_level"),
        )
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
    return _render_workspace(request, conversation, result="success")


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
        "conversation": conversation,
        "conversations": Conversation.objects.order_by("-updated_at", "-id")[:50],
        "error_message": error_message,
        "prompt_value": prompt_value,
        "supported_models": SUPPORTED_MODEL_CHOICES,
        "thinking_choices": THINKING_LEVEL_CHOICES,
    }
    template_name = (
        "chat/partials/app_shell.html" if _is_htmx(request) else "chat/workbench.html"
    )
    response = render(request, template_name, context)
    if result:
        response["X-GroundedChat-Result"] = result
    return response


def _apply_settings(
    conversation: Conversation,
    model: str | None,
    thinking_level: str | None,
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
    if changed_fields:
        conversation.save(update_fields=(*changed_fields, "updated_at"))


def _is_htmx(request: HttpRequest) -> bool:
    return request.headers.get("HX-Request") == "true"
