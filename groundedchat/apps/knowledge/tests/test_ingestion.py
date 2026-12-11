"""Extraction, chunking, indexing, and the Knowledge panel's source flows."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from groundedchat.apps.knowledge.models import KnowledgeBase, KnowledgeDocument
from groundedchat.apps.knowledge.services.chunking import chunk_pages
from groundedchat.apps.knowledge.services.extraction import (
    ExtractedPage,
    ExtractionError,
    extract_document,
)
from groundedchat.apps.knowledge.services.indexing import IndexingError, index_document
from groundedchat.apps.knowledge.services.transcription import (
    FakeAudioTranscriptionProvider,
    TranscriptResult,
    TranscriptSegment,
)
from groundedchat.apps.knowledge.services.vector_store import ChromaKnowledgeStore
from groundedchat.testing import UNIT_VECTOR, FakeEmbeddings, wav_bytes

pytestmark = pytest.mark.django_db
WAV = b"RIFF" + b"\x00" * 4 + b"WAVE"


def make_document(knowledge_base, name, data, **fields) -> KnowledgeDocument:
    suffix = Path(name).suffix.lstrip(".")
    document = KnowledgeDocument.objects.create(
        knowledge_base=knowledge_base,
        title=fields.pop("title", name),
        original_name=name,
        mime_type=fields.pop("mime_type", "text/markdown"),
        size_bytes=len(data),
        sha256=fields.pop("sha256", name.ljust(64, "0")[:64]),
        document_type=fields.pop(
            "document_type", "audio" if suffix == "wav" else suffix
        ),
        **fields,
    )
    document.file.save(name, ContentFile(data), save=True)
    return document


def upload(client, knowledge_base, name, data, content_type, **extra):
    return client.post(
        reverse("knowledge:upload_document", args=(knowledge_base.pk,)),
        {
            "document": SimpleUploadedFile(name, data, content_type=content_type),
            **extra,
        },
        HTTP_HX_REQUEST="true",
    )


@pytest.fixture
def store(tmp_path) -> ChromaKnowledgeStore:
    return ChromaKnowledgeStore(tmp_path / "chroma-test")


# Extraction and chunking ---------------------------------------------------


def test_text_extraction_normalizes_whitespace_but_keeps_paragraphs():
    pages = extract_document(b"# Heading\r\n\r\nA   paragraph.\n\n\nNext.", "md")

    assert pages == [ExtractedPage("# Heading\n\nA paragraph.\n\nNext.")]


@pytest.mark.parametrize(
    ("data", "kind", "message"),
    [(b"not a pdf", "pdf", "PDF could not be read"), (b"", "txt", "empty")],
)
def test_unreadable_documents_fail_with_a_useful_message(data, kind, message):
    with pytest.raises(ExtractionError, match=message):
        extract_document(data, kind)


def test_chunks_keep_page_number_and_nearest_heading(settings):
    settings.RAG_CHUNK_SIZE, settings.RAG_CHUNK_OVERLAP = 60, 0
    text = "# Policy\n\n## Leave\n\nTake leave with notice.\n\n## Expenses\n\nSubmit receipts within 30 days."

    chunks = chunk_pages([ExtractedPage(text, 2)])

    assert {chunk.page_number for chunk in chunks} == {2}
    assert [chunk.section_title for chunk in chunks] == ["Leave", "Expenses"]


# Indexing ------------------------------------------------------------------


def test_reindexing_replaces_vectors_instead_of_duplicating(knowledge_base, store):
    document = make_document(
        knowledge_base, "expense.md", b"# Expense\n\nSubmit expenses within 30 days."
    )
    embeddings = FakeEmbeddings()

    index_document(document, embedding_provider=embeddings, vector_store=store)
    first = store.collection_for(knowledge_base).count()
    index_document(document, embedding_provider=embeddings, vector_store=store)

    document.refresh_from_db()
    assert document.status == KnowledgeDocument.STATUS_READY
    assert store.collection_for(knowledge_base).count() == first
    assert len(embeddings.batches) == 2


def test_audio_indexing_keeps_timestamps_and_reuses_the_transcript(
    knowledge_base, store
):
    document = make_document(knowledge_base, "returns.wav", WAV, mime_type="audio/wav")
    transcription = FakeAudioTranscriptionProvider(
        TranscriptResult(
            language="en",
            segments=[
                TranscriptSegment(12.5, 20.0, "Return the defective electronics item."),
                TranscriptSegment(
                    20.0, 31.25, "The official seller record is required."
                ),
            ],
        )
    )
    providers = {
        "embedding_provider": FakeEmbeddings(),
        "vector_store": store,
        "transcription_provider": transcription,
    }

    index_document(document, **providers)
    index_document(document, **providers)

    document.refresh_from_db()
    assert document.duration_seconds == 31.25
    assert document.transcript_path.endswith(".json")
    assert transcription.calls == [("audio/wav", "returns.wav")]
    match = store.search(knowledge_base, UNIT_VECTOR, 4)[0]
    assert match.metadata["source_kind"] == "audio"
    assert (match.metadata["start_seconds"], match.metadata["end_seconds"]) == (
        12.5,
        31.25,
    )


def test_failed_indexing_leaves_no_vectors_and_records_the_error(knowledge_base, store):
    document = make_document(
        knowledge_base, "broken.pdf", b"not a pdf", mime_type="application/pdf"
    )

    with pytest.raises(IndexingError, match="PDF could not be read"):
        index_document(
            document, embedding_provider=FakeEmbeddings(), vector_store=store
        )

    document.refresh_from_db()
    assert document.status == KnowledgeDocument.STATUS_FAILED
    assert store.collection_for(knowledge_base).count() == 0


# Knowledge panel views -------------------------------------------------------


def test_create_knowledge_base_adds_a_source_option(client):
    response = client.post(
        reverse("knowledge:create_knowledge_base"),
        {"name": "Sắm Đi Test"},
        HTTP_HX_REQUEST="true",
    )

    assert b'hx-swap-oob="beforeend:#knowledge-source"' in response.content
    created = KnowledgeBase.objects.get(name="Sắm Đi Test")
    assert created.collection_name == f"groundedchat-kb-{created.pk}"


def test_panel_separates_reusable_sources_from_turn_attachments(client, knowledge_base):
    html = client.get(reverse("chat:home")).content

    assert f"Add to {knowledge_base.name}".encode() in html
    assert b"MP3, WAV, or M4A" in html
    assert b"For reusable documents or audio, add them from Knowledge." in html


def test_audio_upload_becomes_a_ready_knowledge_document(
    client, knowledge_base, monkeypatch
):
    def fake_index(document):
        document.status, document.chunk_count = KnowledgeDocument.STATUS_READY, 2
        document.save()

    monkeypatch.setattr("groundedchat.apps.knowledge.views.index_document", fake_index)

    response = upload(
        client,
        knowledge_base,
        "meeting.wav",
        wav_bytes(),
        "audio/wav",
        title="Quarterly HR Meeting",
    )

    assert b"Indexed Quarterly HR Meeting." in response.content
    document = knowledge_base.documents.get()
    assert (document.document_type, document.status) == ("audio", "ready")


def test_background_upload_returns_at_once_and_the_row_polls(
    client, knowledge_base, settings, django_capture_on_commit_callbacks
):
    settings.KNOWLEDGE_INDEX_IN_BACKGROUND = True

    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        response = upload(
            client, knowledge_base, "policy.md", b"# Policy\n\nText.", "text/markdown"
        )

    document = knowledge_base.documents.get()
    assert document.status == KnowledgeDocument.STATUS_PROCESSING
    assert len(callbacks) == 1  # the indexing thread starts only after commit
    assert f"Processing {document.title}".encode() in response.content
    row = client.get(reverse("knowledge:document_row", args=(document.pk,))).content
    assert b'hx-trigger="every 2s"' in row


def test_invalid_audio_is_rejected_before_a_document_exists(client, knowledge_base):
    response = upload(client, knowledge_base, "broken.wav", b"RIFF junk", "audio/wav")

    assert b"The audio file signature is invalid." in response.content
    assert not knowledge_base.documents.exists()


def test_indexing_failure_is_shown_in_the_panel(client, knowledge_base, monkeypatch):
    def failed_index(document):
        document.status = KnowledgeDocument.STATUS_FAILED
        document.error_message = "The audio produced no usable transcript segments."
        document.save()
        raise IndexingError(document.error_message)

    monkeypatch.setattr(
        "groundedchat.apps.knowledge.views.index_document", failed_index
    )

    response = upload(client, knowledge_base, "failed.wav", wav_bytes(), "audio/wav")

    assert b"no usable transcript segments" in response.content
    assert knowledge_base.documents.get().status == KnowledgeDocument.STATUS_FAILED


def test_delete_removes_vectors_file_and_transcript(client, knowledge_base, settings):
    document = make_document(
        knowledge_base,
        "meeting.wav",
        wav_bytes(),
        mime_type="audio/wav",
        transcript_path="transcripts/meeting.json",
    )
    transcript = Path(settings.MEDIA_ROOT) / "transcripts" / "meeting.json"
    transcript.parent.mkdir(parents=True)
    transcript.write_text("{}", encoding="utf-8")
    stored = Path(document.file.path)

    client.post(
        reverse("knowledge:delete_document", args=(document.pk,)),
        HTTP_HX_REQUEST="true",
    )

    assert not knowledge_base.documents.exists()
    assert not stored.exists()
    assert not transcript.exists()


def test_audio_inspector_shows_a_playable_timestamped_transcript(
    client, knowledge_base, settings
):
    document = make_document(
        knowledge_base,
        "meeting.wav",
        wav_bytes(),
        mime_type="audio/wav",
        title="Quarterly HR Meeting",
        status=KnowledgeDocument.STATUS_READY,
        transcript_path="transcripts/meeting.json",
    )
    transcript = Path(settings.MEDIA_ROOT) / "transcripts" / "meeting.json"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(
        json.dumps(
            {
                "language": "en",
                "segments": [
                    {
                        "start_seconds": 3.0,
                        "end_seconds": 14.0,
                        "text": "The reimbursement deadline is seventeen days.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    html = client.get(
        reverse("knowledge:inspect_document", args=(document.pk,)),
        HTTP_HX_REQUEST="true",
    ).content

    assert b"The reimbursement deadline is seventeen days." in html
    assert b"Play from 00:03" in html
