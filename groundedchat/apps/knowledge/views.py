"""Synchronous local knowledge-base management views."""

from __future__ import annotations

from pathlib import PurePath

from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from groundedchat.apps.chat.providers import ProviderError

from .models import KnowledgeBase, KnowledgeDocument
from .services.exploration import generate_starter_questions
from .services.indexing import (
    IndexingError,
    checksum_bytes,
    document_type_for_name,
    index_document,
)
from .services.vector_store import ChromaKnowledgeStore

MAX_DOCUMENT_BYTES = 15 * 1024 * 1024
SUPPORTED_MIME_TYPES = {
    "application/pdf": "pdf",
    "text/plain": "txt",
    "text/markdown": "md",
    "text/x-markdown": "md",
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
            request, error_message="Choose a PDF, TXT, or Markdown file."
        )
    try:
        document = _create_document(
            knowledge_base, uploaded, request.POST.get("title", "")
        )
        index_document(document)
    except (ValueError, IndexingError) as error:
        return _panel_response(request, error_message=str(error))
    return _panel_response(request, notice=f"Indexed {document.title}.")


@require_POST
def reindex_document(request: HttpRequest, document_id: int) -> HttpResponse:
    document = get_object_or_404(KnowledgeDocument, pk=document_id)
    try:
        index_document(document)
    except IndexingError as error:
        return _panel_response(request, error_message=str(error))
    return _panel_response(request, notice=f"Reindexed {document.title}.")


@require_POST
def delete_document(request: HttpRequest, document_id: int) -> HttpResponse:
    document = get_object_or_404(KnowledgeDocument, pk=document_id)
    try:
        ChromaKnowledgeStore().delete_document(document.knowledge_base, document.pk)
        document.file.delete(save=False)
        title = document.title
        document.delete()
    except Exception:
        return _panel_response(
            request,
            error_message="Document cleanup failed; no silent deletion was performed.",
        )
    return _panel_response(request, notice=f"Removed {title}.")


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
) -> HttpResponse:
    context = {
        "knowledge_bases": KnowledgeBase.objects.prefetch_related("documents"),
        "knowledge_notice": notice,
        "knowledge_error": error_message,
        "added_knowledge_base": added_knowledge_base,
    }
    if request.headers.get("HX-Request") == "true":
        return render(request, "knowledge/partials/knowledge_panel.html", context)
    return redirect(reverse("chat:home"))


def _unique_slug(name: str) -> str:
    from django.utils.text import slugify

    base = slugify(name) or "knowledge-base"
    slug = base
    index = 2
    while KnowledgeBase.objects.filter(slug=slug).exists():
        slug = f"{base}-{index}"
        index += 1
    return slug
