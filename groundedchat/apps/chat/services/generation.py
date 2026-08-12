"""Conversation generation workflow and conservative attachment validation."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import PurePath

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile

from groundedchat.apps.knowledge.services.retrieval import RetrievalResult, retrieve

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


ABSTENTION_TEXT = (
    "I don't have enough information in the selected knowledge base to answer that."
)
ANSWER_STATUSES = {"supported", "partial", "contradicted", "insufficient"}
SOCIAL_RESPONSES = {
    "hello": "Hello. What would you like to explore?",
    "hi": "Hello. What would you like to explore?",
    "thanks": "You're welcome.",
    "thank you": "You're welcome.",
    "ok": "Got it.",
    "okay": "Got it.",
    "got it": "Got it.",
    "bye": "Goodbye.",
    "goodbye": "Goodbye.",
}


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
    retrieval_provider=None,
    vector_store=None,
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

    if is_first_message and not conversation.title_is_custom:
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
    inputs = ["text"] if clean_prompt else []
    inputs.extend(f"{item.name} · {item.mime_type}" for item in attachments)

    social_response = _social_response(clean_prompt)
    if social_response:
        result_metadata = _base_inputs_metadata(inputs, conversation, None)
        result_metadata.update(
            {
                "status": "success",
                "provider": "local",
                "model": conversation.model,
                "thinking_level": conversation.thinking_level,
                "latency_ms": 0,
                "turn_type": "conversational",
                "retrieval_skipped": "conversational_turn",
            }
        )
        if conversation.knowledge_base_id:
            result_metadata["grounding"] = {
                "knowledge_base": conversation.knowledge_base.name,
                "mode": conversation.rag_strategy,
                "strategy": conversation.rag_strategy,
                "retrieval_skipped": "conversational_turn",
                "generation_skipped": False,
            }
        assistant_message = Message.objects.create(
            conversation=conversation,
            role="assistant",
            content=social_response,
            generation_metadata=result_metadata,
        )
        conversation.save(update_fields=("updated_at",))
        return assistant_message

    retrieval_result: RetrievalResult | None = None
    if conversation.knowledge_base_id:
        retrieval_result = retrieve(
            conversation.knowledge_base,
            clean_prompt or user_content,
            conversation.rag_strategy,
            embedding_provider=retrieval_provider,
            vector_store=vector_store,
        )

    grounding = None
    if retrieval_result:
        grounding = {
            "knowledge_base": conversation.knowledge_base.name,
            "mode": conversation.rag_strategy,
            "strategy": conversation.rag_strategy,
            "allow_general_context": conversation.rag_strategy == "hybrid",
            "exploration_enabled": conversation.exploration_enabled,
            "evidence": [
                {
                    "evidence_id": item.evidence_id,
                    "title": item.title,
                    "original_filename": item.original_filename,
                    "page_number": item.page_number,
                    "section_title": item.section_title,
                    "text": item.text,
                }
                for item in retrieval_result.retained
            ],
        }
    request = GenerationRequest(
        messages=messages,
        model=conversation.model,
        thinking_level=conversation.thinking_level,
        attachments=attachments,
        grounding=grounding,
    )
    should_abstain_before_generation = (
        retrieval_result and not retrieval_result.retained
    )
    if should_abstain_before_generation and conversation.rag_strategy != "hybrid":
        content = ABSTENTION_TEXT
        result_metadata = _base_inputs_metadata(inputs, conversation, retrieval_result)
        result_metadata["status"] = "abstained"
        result_metadata["answer_status"] = "insufficient"
        result_metadata["grounding"]["answer_status"] = "insufficient"
        result_metadata["provider"] = "none"
        result_metadata["model"] = conversation.model
        result_metadata["thinking_level"] = conversation.thinking_level
        result_metadata["latency_ms"] = 0
    else:
        result = (provider or get_generation_provider()).generate(request)
        content = result.content
        result_metadata = result.metadata(inputs)
        if retrieval_result:
            result_metadata["grounding"] = retrieval_result.as_metadata(
                conversation.knowledge_base,
            )
            grounding_response = result.grounding or {}
            answer_status = str(grounding_response.get("status", "insufficient"))
            if answer_status not in ANSWER_STATUSES:
                answer_status = "insufficient"
            valid_citations = _valid_citations(
                grounding_response.get("citations", []),
                {item.evidence_id for item in retrieval_result.retained},
            )
            result_metadata["grounding"]["citations"] = valid_citations
            result_metadata["grounding"]["answer_status"] = answer_status
            result_metadata["grounding"]["general_context_markdown"] = str(
                grounding_response.get("general_context_markdown", "") or ""
            ).strip()
            result_metadata["grounding"]["explore_questions"] = _clean_questions(
                grounding_response.get("explore_questions", [])
            )
            result_metadata["answer_status"] = answer_status
            if answer_status != "insufficient" and not valid_citations:
                content = ABSTENTION_TEXT
                answer_status = "insufficient"
                result_metadata["answer_status"] = answer_status
                result_metadata["grounding"]["evidence_sufficient"] = False
                result_metadata["grounding"]["citation_validation_failed"] = True
            elif answer_status == "insufficient" and not content:
                content = ABSTENTION_TEXT
    assistant_message = Message.objects.create(
        conversation=conversation,
        role="assistant",
        content=content,
        generation_metadata=result_metadata,
    )
    conversation.save(update_fields=("updated_at",))
    return assistant_message


def _base_inputs_metadata(inputs, conversation, retrieval_result):
    metadata = {
        "inputs": inputs,
    }
    if retrieval_result:
        metadata["grounding"] = retrieval_result.as_metadata(
            conversation.knowledge_base
        )
    return metadata


def _valid_citations(citations, allowed: set[str]) -> list[str]:
    if not isinstance(citations, list):
        return []
    return [str(item) for item in citations if str(item) in allowed]


def _clean_questions(value) -> list[str]:
    if not isinstance(value, list):
        return []
    questions: list[str] = []
    for item in value:
        question = " ".join(str(item).split()).strip()
        if question and len(question) <= 180 and question not in questions:
            questions.append(question)
    return questions[:3]


def _social_response(prompt: str) -> str | None:
    normalized = re.sub(r"[^a-z0-9\s]", "", prompt.lower())
    return SOCIAL_RESPONSES.get(" ".join(normalized.split()))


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
