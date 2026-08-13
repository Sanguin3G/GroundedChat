from pathlib import Path

import pytest
from django.core.files.base import ContentFile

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
from groundedchat.apps.knowledge.services.indexing import index_document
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
