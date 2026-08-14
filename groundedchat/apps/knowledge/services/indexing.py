"""Synchronous document extraction, embedding, and Chroma indexing."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePath

from django.conf import settings
from django.utils import timezone

from ..models import KnowledgeDocument
from .chunking import chunk_pages
from .embeddings import EmbeddingProvider, GeminiEmbeddingProvider
from .extraction import ExtractionError, extract_document
from .transcription import (
    AudioTranscriptionProvider,
    GeminiAudioTranscriptionProvider,
    TranscriptResult,
    TranscriptSegment,
)
from .vector_store import ChromaKnowledgeStore


class IndexingError(ValueError):
    """A document could not be safely indexed."""


EMBEDDING_BATCH_SIZE = 16


def document_type_for_name(name: str) -> str:
    suffix = PurePath(name).suffix.lower()
    mapping = {
        ".pdf": "pdf",
        ".txt": "txt",
        ".md": "md",
        ".markdown": "md",
        ".mp3": "audio",
        ".wav": "audio",
        ".m4a": "audio",
        ".mp4": "audio",
    }
    try:
        return mapping[suffix]
    except KeyError as error:
        raise IndexingError(
            "Only PDF, TXT, Markdown, MP3, WAV, and M4A documents are supported."
        ) from error


def checksum_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def index_document(
    document: KnowledgeDocument,
    *,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaKnowledgeStore | None = None,
    transcription_provider: AudioTranscriptionProvider | None = None,
) -> KnowledgeDocument:
    """Index one document atomically enough for a small synchronous app."""
    store = vector_store or ChromaKnowledgeStore()
    embedder = embedding_provider or GeminiEmbeddingProvider()
    document.status = KnowledgeDocument.STATUS_PROCESSING
    document.error_message = ""
    document.save(update_fields=("status", "error_message", "updated_at"))
    previous_transcript_path = document.transcript_path
    try:
        store.delete_document(document.knowledge_base, document.pk)
        data = _read_file(document)
        transcript_result = None
        if document.document_type == "audio":
            transcript_result = _load_or_transcribe(
                document, data, transcription_provider
            )
            chunks = _chunk_transcript(transcript_result)
            pages = []
        else:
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
        if transcript_result is not None:
            document.duration_seconds = (
                max(
                    (segment.end_seconds for segment in transcript_result.segments),
                    default=0.0,
                )
                or None
            )
        document.indexed_at = timezone.now()
        document.save(
            update_fields=(
                "status",
                "error_message",
                "page_count",
                "chunk_count",
                "duration_seconds",
                "indexed_at",
                "transcript_path",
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
        if (
            document.document_type == "audio"
            and document.transcript_path
            and document.transcript_path != previous_transcript_path
        ):
            transcript = Path(settings.MEDIA_ROOT) / document.transcript_path
            if transcript.is_file():
                transcript.unlink()
            document.transcript_path = ""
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
    if document.document_type == "audio":
        metadata["source_kind"] = "audio"
        metadata["source_url"] = document.file.url
    if chunk.page_number is not None:
        metadata["page_number"] = chunk.page_number
    if chunk.section_title:
        metadata["section_title"] = chunk.section_title
    if document.effective_date:
        metadata["effective_date"] = document.effective_date.isoformat()
    if getattr(chunk, "start_seconds", None) is not None:
        metadata["source_kind"] = "audio"
        metadata["start_seconds"] = round(float(chunk.start_seconds), 3)
        metadata["end_seconds"] = round(float(chunk.end_seconds), 3)
        if getattr(chunk, "speaker", ""):
            metadata["speaker"] = chunk.speaker
    return metadata


def _load_or_transcribe(
    document: KnowledgeDocument,
    data: bytes,
    provider: AudioTranscriptionProvider | None,
) -> TranscriptResult:
    if document.transcript_path:
        path = Path(settings.MEDIA_ROOT) / document.transcript_path
        if path.is_file():
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                return TranscriptResult(
                    language=str(payload.get("language", "") or ""),
                    segments=[
                        TranscriptSegment(
                            float(item["start_seconds"]),
                            float(item["end_seconds"]),
                            str(item["text"]),
                            str(item.get("speaker", "") or ""),
                        )
                        for item in payload.get("segments", [])
                    ],
                )
            except OSError, KeyError, TypeError, ValueError, json.JSONDecodeError:
                pass
    if provider is None:
        if getattr(settings, "GROUNDEDCHAT_FAKE_PROVIDER", False):
            from .transcription import FakeAudioTranscriptionProvider

            provider = FakeAudioTranscriptionProvider()
        else:
            provider = GeminiAudioTranscriptionProvider(api_key=settings.GEMINI_API_KEY)
    result = provider.transcribe(data, document.mime_type, document.original_name)
    if not result.segments:
        raise IndexingError("The audio produced no usable transcript segments.")
    root = Path(settings.TRANSCRIPT_ROOT)
    root.mkdir(parents=True, exist_ok=True)
    relative = Path("transcripts") / f"{document.pk}-{document.sha256[:12]}.json"
    path = Path(settings.MEDIA_ROOT) / relative
    path.write_text(
        json.dumps(
            {
                "language": result.language,
                "segments": [
                    {
                        "start_seconds": segment.start_seconds,
                        "end_seconds": segment.end_seconds,
                        "text": segment.text,
                        "speaker": segment.speaker,
                    }
                    for segment in result.segments
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    document.transcript_path = str(relative).replace("\\", "/")
    document.save(update_fields=("transcript_path", "updated_at"))
    return result


def _chunk_transcript(result: TranscriptResult):
    from dataclasses import dataclass

    @dataclass(frozen=True)
    class AudioChunk:
        text: str
        chunk_index: int
        page_number: int | None
        section_title: str
        start_index: int
        start_seconds: float
        end_seconds: float
        speaker: str

    chunks = []
    current = []
    start = end = 0.0
    speaker = ""
    limit = int(getattr(settings, "RAG_CHUNK_SIZE", 900))
    for segment in result.segments:
        if current and len(" ".join(current)) + len(segment.text) > limit:
            chunks.append(
                AudioChunk(
                    " ".join(current), len(chunks), None, "", 0, start, end, speaker
                )
            )
            current = []
        if not current:
            start = segment.start_seconds
            speaker = segment.speaker
        current.append(segment.text)
        end = segment.end_seconds
    if current:
        chunks.append(
            AudioChunk(" ".join(current), len(chunks), None, "", 0, start, end, speaker)
        )
    return chunks
