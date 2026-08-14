"""Conversation generation workflow and conservative attachment validation."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from pathlib import PurePath

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile

from groundedchat.apps.knowledge.models import KnowledgeBase
from groundedchat.apps.knowledge.services.retrieval import RetrievalResult, retrieve
from groundedchat.apps.knowledge.services.scope import explicitly_named_other_base

from ..models import Conversation, Message, MessageAttachment
from ..providers import (
    AttachmentInput,
    GenerationProvider,
    GenerationRequest,
    MessageInput,
    ProviderError,
)
from ..providers.gemini import GeminiGenerationProvider
from .verification import (
    VerificationFormatError,
    get_verification_provider,
    verify_claims,
)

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
    if getattr(settings, "GROUNDEDCHAT_FAKE_PROVIDER", False):
        from ..providers.fake import BrowserFakeGenerationProvider

        return BrowserFakeGenerationProvider()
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
    verifier_provider=None,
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
    ordered_messages = list(conversation.messages.order_by("created_at", "id"))
    try:
        assistant_index = next(
            index
            for index, message in enumerate(ordered_messages)
            if message.pk == assistant_message.pk
        )
    except StopIteration as error:
        raise ValueError(
            "That answer is no longer part of this conversation."
        ) from error

    if assistant_message.role != "assistant":
        raise ValueError("Only an assistant answer can be tried again.")

    history = ordered_messages[:assistant_index]
    user_message = next(
        (message for message in reversed(history) if message.role == "user"),
        None,
    )
    if user_message is None:
        raise ValueError("There is no user message to retry.")

    has_only_attachment_prompt = (
        user_message.content == "Please analyze the attached file."
        and user_message.attachments.exists()
    )
    clean_prompt = (
        "" if has_only_attachment_prompt else " ".join(user_message.content.split())
    )
    return _generate_assistant_message(
        conversation,
        user_message,
        clean_prompt=clean_prompt,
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
    source_messages = history
    if source_messages is None:
        source_messages = conversation.messages.order_by("created_at", "id")
    messages = [
        MessageInput(role=message.role, content=message.content)
        for message in source_messages
        if message.generation_metadata.get("status") != "error"
    ]
    user_content = user_message.content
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
        return _persist_assistant_message(
            conversation,
            existing_assistant,
            social_response,
            result_metadata,
        )

    if conversation.knowledge_base_id:
        referenced_base = explicitly_named_other_base(
            clean_prompt,
            conversation.knowledge_base,
            KnowledgeBase.objects.only("pk", "name", "slug"),
        )
        if referenced_base is not None:
            content = (
                f"This question appears to concern **{referenced_base.name}**, while "
                f"**{conversation.knowledge_base.name}** is currently selected. "
                "Select the intended knowledge base in Run Settings; I did not "
                "search another knowledge base."
            )
            result_metadata = _base_inputs_metadata(inputs, conversation, None)
            result_metadata.update(
                {
                    "status": "abstained",
                    "answer_status": "insufficient",
                    "provider": "local",
                    "model": conversation.model,
                    "thinking_level": conversation.thinking_level,
                    "latency_ms": 0,
                    "turn_type": "scope_boundary",
                    "grounding": {
                        "knowledge_base": conversation.knowledge_base.name,
                        "mode": conversation.rag_strategy,
                        "strategy": conversation.rag_strategy,
                        "answer_status": "insufficient",
                        "scope_mismatch": referenced_base.name,
                        "generation_skipped": True,
                        "retrieval_skipped": "explicit_other_knowledge_base",
                    },
                }
            )
            return _persist_assistant_message(
                conversation,
                existing_assistant,
                content,
                result_metadata,
            )

    retrieval_result: RetrievalResult | None = None
    if conversation.knowledge_base_id:
        if getattr(settings, "GROUNDEDCHAT_FAKE_PROVIDER", False):
            from groundedchat.apps.knowledge.services.fake_runtime import (
                FakeBrowserVectorStore,
                FakeEmbeddingProvider,
            )

            retrieval_provider = retrieval_provider or FakeEmbeddingProvider()
            vector_store = vector_store or FakeBrowserVectorStore()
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
                    "document_type": item.metadata.get("document_type", ""),
                    "version": item.metadata.get("version", ""),
                    "effective_date": item.metadata.get("effective_date", ""),
                    "authority_rank": item.metadata.get("authority_rank", 0),
                    "office_scope": item.metadata.get("office_scope", ""),
                    "department_scope": item.metadata.get("department_scope", ""),
                    "source_kind": item.metadata.get("source_kind", ""),
                    "start_seconds": item.metadata.get("start_seconds"),
                    "end_seconds": item.metadata.get("end_seconds"),
                    "speaker": item.metadata.get("speaker", ""),
                    "source_url": item.metadata.get("source_url", ""),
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
        active_provider = provider or get_generation_provider()
        result = active_provider.generate(request)
        content = result.content
        result_metadata = result.metadata(inputs)
        if retrieval_result:
            result_metadata["grounding"] = retrieval_result.as_metadata(
                conversation.knowledge_base,
            )
            (
                answer_status,
                valid_citations,
                general_context,
                explore_questions,
                invalid,
            ) = _grounded_result_fields(
                result.grounding or {},
                {item.evidence_id for item in retrieval_result.retained},
            )
            result_metadata["grounding"]["citations"] = valid_citations
            result_metadata["grounding"]["answer_status"] = answer_status
            result_metadata["grounding"]["general_context_markdown"] = general_context
            result_metadata["grounding"]["explore_questions"] = explore_questions
            result_metadata["answer_status"] = answer_status
            if invalid or (answer_status != "insufficient" and not valid_citations):
                content = ABSTENTION_TEXT
                answer_status = "insufficient"
                result_metadata["answer_status"] = answer_status
                result_metadata["grounding"]["evidence_sufficient"] = False
                result_metadata["grounding"]["citation_validation_failed"] = True
                if invalid:
                    result_metadata["grounding"]["invalid_citations"] = invalid
            elif answer_status == "insufficient" and not content:
                content = ABSTENTION_TEXT
            elif content and answer_status != "insufficient":
                (
                    content,
                    result_metadata,
                    answer_status,
                ) = _verify_and_repair(
                    content=content,
                    answer_status=answer_status,
                    request=request,
                    result_metadata=result_metadata,
                    retrieval_result=retrieval_result,
                    conversation=conversation,
                    verifier_provider=verifier_provider,
                    generation_provider=active_provider,
                )
    return _persist_assistant_message(
        conversation,
        existing_assistant,
        content,
        result_metadata,
    )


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


def _base_inputs_metadata(inputs, conversation, retrieval_result):
    metadata = {
        "inputs": inputs,
    }
    if retrieval_result:
        metadata["grounding"] = retrieval_result.as_metadata(
            conversation.knowledge_base
        )
    return metadata


def _grounded_result_fields(
    grounding_response: dict[str, object], allowed: set[str]
) -> tuple[str, list[str], str, list[str], list[str]]:
    answer_status = str(grounding_response.get("status", "insufficient"))
    if answer_status not in ANSWER_STATUSES:
        answer_status = "insufficient"
    raw_citations = grounding_response.get("citations", [])
    if not isinstance(raw_citations, list):
        raw_citations = []
    citation_values = [str(item) for item in raw_citations]
    invalid = [item for item in citation_values if item not in allowed]
    valid = _valid_citations(citation_values, allowed)
    general_context = str(
        grounding_response.get("general_context_markdown", "") or ""
    ).strip()
    questions = _clean_questions(grounding_response.get("explore_questions", []))
    return answer_status, valid, general_context, questions, invalid


def _valid_citations(citations, allowed: set[str]) -> list[str]:
    if not isinstance(citations, list):
        return []
    return list(dict.fromkeys(str(item) for item in citations if str(item) in allowed))


def _verify_and_repair(
    *,
    content: str,
    answer_status: str,
    request: GenerationRequest,
    result_metadata: dict[str, object],
    retrieval_result: RetrievalResult,
    conversation: Conversation,
    verifier_provider,
    generation_provider: GenerationProvider,
) -> tuple[str, dict[str, object], str]:
    """Verify once, optionally repair once, and never loop."""
    grounding_metadata = result_metadata["grounding"]
    if not isinstance(grounding_metadata, dict):
        return content, result_metadata, answer_status
    evidence = [
        {
            **item.as_metadata(),
            "text": item.text,
            "authority_rank": item.metadata.get("authority_rank", 0),
            "effective_date": item.metadata.get("effective_date", ""),
        }
        for item in retrieval_result.retained
    ]
    citations = list(grounding_metadata.get("citations", []))
    general_context = str(grounding_metadata.get("general_context_markdown", ""))
    active_verifier = verifier_provider or get_verification_provider()
    try:
        initial = verify_claims(
            question=_question_from_request(request),
            knowledge_base=conversation.knowledge_base.name,
            mode=conversation.rag_strategy,
            answer=content,
            answer_status=answer_status,
            citations=citations,
            evidence=evidence,
            general_context=general_context,
            provider=active_verifier,
        )
    except (ProviderError, VerificationFormatError, AttributeError) as error:
        return _verification_unavailable(
            content,
            answer_status,
            result_metadata,
            conversation.rag_strategy,
            error,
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
    verification_metadata["repair_attempted"] = True
    verification_metadata["repair_count"] = 1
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
        ) = _grounded_result_fields(
            repaired.grounding or {},
            {item.evidence_id for item in retrieval_result.retained},
        )
        if invalid or (repaired_status != "insufficient" and not repaired_citations):
            raise VerificationFormatError("Repair returned invalid citations.")
        final_content = repaired.content or ABSTENTION_TEXT
        final = verify_claims(
            question=_question_from_request(request),
            knowledge_base=conversation.knowledge_base.name,
            mode=conversation.rag_strategy,
            answer=final_content,
            answer_status=repaired_status,
            citations=repaired_citations,
            evidence=evidence,
            general_context=repaired_context,
            provider=active_verifier,
        )
    except (ProviderError, VerificationFormatError, AttributeError) as error:
        verification_metadata.update(
            {
                "state": "failed",
                "final_action": "abstained",
                "failure": _safe_error_label(error),
            }
        )
        return _verification_abstention(result_metadata, conversation.rag_strategy)

    verification_metadata["final"] = final.as_metadata()
    acceptable_partial = (
        final.verdict == "partially_supported" and not final.material_company_issues
    )
    if final.fully_supported or (
        conversation.rag_strategy in {"balanced", "hybrid"} and acceptable_partial
    ):
        verification_metadata.update(
            {"state": "repaired", "final_action": "returned_repaired_answer"}
        )
        grounding_metadata["citations"] = repaired_citations
        grounding_metadata["general_context_markdown"] = repaired_context
        grounding_metadata["explore_questions"] = repaired_questions
        grounding_metadata["answer_status"] = repaired_status
        result_metadata["answer_status"] = repaired_status
        result_metadata["repair_provider"] = getattr(repaired, "provider", "unknown")
        result_metadata["repair_latency_ms"] = getattr(repaired, "latency_ms", 0)
        result_metadata["repair_usage"] = getattr(repaired, "usage", {})
        return final_content, result_metadata, repaired_status

    verification_metadata.update({"state": "failed", "final_action": "abstained"})
    return _verification_abstention(result_metadata, conversation.rag_strategy)


def _verification_unavailable(
    content: str,
    answer_status: str,
    result_metadata: dict[str, object],
    mode: str,
    error: Exception,
) -> tuple[str, dict[str, object], str]:
    grounding = result_metadata.get("grounding")
    if isinstance(grounding, dict):
        grounding["verification"] = {
            "state": "unavailable",
            "repair_attempted": False,
            "repair_count": 0,
            "final_action": "kept_structural_grounding"
            if mode == "balanced"
            else "abstained",
            "failure": _safe_error_label(error),
        }
    if mode == "balanced":
        return content, result_metadata, answer_status
    return _verification_abstention(result_metadata, mode)


def _verification_abstention(
    result_metadata: dict[str, object], mode: str
) -> tuple[str, dict[str, object], str]:
    grounding = result_metadata.get("grounding")
    if isinstance(grounding, dict):
        grounding["answer_status"] = "insufficient"
        grounding["evidence_sufficient"] = False
    result_metadata["answer_status"] = "insufficient"
    result_metadata["status"] = "abstained"
    return ABSTENTION_TEXT, result_metadata, "insufficient"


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
