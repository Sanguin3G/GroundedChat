"""Synchronous local knowledge-base management views."""

from __future__ import annotations

from pathlib import PurePath

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from groundedchat.apps.chat.providers import ProviderError

from .models import KnowledgeBase, KnowledgeDocument
from .services.exploration import generate_starter_questions
from .services.graph import compare_retrieval
from .services.indexing import (
    IndexingError,
    checksum_bytes,
    document_type_for_name,
    index_document,
)
from .services.transcription import read_transcript
from .services.vector_store import ChromaKnowledgeStore

MAX_DOCUMENT_BYTES = 15 * 1024 * 1024
SUPPORTED_MIME_TYPES = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "text/markdown": "md",
    "text/x-markdown": "md",
    "audio/mpeg": "audio",
    "audio/wav": "audio",
    "audio/x-wav": "audio",
    "audio/mp4": "audio",
    "audio/x-m4a": "audio",
    "audio/m4a": "audio",
}


@require_POST
def create_knowledge_base(request: HttpRequest) -> HttpResponse:
    name = " ".join(request.POST.get("name", "").split())
    if not name:
        return _panel_response(request, error_message="Enter a knowledge-base name.")
    slug = _unique_slug(name)
    knowledge_base = KnowledgeBase.objects.create(
        name=name,
        slug=slug,
        description=request.POST.get("description", "").strip(),
    )
    return _panel_response(
        request,
        notice="Knowledge base created.",
        added_knowledge_base=knowledge_base,
    )


def lab(request: HttpRequest) -> HttpResponse:
    knowledge_bases = KnowledgeBase.objects.all()
    selected_id = request.POST.get("knowledge_base") or request.GET.get(
        "knowledge_base"
    )
    selected = (
        knowledge_bases.filter(pk=selected_id).first()
        if selected_id
        else knowledge_bases.first()
    )
    comparison = None
    query = ""
    if request.method == "POST" and selected is not None:
        query = " ".join(request.POST.get("query", "").split())
        if query:
            embedding_provider = vector_store = None
            if getattr(settings, "GROUNDEDCHAT_FAKE_PROVIDER", False):
                from .services.fake_runtime import (
                    FakeBrowserVectorStore,
                    FakeEmbeddingProvider,
                )

                embedding_provider = FakeEmbeddingProvider()
                vector_store = FakeBrowserVectorStore()
            comparison = compare_retrieval(
                selected,
                query,
                embedding_provider=embedding_provider,
                vector_store=vector_store,
            )
    return render(
        request,
        "knowledge/lab.html",
        {
            "knowledge_bases": knowledge_bases,
            "selected_knowledge_base": selected,
            "comparison": comparison,
            "lab_query": query,
        },
    )


@require_POST
def generate_starter_questions_view(
    request: HttpRequest, knowledge_base_id: int
) -> HttpResponse:
    """Refresh the cached exploration questions for one knowledge base."""
    knowledge_base = get_object_or_404(KnowledgeBase, pk=knowledge_base_id)
    error_message = ""
    try:
        questions = generate_starter_questions(knowledge_base)
    except ProviderError as error:
        questions = list(knowledge_base.generated_starter_questions or [])
        error_message = error.user_message
    context = {
        "selected_knowledge_base": knowledge_base,
        "exploration_effective": True,
        "starter_questions": questions,
        "exploration_error": error_message,
    }
    return render(
        request,
        "knowledge/partials/exploration_questions.html",
        context,
    )


@require_POST
def upload_document(request: HttpRequest, knowledge_base_id: int) -> HttpResponse:
    knowledge_base = get_object_or_404(KnowledgeBase, pk=knowledge_base_id)
    uploaded = request.FILES.get("document")
    if uploaded is None:
        return _panel_response(
            request, error_message="Choose a PDF, TXT, Markdown, MP3, WAV, or M4A file."
        )
    try:
        document = _create_document(
            knowledge_base, uploaded, request.POST.get("title", "")
        )
        index_document(document)
    except (ValueError, IndexingError) as error:
        return _panel_response(
            request,
            error_message=str(error),
            open_knowledge_base_id=knowledge_base.pk,
        )
    _mark_starter_questions_stale(knowledge_base)
    return _panel_response(
        request,
        notice=f"Indexed {document.title}.",
        open_knowledge_base_id=knowledge_base.pk,
    )


@require_POST
def reindex_document(request: HttpRequest, document_id: int) -> HttpResponse:
    document = get_object_or_404(KnowledgeDocument, pk=document_id)
    try:
        index_document(document)
    except IndexingError as error:
        return _panel_response(
            request,
            error_message=str(error),
            open_knowledge_base_id=document.knowledge_base_id,
        )
    _mark_starter_questions_stale(document.knowledge_base)
    return _panel_response(
        request,
        notice=f"Reindexed {document.title}.",
        open_knowledge_base_id=document.knowledge_base_id,
    )


def inspect_document(request: HttpRequest, document_id: int) -> HttpResponse:
    document = get_object_or_404(
        KnowledgeDocument.objects.select_related("knowledge_base"), pk=document_id
    )
    transcript = (
        read_transcript(document) if document.document_type == "audio" else None
    )
    if request.headers.get("HX-Request") == "true":
        return render(
            request,
            "knowledge/partials/document_inspector.html",
            {
                "document": document,
                "transcript": transcript,
                "transcript_segments": transcript.segments if transcript else [],
            },
        )
    return redirect(reverse("chat:home"))


@require_POST
def delete_document(request: HttpRequest, document_id: int) -> HttpResponse:
    document = get_object_or_404(KnowledgeDocument, pk=document_id)
    try:
        ChromaKnowledgeStore().delete_document(document.knowledge_base, document.pk)
        document.file.delete(save=False)
        if document.transcript_path:
            from django.conf import settings

            transcript = settings.MEDIA_ROOT / document.transcript_path
            if transcript.is_file():
                transcript.unlink()
        title = document.title
        knowledge_base = document.knowledge_base
        document.delete()
    except Exception:
        return _panel_response(
            request,
            error_message="Document cleanup failed; no silent deletion was performed.",
        )
    _mark_starter_questions_stale(knowledge_base)
    return _panel_response(
        request,
        notice=f"Removed {title}.",
        open_knowledge_base_id=knowledge_base.pk,
    )


def _create_document(
    knowledge_base: KnowledgeBase,
    uploaded: UploadedFile,
    requested_title: str,
) -> KnowledgeDocument:
    if uploaded.size == 0:
        raise ValueError("The document is empty.")
    if uploaded.size > MAX_DOCUMENT_BYTES:
        raise ValueError("Knowledge documents must be 15 MB or smaller.")
    document_type = document_type_for_name(uploaded.name)
    mime_type = (uploaded.content_type or "").lower()
    expected_type = SUPPORTED_MIME_TYPES.get(mime_type)
    if expected_type and expected_type != document_type:
        raise ValueError("The file extension and MIME type do not agree.")
    data = uploaded.read()
    uploaded.seek(0)
    if document_type == "pdf" and not data.startswith(b"%PDF-"):
        raise ValueError("The PDF signature is invalid.")
    if document_type == "audio" and not _looks_like_audio(
        uploaded.name, data, mime_type
    ):
        raise ValueError("The audio file signature is invalid.")
    checksum = checksum_bytes(data)
    if KnowledgeDocument.objects.filter(
        knowledge_base=knowledge_base,
        sha256=checksum,
        status=KnowledgeDocument.STATUS_READY,
    ).exists():
        raise ValueError("This document is already indexed in this knowledge base.")
    title = " ".join(requested_title.split()) or PurePath(uploaded.name).stem
    document = KnowledgeDocument(
        knowledge_base=knowledge_base,
        title=title[:180],
        original_name=uploaded.name,
        mime_type=mime_type or "application/octet-stream",
        size_bytes=uploaded.size,
        sha256=checksum,
        document_type=document_type,
    )
    document.file.save(uploaded.name, ContentFile(data), save=False)
    document.save()
    return document


def _panel_response(
    request: HttpRequest,
    *,
    notice: str = "",
    error_message: str = "",
    added_knowledge_base: KnowledgeBase | None = None,
    open_knowledge_base_id: int | None = None,
) -> HttpResponse:
    context = {
        "knowledge_bases": KnowledgeBase.objects.prefetch_related("documents"),
        "knowledge_notice": notice,
        "knowledge_error": error_message,
        "added_knowledge_base": added_knowledge_base,
        "open_knowledge_base_id": open_knowledge_base_id,
    }
    if request.headers.get("HX-Request") == "true":
        return render(
            request, "knowledge/partials/knowledge_panel_region.html", context
        )
    return redirect(reverse("chat:home"))


def _mark_starter_questions_stale(knowledge_base: KnowledgeBase) -> None:
    knowledge_base.generated_starter_questions = []
    knowledge_base.starter_questions_generated_at = None
    knowledge_base.save(
        update_fields=(
            "generated_starter_questions",
            "starter_questions_generated_at",
            "updated_at",
        ),
    )


def _unique_slug(name: str) -> str:
    from django.utils.text import slugify

    base = slugify(name) or "knowledge-base"
    slug = base
    index = 2
    while KnowledgeBase.objects.filter(slug=slug).exists():
        slug = f"{base}-{index}"
        index += 1
    return slug


def _looks_like_audio(name: str, data: bytes, mime_type: str) -> bool:
    suffix = PurePath(name).suffix.lower()
    if suffix == ".wav" or mime_type in {"audio/wav", "audio/x-wav"}:
        return data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    if suffix == ".mp3" or mime_type == "audio/mpeg":
        return data.startswith(b"ID3") or data[:2] in {
            b"\xff\xfb",
            b"\xff\xf3",
            b"\xff\xf2",
        }
    if suffix in {".m4a", ".mp4"} or mime_type in {
        "audio/mp4",
        "audio/x-m4a",
        "audio/m4a",
    }:
        return len(data) >= 12 and data[4:8] == b"ftyp"
    return False
