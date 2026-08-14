import io
import json
import wave
from pathlib import Path

import pytest
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from groundedchat.apps.knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeGraphEdge,
    KnowledgeGraphNode,
)
from groundedchat.apps.knowledge.services.fake_runtime import (
    FakeBrowserVectorStore,
    FakeEmbeddingProvider,
)
from groundedchat.apps.knowledge.services.graph import (
    FakeGraphExtractionProvider,
    build_graph,
)
from groundedchat.apps.knowledge.services.indexing import IndexingError, index_document
from groundedchat.apps.knowledge.services.transcription import (
    FakeAudioTranscriptionProvider,
    TranscriptResult,
    TranscriptSegment,
)
from groundedchat.apps.knowledge.services.vector_store import ChromaKnowledgeStore


class AudioEmbeddingProvider:
    def embed_documents(self, texts):
        return [[1.0] + [0.0] * 767 for _ in texts]

    def embed_query(self, text):
        del text
        return [1.0] + [0.0] * 767


def valid_wav_bytes() -> bytes:
    """Return a small structurally valid PCM WAV fixture for upload tests."""
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\x00\x00" * 80)
    return stream.getvalue()


@pytest.fixture
def knowledge_base(db):
    return KnowledgeBase.objects.create(
        name="Sắm Đi Vietnam", slug="sam-di-vietnam", description="Test base"
    )


@pytest.mark.django_db
def test_audio_indexing_persists_transcript_timestamps_and_metadata(
    knowledge_base: KnowledgeBase, tmp_path: Path
):
    document = KnowledgeDocument.objects.create(
        knowledge_base=knowledge_base,
        title="Returns meeting",
        original_name="returns.wav",
        mime_type="audio/wav",
        size_bytes=16,
        sha256="b" * 64,
        document_type="audio",
    )
    document.file.save(
        "returns.wav", ContentFile(b"RIFF" + b"\x00" * 4 + b"WAVE"), save=True
    )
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
    store = ChromaKnowledgeStore(tmp_path / "chroma")

    index_document(
        document,
        embedding_provider=AudioEmbeddingProvider(),
        vector_store=store,
        transcription_provider=transcription,
    )

    document.refresh_from_db()
    assert document.status == KnowledgeDocument.STATUS_READY
    assert document.transcript_path.endswith(".json")
    assert document.duration_seconds == 31.25
    assert transcription.calls == [("audio/wav", "returns.wav")]
    matches = store.search(knowledge_base, [1.0] + [0.0] * 767, 4)
    assert matches[0].metadata["source_kind"] == "audio"
    assert matches[0].metadata["start_seconds"] == 12.5
    assert matches[0].metadata["end_seconds"] == 31.25


@pytest.mark.django_db
def test_audio_reindex_reuses_transcript(knowledge_base: KnowledgeBase, tmp_path: Path):
    document = KnowledgeDocument.objects.create(
        knowledge_base=knowledge_base,
        title="Meeting",
        original_name="meeting.wav",
        mime_type="audio/wav",
        size_bytes=16,
        sha256="c" * 64,
        document_type="audio",
    )
    document.file.save(
        "meeting.wav", ContentFile(b"RIFF" + b"\x00" * 4 + b"WAVE"), save=True
    )
    transcription = FakeAudioTranscriptionProvider()
    store = ChromaKnowledgeStore(tmp_path / "chroma")
    kwargs = {
        "embedding_provider": AudioEmbeddingProvider(),
        "vector_store": store,
        "transcription_provider": transcription,
    }
    index_document(document, **kwargs)
    index_document(document, **kwargs)

    assert len(transcription.calls) == 1


@pytest.mark.django_db
def test_graph_build_edges_keep_document_and_chunk_provenance(
    knowledge_base: KnowledgeBase, tmp_path: Path
):
    document = KnowledgeDocument.objects.create(
        knowledge_base=knowledge_base,
        title="Returns policy",
        original_name="returns.md",
        mime_type="text/markdown",
        size_bytes=50,
        sha256="d" * 64,
        document_type="md",
    )
    document.file.save(
        "returns.md",
        ContentFile("Seller official store returns defective electronics for refund."),
        save=True,
    )
    store = ChromaKnowledgeStore(tmp_path / "chroma")
    index_document(
        document,
        embedding_provider=AudioEmbeddingProvider(),
        vector_store=store,
    )

    result = build_graph(knowledge_base, FakeGraphExtractionProvider(), store)

    assert result["nodes"] >= 3
    assert result["edges"] >= 2
    assert KnowledgeGraphNode.objects.filter(knowledge_base=knowledge_base).exists()
    edge = KnowledgeGraphEdge.objects.filter(knowledge_base=knowledge_base).first()
    assert edge.evidence_document_id == document.pk
    assert edge.evidence_chunk_id
    assert edge.evidence_excerpt


@pytest.mark.django_db
def test_fake_lab_vectors_join_real_document_ids(knowledge_base):
    knowledge_base.slug = "sam-di-vietnam"
    knowledge_base.save(update_fields=("slug",))
    document = KnowledgeDocument.objects.create(
        knowledge_base=knowledge_base,
        title="Marketplace overview",
        original_name="00-marketplace-overview.md",
        mime_type="text/markdown",
        size_bytes=50,
        sha256="e" * 64,
        document_type="md",
        status=KnowledgeDocument.STATUS_READY,
    )

    matches = FakeBrowserVectorStore().search(
        knowledge_base,
        FakeEmbeddingProvider().embed_query("marketplace overview"),
        4,
    )

    overview = next(
        match
        for match in matches
        if match.metadata["original_filename"] == document.original_name
    )
    assert overview.metadata["document_id"] == str(document.pk)


@pytest.mark.django_db
def test_audio_upload_is_a_knowledge_document_not_a_turn_attachment(
    client, knowledge_base, monkeypatch
):
    def fake_index(document):
        document.status = KnowledgeDocument.STATUS_READY
        document.chunk_count = 1
        document.save(update_fields=("status", "chunk_count", "updated_at"))
        return document

    monkeypatch.setattr("groundedchat.apps.knowledge.views.index_document", fake_index)
    response = client.post(
        reverse("knowledge:upload_document", args=(knowledge_base.pk,)),
        {
            "document": SimpleUploadedFile(
                "meeting.wav",
                b"RIFF" + b"\x00" * 4 + b"WAVE",
                content_type="audio/wav",
            )
        },
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    document = KnowledgeDocument.objects.get(knowledge_base=knowledge_base)
    assert document.document_type == "audio"
    assert document.status == KnowledgeDocument.STATUS_READY


@pytest.mark.django_db
def test_knowledge_panel_exposes_explicit_source_flow(client, knowledge_base):
    response = client.get(reverse("chat:home"))

    assert response.status_code == 200
    assert b"Add source" in response.content
    assert f"Add to {knowledge_base.name}".encode() in response.content
    assert b"MP3, WAV, or M4A" in response.content
    assert (
        f'hx-post="{reverse("knowledge:upload_document", args=(knowledge_base.pk,))}"'.encode()
        in response.content
    )
    assert b"Add to this turn" in response.content
    assert (
        b"For reusable documents or audio, add them from Knowledge." in response.content
    )


@pytest.mark.django_db
def test_audio_source_upload_uses_explicit_base_and_returns_panel_fragment(
    client, knowledge_base, monkeypatch
):
    def fake_index(document):
        document.status = KnowledgeDocument.STATUS_READY
        document.chunk_count = 2
        document.save(update_fields=("status", "chunk_count", "updated_at"))
        return document

    monkeypatch.setattr("groundedchat.apps.knowledge.views.index_document", fake_index)
    response = client.post(
        reverse("knowledge:upload_document", args=(knowledge_base.pk,)),
        {
            "title": "Quarterly HR Meeting",
            "document": SimpleUploadedFile(
                "meeting.wav", valid_wav_bytes(), content_type="audio/wav"
            ),
        },
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert b'id="knowledge-region"' in response.content
    assert b"Quarterly HR Meeting" in response.content
    assert b"Indexed Quarterly HR Meeting." in response.content
    document = KnowledgeDocument.objects.get(knowledge_base=knowledge_base)
    assert document.document_type == "audio"
    assert document.original_name == "meeting.wav"
    assert document.status == KnowledgeDocument.STATUS_READY


@pytest.mark.django_db
def test_invalid_audio_is_rejected_before_indexing(client, knowledge_base):
    response = client.post(
        reverse("knowledge:upload_document", args=(knowledge_base.pk,)),
        {
            "document": SimpleUploadedFile(
                "broken.wav", b"RIFF but not a WAVE file", content_type="audio/wav"
            )
        },
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert b"The audio file signature is invalid." in response.content
    assert not KnowledgeDocument.objects.filter(knowledge_base=knowledge_base).exists()


@pytest.mark.django_db
def test_audio_source_failure_is_local_and_persists_failed_document(
    client, knowledge_base, monkeypatch
):
    def failed_index(document):
        document.status = KnowledgeDocument.STATUS_FAILED
        document.error_message = "The audio produced no usable transcript segments."
        document.save(update_fields=("status", "error_message", "updated_at"))
        raise IndexingError(document.error_message)

    monkeypatch.setattr(
        "groundedchat.apps.knowledge.views.index_document", failed_index
    )
    response = client.post(
        reverse("knowledge:upload_document", args=(knowledge_base.pk,)),
        {
            "document": SimpleUploadedFile(
                "failed.wav", valid_wav_bytes(), content_type="audio/wav"
            )
        },
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert b"The audio produced no usable transcript segments." in response.content
    document = KnowledgeDocument.objects.get(knowledge_base=knowledge_base)
    assert document.status == KnowledgeDocument.STATUS_FAILED


@pytest.mark.django_db
def test_audio_inspector_renders_timestamped_transcript(
    client, knowledge_base, tmp_path, settings
):
    settings.MEDIA_ROOT = tmp_path
    document = KnowledgeDocument.objects.create(
        knowledge_base=knowledge_base,
        title="Quarterly HR Meeting",
        original_name="meeting.wav",
        mime_type="audio/wav",
        size_bytes=len(valid_wav_bytes()),
        sha256="f" * 64,
        document_type="audio",
        status=KnowledgeDocument.STATUS_READY,
        duration_seconds=31.25,
        chunk_count=2,
        transcript_path="transcripts/meeting.json",
    )
    document.file.save("meeting.wav", ContentFile(valid_wav_bytes()), save=True)
    transcript_path = tmp_path / "transcripts" / "meeting.json"
    transcript_path.parent.mkdir()
    transcript_path.write_text(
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

    response = client.get(
        reverse("knowledge:inspect_document", args=(document.pk,)),
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert b"Quarterly HR Meeting" in response.content
    assert b"Transcript" in response.content
    assert b"The reimbursement deadline is seventeen days." in response.content
    assert b"Play from 00:03" in response.content
    assert b"inspector-audio-" in response.content
