"""Conversation generation workflow and conservative attachment validation."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import PurePath

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile

from ..models import Conversation, Message, MessageAttachment
from ..providers import (
    AttachmentInput,
    GenerationProvider,
    GenerationRequest,
    MessageInput,
)
from ..providers.gemini import GeminiGenerationProvider

SUPPORTED_ATTACHMENTS = {
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/webp": {".webp"},
    "application/pdf": {".pdf"},
}
MAX_ATTACHMENT_BYTES = settings.CHAT_MAX_ATTACHMENT_BYTES


class AttachmentValidationError(ValueError):
    """A user-facing attachment validation failure."""


class EmptyPromptError(ValueError):
    """The request contained neither text nor an attachment."""


def get_generation_provider() -> GenerationProvider:
    """Construct the only Day 1 provider at the external integration boundary."""
    return GeminiGenerationProvider(api_key=settings.GEMINI_API_KEY)


def validate_attachment(uploaded_file: UploadedFile) -> None:
    """Apply development-scale type, extension, size, and signature checks."""
    if uploaded_file.size > MAX_ATTACHMENT_BYTES:
        limit_mb = MAX_ATTACHMENT_BYTES // (1024 * 1024)
        raise AttachmentValidationError(
            f"{uploaded_file.name} is too large. Attachments must be {limit_mb} MB or smaller.",
        )

    mime_type = (uploaded_file.content_type or "").lower()
    suffix = PurePath(uploaded_file.name).suffix.lower()
    allowed_extensions = SUPPORTED_ATTACHMENTS.get(mime_type)
    if allowed_extensions is None or suffix not in allowed_extensions:
        raise AttachmentValidationError(
            f"{uploaded_file.name} is not supported. Use PNG, JPEG, WEBP, or PDF files.",
        )

    uploaded_file.seek(0)
    header = uploaded_file.read(16)
    uploaded_file.seek(0)
    valid_signature = (
        (mime_type == "application/pdf" and header.startswith(b"%PDF-"))
        or (mime_type == "image/png" and header.startswith(b"\x89PNG\r\n\x1a\n"))
        or (mime_type == "image/jpeg" and header.startswith(b"\xff\xd8\xff"))
        or (
            mime_type == "image/webp"
            and header[:4] == b"RIFF"
            and header[8:12] == b"WEBP"
        )
    )
    if not valid_signature:
        raise AttachmentValidationError(
            f"{uploaded_file.name} does not match its declared file type.",
        )


def send_message(
    conversation: Conversation,
    prompt: str,
    uploaded_files: Sequence[UploadedFile],
    provider: GenerationProvider | None = None,
) -> Message:
    """Persist a user turn, call Gemini, and persist a successful assistant turn."""
    clean_prompt = " ".join(prompt.split())
    if not clean_prompt and not uploaded_files:
        raise EmptyPromptError("Write a message or attach a file before sending.")

    for uploaded_file in uploaded_files:
        validate_attachment(uploaded_file)

    is_first_message = not conversation.messages.filter(role="user").exists()
    user_content = clean_prompt or "Please analyze the attached file."
    user_message = Message.objects.create(
        conversation=conversation,
        role="user",
        content=user_content,
    )

    for uploaded_file in uploaded_files:
        MessageAttachment.objects.create(
            message=user_message,
            file=uploaded_file,
            original_name=uploaded_file.name,
            mime_type=uploaded_file.content_type,
            size_bytes=uploaded_file.size,
        )

    if is_first_message:
        conversation.title = local_title(clean_prompt, uploaded_files)
        conversation.save(update_fields=("title", "updated_at"))

    messages = [
        MessageInput(role=message.role, content=message.content)
        for message in conversation.messages.order_by("created_at", "id")
        if message.generation_metadata.get("status") != "error"
    ]
    attachments = [
        AttachmentInput(
            name=attachment.original_name,
            mime_type=attachment.mime_type,
            data=_read_attachment(attachment),
        )
        for attachment in user_message.attachments.all()
    ]
    request = GenerationRequest(
        messages=messages,
        model=conversation.model,
        thinking_level=conversation.thinking_level,
        attachments=attachments,
    )
    result = (provider or get_generation_provider()).generate(request)
    inputs = ["text"] if clean_prompt else []
    inputs.extend(f"{item.name} · {item.mime_type}" for item in attachments)
    assistant_message = Message.objects.create(
        conversation=conversation,
        role="assistant",
        content=result.content,
        generation_metadata=result.metadata(inputs),
    )
    conversation.save(update_fields=("updated_at",))
    return assistant_message


def local_title(prompt: str, uploaded_files: Iterable[UploadedFile]) -> str:
    """Create a useful title locally without spending a model request."""
    if prompt:
        title = re.sub(r"\s+", " ", prompt).strip()
    else:
        names = [PurePath(file.name).name for file in uploaded_files]
        title = ", ".join(names) or "Attachment conversation"
    if len(title) > 58:
        return f"{title[:55].rstrip()}…"
    return title


def _read_attachment(attachment: MessageAttachment) -> bytes:
    attachment.file.open("rb")
    try:
        return attachment.file.read()
    finally:
        attachment.file.close()
