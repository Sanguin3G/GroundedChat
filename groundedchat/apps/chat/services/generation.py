"""Conversation generation workflow and conservative attachment validation.

The grounded flow stays visible as small steps:
retrieve -> ground -> generate -> check citations -> verify/repair -> persist.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import PurePath

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile

from groundedchat.apps.knowledge.models import KnowledgeBase
from groundedchat.apps.knowledge.services.embeddings import EmbeddingError
from groundedchat.apps.knowledge.services.retrieval import RetrievalResult, retrieve
from groundedchat.apps.knowledge.services.scope import explicitly_named_other_base
from groundedchat.apps.knowledge.services.vector_store import VectorIndexContractError

from ..models import Conversation, Message, MessageAttachment
from ..providers import (
    AttachmentInput,
    GenerationProvider,
    GenerationRequest,
    MessageInput,
    ProviderError,
    get_generation_provider,
    get_verification_provider,
)
from .verification import VerificationFormatError, verify_claims

SUPPORTED_ATTACHMENTS = {
    "image/png": {".png"},
    "image/jpeg": {".jpg", ".jpeg"},
    "image/webp": {".webp"},
    "application/pdf": {".pdf"},
}
MAX_ATTACHMENT_BYTES = settings.CHAT_MAX_ATTACHMENT_BYTES
ATTACHMENT_ONLY_PROMPT = "Please analyze the attached file."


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
    verifier_provider=None,
) -> Message:
    """Persist a user turn, generate, and persist the assistant turn.

    Provider failures are persisted as an assistant error turn so the user turn
    is never left unanswered and "Try again" can regenerate it in place.
    """
    clean_prompt = " ".join(prompt.split())
    if not clean_prompt and not uploaded_files:
        raise EmptyPromptError("Write a message or attach a file before sending.")

    for uploaded_file in uploaded_files:
        validate_attachment(uploaded_file)

    is_first_message = not conversation.messages.filter(role="user").exists()
    user_message = Message.objects.create(
        conversation=conversation,
        role="user",
        content=clean_prompt or ATTACHMENT_ONLY_PROMPT,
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

    return _generate_assistant_message(
        conversation,
        user_message,
        clean_prompt=clean_prompt,
        provider=provider,
        retrieval_provider=retrieval_provider,
        vector_store=vector_store,
        verifier_provider=verifier_provider,
    )


def retry_message(
    conversation: Conversation,
    assistant_message: Message,
    provider: GenerationProvider | None = None,
    retrieval_provider=None,
    vector_store=None,
    verifier_provider=None,
) -> Message:
    """Regenerate one answer in place, preserving the existing user turn."""
    if assistant_message.role != "assistant":
        raise ValueError("Only an assistant answer can be tried again.")
    ordered_messages = list(conversation.messages.order_by("created_at", "id"))
    assistant_index = next(
        (
            index
            for index, message in enumerate(ordered_messages)
            if message.pk == assistant_message.pk
        ),
        None,
    )
    if assistant_index is None:
        raise ValueError("That answer is no longer part of this conversation.")

    history = ordered_messages[:assistant_index]
    user_message = next(
        (message for message in reversed(history) if message.role == "user"),
        None,
    )
    if user_message is None:
        raise ValueError("There is no user message to retry.")

    attachment_only = (
        user_message.content == ATTACHMENT_ONLY_PROMPT
        and user_message.attachments.exists()
    )
    return _generate_assistant_message(
        conversation,
        user_message,
        clean_prompt="" if attachment_only else " ".join(user_message.content.split()),
        history=history,
        existing_assistant=assistant_message,
        provider=provider,
        retrieval_provider=retrieval_provider,
        vector_store=vector_store,
        verifier_provider=verifier_provider,
    )


def _generate_assistant_message(
    conversation: Conversation,
    user_message: Message,
    *,
    clean_prompt: str,
    history: Sequence[Message] | None = None,
    existing_assistant: Message | None = None,
    provider: GenerationProvider | None = None,
    retrieval_provider=None,
    vector_store=None,
    verifier_provider=None,
) -> Message:
    """Generate from a persisted user turn, optionally replacing an answer."""
    if history is None:
        history = list(conversation.messages.order_by("created_at", "id"))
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

    def persist(content: str, metadata: dict[str, object]) -> Message:
        return _persist_assistant_message(
            conversation, existing_assistant, content, metadata
        )

    local_reply = _local_reply(conversation, clean_prompt, inputs)
    if local_reply is not None:
        return persist(*local_reply)

    try:
        retrieval_result = None
        if conversation.knowledge_base_id:
            retrieval_result = retrieve(
                conversation.knowledge_base,
                clean_prompt or user_message.content,
                conversation.rag_strategy,
                embedding_provider=retrieval_provider,
                vector_store=vector_store,
            )
        request = GenerationRequest(
            messages=_history_inputs(history),
            model=conversation.model,
            thinking_level=conversation.thinking_level,
            attachments=attachments,
            grounding=(
                grounding_payload(
                    conversation.knowledge_base,
                    conversation.rag_strategy,
                    retrieval_result,
                    exploration_enabled=conversation.exploration_enabled,
                )
                if retrieval_result
                else None
            ),
        )
        content, metadata = answer_request(
            request,
            inputs=inputs,
            knowledge_base=conversation.knowledge_base,
            mode=conversation.rag_strategy,
            retrieval_result=retrieval_result,
            generation_provider=provider or get_generation_provider(),
            verifier_provider=verifier_provider,
        )
    except ProviderError as error:
        return persist(error.user_message, _error_metadata(conversation, inputs, error))
    except (EmbeddingError, VectorIndexContractError) as error:
        return persist(str(error), _error_metadata(conversation, inputs, error))
    return persist(content, metadata)


def grounding_payload(
    knowledge_base,
    mode: str,
    retrieval_result: RetrievalResult,
    *,
    exploration_enabled: bool = False,
) -> dict[str, object]:
    """The evidence and instructions handed to the generation prompt."""
    return {
        "knowledge_base": knowledge_base.name,
        "mode": mode,
        "allow_general_context": mode == "hybrid",
        "exploration_enabled": exploration_enabled,
        "evidence": [item.as_prompt_evidence() for item in retrieval_result.retained],
    }


def answer_request(
    request: GenerationRequest,
    *,
    inputs: list[str],
    knowledge_base,
    mode: str,
    retrieval_result: RetrievalResult | None,
    generation_provider: GenerationProvider,
    verifier_provider=None,
    verify: bool = True,
) -> tuple[str, dict[str, object]]:
    """Run generate -> cite -> verify for one request; shared with evaluation."""
    if retrieval_result is None:
        result = generation_provider.generate(request)
        return result.content, result.metadata(inputs)

    if not retrieval_result.retained and mode != "hybrid":
        metadata = _local_metadata(request, inputs, status="abstained", provider="none")
        metadata["grounding"] = retrieval_result.as_metadata(knowledge_base)
        return _abstain(metadata)

    result = generation_provider.generate(request)
    metadata = result.metadata(inputs)
    grounding = retrieval_result.as_metadata(knowledge_base)
    metadata["grounding"] = grounding
    fields = _grounded_result_fields(
        result.grounding or {}, {item.evidence_id for item in retrieval_result.retained}
    )
    answer_status, citations, general_context, questions, invalid = fields
    grounding.update(
        citations=citations,
        answer_status=answer_status,
        general_context_markdown=general_context,
        explore_questions=questions,
    )
    metadata["answer_status"] = answer_status

    if invalid or (answer_status != "insufficient" and not citations):
        grounding["citation_validation_failed"] = True
        if invalid:
            grounding["invalid_citations"] = invalid
        return _abstain(metadata)
    if answer_status == "insufficient" or not result.content:
        return result.content or ABSTENTION_TEXT, metadata
    if not verify:
        return result.content, metadata

    content, metadata, _status = _verify_and_repair(
        content=result.content,
        answer_status=answer_status,
        request=request,
        result_metadata=metadata,
        retrieval_result=retrieval_result,
        conversation=_ModeContext(knowledge_base, mode),
        verifier_provider=verifier_provider,
        generation_provider=generation_provider,
    )
    return content, metadata


class _ModeContext:
    """The two conversation attributes the verifier step needs."""

    def __init__(self, knowledge_base, rag_strategy: str) -> None:
        self.knowledge_base = knowledge_base
        self.rag_strategy = rag_strategy


def _local_reply(
    conversation: Conversation, clean_prompt: str, inputs: list[str]
) -> tuple[str, dict[str, object]] | None:
    """Answer greetings and wrong-knowledge-base questions without a model call."""
    knowledge_base = conversation.knowledge_base
    grounding_base = {
        "knowledge_base": knowledge_base.name if knowledge_base else None,
        "mode": conversation.rag_strategy,
    }

    social_response = _social_response(clean_prompt)
    if social_response:
        metadata = _conversation_metadata(conversation, inputs, status="success")
        metadata.update(
            turn_type="conversational", retrieval_skipped="conversational_turn"
        )
        if knowledge_base:
            metadata["grounding"] = {
                **grounding_base,
                "retrieval_skipped": "conversational_turn",
                "generation_skipped": False,
            }
        return social_response, metadata

    if not knowledge_base:
        return None
    referenced_base = explicitly_named_other_base(
        clean_prompt,
        knowledge_base,
        KnowledgeBase.objects.only("pk", "name", "slug"),
    )
    if referenced_base is None:
        return None
    content = (
        f"This question appears to concern **{referenced_base.name}**, while "
        f"**{knowledge_base.name}** is currently selected. Select the intended "
        "knowledge base in Run Settings; I did not search another knowledge base."
    )
    metadata = _conversation_metadata(conversation, inputs, status="abstained")
    metadata.update(
        answer_status="insufficient",
        turn_type="scope_boundary",
        grounding={
            **grounding_base,
            "answer_status": "insufficient",
            "scope_mismatch": referenced_base.name,
            "generation_skipped": True,
            "retrieval_skipped": "explicit_other_knowledge_base",
        },
    )
    return content, metadata


def _history_inputs(history: Sequence[Message]) -> list[MessageInput]:
    """Model-visible history: failed turns and the prompts they answered drop out.

    The final user turn is always kept, because it is the one being answered.
    """
    messages = list(history)
    skipped: set[int] = set()
    for index, message in enumerate(messages):
        if message.generation_metadata.get("status") == "error":
            skipped.add(index)
            if index > 0 and messages[index - 1].role == "user":
                skipped.add(index - 1)
    last_user = max(
        (index for index, message in enumerate(messages) if message.role == "user"),
        default=None,
    )
    skipped.discard(last_user)
    return [
        MessageInput(role=message.role, content=message.content)
        for index, message in enumerate(messages)
        if index not in skipped
    ]


def _conversation_metadata(
    conversation: Conversation, inputs: list[str], *, status: str
) -> dict[str, object]:
    return {
        "inputs": inputs,
        "status": status,
        "provider": "local",
        "model": conversation.model,
        "thinking_level": conversation.thinking_level,
        "latency_ms": 0,
    }


def _local_metadata(
    request: GenerationRequest, inputs: list[str], *, status: str, provider: str
) -> dict[str, object]:
    return {
        "inputs": inputs,
        "status": status,
        "provider": provider,
        "model": request.model,
        "thinking_level": request.thinking_level,
        "latency_ms": 0,
    }


def _error_metadata(
    conversation: Conversation, inputs: list[str], error: Exception
) -> dict[str, object]:
    metadata = _conversation_metadata(conversation, inputs, status="error")
    metadata["provider"] = "gemini"
    metadata["error"] = (
        _safe_error_label(error)
        if isinstance(error, ProviderError)
        else "knowledge_index_unavailable"
    )
    return metadata


def _abstain(metadata: dict[str, object]) -> tuple[str, dict[str, object]]:
    grounding = metadata.get("grounding")
    if isinstance(grounding, dict):
        grounding["answer_status"] = "insufficient"
        grounding["evidence_sufficient"] = False
    metadata["answer_status"] = "insufficient"
    metadata["status"] = "abstained"
    return ABSTENTION_TEXT, metadata


def _persist_assistant_message(
    conversation: Conversation,
    existing_assistant: Message | None,
    content: str,
    generation_metadata: dict[str, object],
) -> Message:
    if existing_assistant is None:
        assistant_message = Message.objects.create(
            conversation=conversation,
            role="assistant",
            content=content,
            generation_metadata=generation_metadata,
        )
    else:
        existing_assistant.content = content
        existing_assistant.generation_metadata = generation_metadata
        existing_assistant.save(update_fields=("content", "generation_metadata"))
        assistant_message = existing_assistant
    conversation.save(update_fields=("updated_at",))
    return assistant_message


def _grounded_result_fields(
    grounding_response: dict[str, object], allowed: set[str]
) -> tuple[str, list[str], str, list[str], list[str]]:
    answer_status = str(grounding_response.get("status", "insufficient"))
    if answer_status not in ANSWER_STATUSES:
        answer_status = "insufficient"
    raw_citations = grounding_response.get("citations", [])
    citations = (
        [str(item) for item in raw_citations] if isinstance(raw_citations, list) else []
    )
    invalid = [item for item in citations if item not in allowed]
    valid = list(dict.fromkeys(item for item in citations if item in allowed))
    general_context = str(
        grounding_response.get("general_context_markdown", "") or ""
    ).strip()
    questions = _clean_questions(grounding_response.get("explore_questions", []))
    return answer_status, valid, general_context, questions, invalid


def _verify_and_repair(
    *,
    content: str,
    answer_status: str,
    request: GenerationRequest,
    result_metadata: dict[str, object],
    retrieval_result: RetrievalResult,
    conversation,
    verifier_provider,
    generation_provider: GenerationProvider,
) -> tuple[str, dict[str, object], str]:
    """Verify once, optionally repair once, and never loop."""
    grounding_metadata = result_metadata["grounding"]
    if not isinstance(grounding_metadata, dict):
        return content, result_metadata, answer_status
    mode = conversation.rag_strategy
    evidence = [item.as_prompt_evidence() for item in retrieval_result.retained]
    allowed = {item.evidence_id for item in retrieval_result.retained}
    active_verifier = verifier_provider or get_verification_provider()

    def verify(answer: str, status: str, citations: list[str], context: str):
        return verify_claims(
            question=_question_from_request(request),
            knowledge_base=conversation.knowledge_base.name,
            mode=mode,
            answer=answer,
            answer_status=status,
            citations=citations,
            evidence=evidence,
            general_context=context,
            provider=active_verifier,
        )

    try:
        initial = verify(
            content,
            answer_status,
            list(grounding_metadata.get("citations", [])),
            str(grounding_metadata.get("general_context_markdown", "")),
        )
    except (ProviderError, VerificationFormatError) as error:
        return _verification_unavailable(
            content, answer_status, result_metadata, mode, error
        )

    verification_metadata: dict[str, object] = {
        "state": "passed" if initial.fully_supported else "repair_required",
        "repair_attempted": False,
        "repair_count": 0,
        "initial": initial.as_metadata(),
        "final": initial.as_metadata(),
    }
    grounding_metadata["verification"] = verification_metadata
    if initial.fully_supported:
        return content, result_metadata, answer_status

    repair_grounding = dict(request.grounding or {})
    repair_grounding["repair"] = {
        "original_answer": content,
        "issues": initial.as_metadata(),
        "instruction": (
            "Remove or correct every unsupported company-specific claim, preserve "
            "supported claims, and state when requested information is missing."
        ),
    }
    verification_metadata.update(repair_attempted=True, repair_count=1)
    try:
        repaired = generation_provider.generate(
            GenerationRequest(
                messages=request.messages,
                model=request.model,
                thinking_level=request.thinking_level,
                attachments=request.attachments,
                grounding=repair_grounding,
            )
        )
        (
            repaired_status,
            repaired_citations,
            repaired_context,
            repaired_questions,
            invalid,
        ) = _grounded_result_fields(repaired.grounding or {}, allowed)
        if invalid or (repaired_status != "insufficient" and not repaired_citations):
            raise VerificationFormatError("Repair returned invalid citations.")
        final_content = repaired.content or ABSTENTION_TEXT
        final = verify(
            final_content, repaired_status, repaired_citations, repaired_context
        )
    except (ProviderError, VerificationFormatError) as error:
        verification_metadata.update(
            state="failed", final_action="abstained", failure=_safe_error_label(error)
        )
        return (*_abstain(result_metadata), "insufficient")

    verification_metadata["final"] = final.as_metadata()
    acceptable_partial = (
        final.verdict == "partially_supported" and not final.material_company_issues
    )
    if final.fully_supported or (mode in {"balanced", "hybrid"} and acceptable_partial):
        verification_metadata.update(
            state="repaired", final_action="returned_repaired_answer"
        )
        grounding_metadata.update(
            citations=repaired_citations,
            general_context_markdown=repaired_context,
            explore_questions=repaired_questions,
            answer_status=repaired_status,
        )
        result_metadata.update(
            answer_status=repaired_status,
            repair_provider=repaired.provider,
            repair_latency_ms=repaired.latency_ms,
            repair_usage=repaired.usage,
        )
        return final_content, result_metadata, repaired_status

    verification_metadata.update(state="failed", final_action="abstained")
    return (*_abstain(result_metadata), "insufficient")


def _verification_unavailable(
    content: str,
    answer_status: str,
    result_metadata: dict[str, object],
    mode: str,
    error: Exception,
) -> tuple[str, dict[str, object], str]:
    keep_answer = mode == "balanced"
    grounding = result_metadata.get("grounding")
    if isinstance(grounding, dict):
        grounding["verification"] = {
            "state": "unavailable",
            "repair_attempted": False,
            "repair_count": 0,
            "final_action": "kept_structural_grounding" if keep_answer else "abstained",
            "failure": _safe_error_label(error),
        }
    if keep_answer:
        return content, result_metadata, answer_status
    return (*_abstain(result_metadata), "insufficient")


def _question_from_request(request: GenerationRequest) -> str:
    for message in reversed(request.messages):
        if message.role == "user":
            return message.content
    return ""


def _safe_error_label(error: Exception) -> str:
    """Persist a category, never provider internals, prompt text, or credentials."""
    if isinstance(error, VerificationFormatError):
        return "malformed_verifier_response"
    if isinstance(error, ProviderError):
        return "provider_unavailable"
    return "verification_failed"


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
