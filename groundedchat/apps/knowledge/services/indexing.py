"""Document extraction, embedding, and Chroma indexing.

`index_document` runs synchronously (seeding, tests, reindex fallback).
`index_document_in_background` runs the same work in a daemon thread after the
current transaction commits, so an upload request returns immediately and the
Knowledge panel polls the document's status.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from dataclasses import dataclass
from pathlib import PurePath

from django.conf import settings
from django.db import close_old_connections, transaction
from django.utils import timezone

from ..models import KnowledgeBase, KnowledgeDocument
from .chunking import chunk_pages
from .embeddings import EmbeddingProvider, get_embedding_provider
from .extraction import ExtractionError, extract_document
from .transcription import (
    AudioTranscriptionProvider,
    TranscriptResult,
    delete_transcript,
    get_transcription_provider,
    read_transcript,
    write_transcript,
)
from .vector_store import ChromaKnowledgeStore

logger = logging.getLogger(__name__)

EMBEDDING_BATCH_SIZE = 16
DOCUMENT_TYPES = {
    ".pdf": "pdf",
    ".txt": "txt",
    ".md": "md",
    ".markdown": "md",
    ".mp3": "audio",
    ".wav": "audio",
    ".m4a": "audio",
    ".mp4": "audio",
}


class IndexingError(ValueError):
    """A document could not be safely indexed."""


@dataclass(frozen=True)
class AudioChunk:
    """A transcript chunk that keeps its timestamp provenance."""

    text: str
    chunk_index: int
    start_seconds: float
    end_seconds: float
    speaker: str = ""
    page_number: int | None = None
    section_title: str = ""


def document_type_for_name(name: str) -> str:
    try:
        return DOCUMENT_TYPES[PurePath(name).suffix.lower()]
    except KeyError as error:
        raise IndexingError(
            "Only PDF, TXT, Markdown, MP3, WAV, and M4A documents are supported."
        ) from error


def checksum_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def mark_starter_questions_stale(knowledge_base: KnowledgeBase) -> None:
    """Cached Explore questions describe the old inventory; drop them."""
    knowledge_base.generated_starter_questions = []
    knowledge_base.starter_questions_generated_at = None
    knowledge_base.save(
        update_fields=(
            "generated_starter_questions",
            "starter_questions_generated_at",
            "updated_at",
        ),
    )


def index_document_in_background(document: KnowledgeDocument) -> None:
    """Mark the document processing and index it in a thread after commit."""
    document.status = KnowledgeDocument.STATUS_PROCESSING
    document.error_message = ""
    document.save(update_fields=("status", "error_message", "updated_at"))
    document_id = document.pk

    def run() -> None:
        try:
            index_document(
                KnowledgeDocument.objects.select_related("knowledge_base").get(
                    pk=document_id
                )
            )
        except IndexingError:
            pass  # The failure is stored on the document and shown in the panel.
        except Exception:
            logger.exception("Background indexing crashed for document %s", document_id)
        finally:
            close_old_connections()

    transaction.on_commit(
        lambda: threading.Thread(
            target=run, name=f"index-document-{document_id}", daemon=True
        ).start()
    )


def index_document(
    document: KnowledgeDocument,
    *,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaKnowledgeStore | None = None,
    transcription_provider: AudioTranscriptionProvider | None = None,
) -> KnowledgeDocument:
    """Index one document; on any failure, leave no partial vectors behind."""
    store = vector_store or ChromaKnowledgeStore()
    embedder = embedding_provider or get_embedding_provider()
    document.status = KnowledgeDocument.STATUS_PROCESSING
    document.error_message = ""
    document.save(update_fields=("status", "error_message", "updated_at"))
    previous_transcript_path = document.transcript_path
    try:
        store.delete_document(document.knowledge_base, document.pk)
        data = _read_file(document)
        transcript = None
        pages = []
        if document.document_type == "audio":
            transcript = _load_or_transcribe(document, data, transcription_provider)
            chunks = _chunk_transcript(transcript)
        else:
            pages = extract_document(data, document.document_type)
            chunks = chunk_pages(pages)
        if not chunks:
            raise IndexingError("The document produced no usable chunks.")

        embeddings: list[list[float]] = []
        for start in range(0, len(chunks), EMBEDDING_BATCH_SIZE):
            batch = chunks[start : start + EMBEDDING_BATCH_SIZE]
            embeddings.extend(embedder.embed_documents([item.text for item in batch]))
        if len(embeddings) != len(chunks):
            raise IndexingError("The embedding provider returned an incomplete batch.")

        store.add_chunks(
            document.knowledge_base,
            [
                f"kb:{document.knowledge_base_id}:doc:{document.pk}:chunk:{chunk.chunk_index}"
                for chunk in chunks
            ],
            [chunk.text for chunk in chunks],
            [_chunk_metadata(document, chunk) for chunk in chunks],
            embeddings,
        )

        document.status = KnowledgeDocument.STATUS_READY
        document.page_count = len(pages) if document.document_type == "pdf" else None
        document.chunk_count = len(chunks)
        if transcript is not None:
            document.duration_seconds = (
                max((segment.end_seconds for segment in transcript.segments), default=0)
                or None
            )
        document.indexed_at = timezone.now()
        document.save(
            update_fields=(
                "status",
                "page_count",
                "chunk_count",
                "duration_seconds",
                "indexed_at",
                "transcript_path",
                "updated_at",
            ),
        )
        mark_starter_questions_stale(document.knowledge_base)
        return document
    except Exception as error:
        try:
            store.delete_document(document.knowledge_base, document.pk)
        except Exception:
            logger.warning("Could not remove partial vectors for %s", document.pk)
        message = (
            error.args[0]
            if isinstance(error, (IndexingError, ExtractionError)) and error.args
            else "Document indexing failed."
        )
        if document.transcript_path != previous_transcript_path:
            delete_transcript(document)
            document.transcript_path = previous_transcript_path
        document.status = KnowledgeDocument.STATUS_FAILED
        document.error_message = str(message)[:500]
        document.chunk_count = 0
        if not previous_transcript_path:
            document.duration_seconds = None
        document.indexed_at = None
        document.save(
            update_fields=(
                "status",
                "error_message",
                "chunk_count",
                "duration_seconds",
                "indexed_at",
                "transcript_path",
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
    if isinstance(chunk, AudioChunk):
        metadata["source_kind"] = "audio"
        metadata["source_url"] = document.file.url
        metadata["start_seconds"] = round(chunk.start_seconds, 3)
        metadata["end_seconds"] = round(chunk.end_seconds, 3)
        if chunk.speaker:
            metadata["speaker"] = chunk.speaker
    return metadata


def _load_or_transcribe(
    document: KnowledgeDocument,
    data: bytes,
    provider: AudioTranscriptionProvider | None,
) -> TranscriptResult:
    """Reuse a valid persisted transcript; otherwise transcribe and persist."""
    existing = read_transcript(document)
    if existing is not None and existing.segments:
        return existing
    provider = provider or get_transcription_provider()
    result = provider.transcribe(data, document.mime_type, document.original_name)
    if not result.segments:
        raise IndexingError("The audio produced no usable transcript segments.")
    document.transcript_path = write_transcript(document, result)
    document.save(update_fields=("transcript_path", "updated_at"))
    return result


def _chunk_transcript(result: TranscriptResult) -> list[AudioChunk]:
    """Group adjacent transcript segments up to the configured chunk size."""
    chunks: list[AudioChunk] = []
    texts: list[str] = []
    start = end = 0.0
    speaker = ""
    for segment in result.segments:
        if texts and len(" ".join(texts)) + len(segment.text) > settings.RAG_CHUNK_SIZE:
            chunks.append(AudioChunk(" ".join(texts), len(chunks), start, end, speaker))
            texts = []
        if not texts:
            start = segment.start_seconds
            speaker = segment.speaker
        texts.append(segment.text)
        end = segment.end_seconds
    if texts:
        chunks.append(AudioChunk(" ".join(texts), len(chunks), start, end, speaker))
    return chunks
