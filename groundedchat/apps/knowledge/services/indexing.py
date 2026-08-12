"""Synchronous document extraction, embedding, and Chroma indexing."""

from __future__ import annotations

import hashlib
from pathlib import PurePath

from django.utils import timezone

from ..models import KnowledgeDocument
from .chunking import chunk_pages
from .embeddings import EmbeddingProvider, GeminiEmbeddingProvider
from .extraction import ExtractionError, extract_document
from .vector_store import ChromaKnowledgeStore


class IndexingError(ValueError):
    """A document could not be safely indexed."""


EMBEDDING_BATCH_SIZE = 16


def document_type_for_name(name: str) -> str:
    suffix = PurePath(name).suffix.lower()
    mapping = {".pdf": "pdf", ".txt": "txt", ".md": "md", ".markdown": "md"}
    try:
        return mapping[suffix]
    except KeyError as error:
        raise IndexingError(
            "Only PDF, TXT, and Markdown documents are supported."
        ) from error


def checksum_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def index_document(
    document: KnowledgeDocument,
    *,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaKnowledgeStore | None = None,
) -> KnowledgeDocument:
    """Index one document atomically enough for a small synchronous app."""
    store = vector_store or ChromaKnowledgeStore()
    embedder = embedding_provider or GeminiEmbeddingProvider()
    document.status = KnowledgeDocument.STATUS_PROCESSING
    document.error_message = ""
    document.save(update_fields=("status", "error_message", "updated_at"))
    try:
        store.delete_document(document.knowledge_base, document.pk)
        data = _read_file(document)
        pages = extract_document(data, document.document_type)
        chunks = chunk_pages(pages)
        if not chunks:
            raise IndexingError("The document produced no usable chunks.")

        all_embeddings: list[list[float]] = []
        for start in range(0, len(chunks), EMBEDDING_BATCH_SIZE):
            batch = chunks[start : start + EMBEDDING_BATCH_SIZE]
            all_embeddings.extend(
                embedder.embed_documents([item.text for item in batch])
            )
        if len(all_embeddings) != len(chunks):
            raise IndexingError("The embedding provider returned an incomplete batch.")

        ids: list[str] = []
        texts: list[str] = []
        metadata: list[dict[str, object]] = []
        for chunk, embedding in zip(chunks, all_embeddings, strict=True):
            ids.append(
                f"kb:{document.knowledge_base_id}:doc:{document.pk}:chunk:{chunk.chunk_index}"
            )
            texts.append(chunk.text)
            metadata.append(_chunk_metadata(document, chunk))
        store.add_chunks(document.knowledge_base, ids, texts, metadata, all_embeddings)

        document.status = KnowledgeDocument.STATUS_READY
        document.error_message = ""
        document.page_count = len(pages) if document.document_type == "pdf" else None
        document.chunk_count = len(chunks)
        document.indexed_at = timezone.now()
        document.save(
            update_fields=(
                "status",
                "error_message",
                "page_count",
                "chunk_count",
                "indexed_at",
                "updated_at",
            ),
        )
        return document
    except Exception as error:
        try:
            store.delete_document(document.knowledge_base, document.pk)
        except Exception:
            pass
        message = (
            error.args[0]
            if isinstance(error, (IndexingError, ExtractionError)) and error.args
            else "Document indexing failed."
        )
        document.status = KnowledgeDocument.STATUS_FAILED
        document.error_message = str(message)[:500]
        document.chunk_count = 0
        document.indexed_at = None
        document.save(
            update_fields=(
                "status",
                "error_message",
                "chunk_count",
                "indexed_at",
                "updated_at",
            ),
        )
        raise IndexingError(str(message)) from error


def _read_file(document: KnowledgeDocument) -> bytes:
    document.file.open("rb")
    try:
        return document.file.read()
    finally:
        document.file.close()


def _chunk_metadata(document: KnowledgeDocument, chunk) -> dict[str, object]:
    metadata: dict[str, object] = {
        "knowledge_base_id": str(document.knowledge_base_id),
        "knowledge_base_slug": document.knowledge_base.slug,
        "document_id": str(document.pk),
        "document_title": document.title,
        "original_filename": document.original_name,
        "document_type": document.document_type,
        "is_overview": document.is_overview,
        "chunk_id": f"{document.pk}:{chunk.chunk_index}",
        "chunk_index": chunk.chunk_index,
        "version": document.version,
        "authority_rank": document.authority_rank,
        "office_scope": document.office_scope,
        "department_scope": document.department_scope,
    }
    if chunk.page_number is not None:
        metadata["page_number"] = chunk.page_number
    if chunk.section_title:
        metadata["section_title"] = chunk.section_title
    if document.effective_date:
        metadata["effective_date"] = document.effective_date.isoformat()
    return metadata
