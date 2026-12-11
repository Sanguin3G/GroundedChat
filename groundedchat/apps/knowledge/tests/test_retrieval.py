"""Retrieval gates, scope guard, sample corpus, Explore questions, and the graph."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from groundedchat.apps.knowledge.models import (
    KnowledgeBase,
    KnowledgeDocument,
    KnowledgeGraphEdge,
)
from groundedchat.apps.knowledge.services.embeddings import GeminiEmbeddingProvider
from groundedchat.apps.knowledge.services.exploration import generate_starter_questions
from groundedchat.apps.knowledge.services.fake_runtime import (
    FakeEmbeddingProvider,
    SampleCorpusStore,
)
from groundedchat.apps.knowledge.services.graph import (
    FakeGraphExtractionProvider,
    build_graph,
)
from groundedchat.apps.knowledge.services.indexing import index_document
from groundedchat.apps.knowledge.services.retrieval import retrieve
from groundedchat.apps.knowledge.services.scope import explicitly_named_other_base
from groundedchat.apps.knowledge.services.vector_store import ChromaKnowledgeStore
from groundedchat.testing import (
    FakeEmbeddings,
    FakeStructuredProvider,
    StaticVectorStore,
    vector_match,
)

pytestmark = pytest.mark.django_db
TOPICS = ("expense", "leave", "vehicle", "unrelated")


def topic_vector(text: str) -> list[float]:
    """One dimension per topic word, so similarity and MMR diversity are legible."""
    values = [0.0] * 768
    for index, word in enumerate(TOPICS):
        values[index] = float(word in text.lower())
    return values


class TopicEmbeddings:
    def embed_query(self, text: str) -> list[float]:
        return topic_vector(text)


def match(chunk_id: str, text: str, distance: float, **metadata):
    return vector_match(
        text,
        distance=distance,
        chunk_id=chunk_id,
        embedding=topic_vector(text),
        **metadata,
    )


def search(knowledge_base, query, mode, *matches, by_base=None):
    store = StaticVectorStore(*matches, by_base=by_base)
    result = retrieve(
        knowledge_base,
        query,
        mode,
        embedding_provider=TopicEmbeddings(),
        vector_store=store,
    )
    return result, store


# Retrieval gates -------------------------------------------------------------


def test_retrieval_only_searches_the_selected_base(knowledge_base):
    other = KnowledgeBase.objects.create(name="VinaQuick", slug="vinaquick-test")
    by_base = {
        knowledge_base.pk: [
            match("a", "expense deadline", 0.1),
            match("b", "leave", 0.2),
        ],
        other.pk: [match("v", "vehicle battery", 0.1)],
    }

    result, store = search(
        knowledge_base, "expense deadline", "balanced", by_base=by_base
    )

    assert store.queried == [knowledge_base.pk]
    assert [item.evidence_id for item in result.retained] == ["E1", "E2"]
    assert {item.chunk_id for item in result.retained} == {"a", "b"}


def test_strict_gate_abstains_on_weak_evidence(knowledge_base):
    result, _ = search(
        knowledge_base, "expense deadline", "strict", match("w", "unrelated", 1.2)
    )

    assert result.evidence_sufficient is False
    assert result.generation_skipped is True


def test_strict_keeps_diverse_evidence_without_leaking_vectors(knowledge_base):
    result, _ = search(
        knowledge_base,
        "expense deadline",
        "strict",
        match("one", "expense deadline", 0.05),
        match("two", "expense receipt deadline", 0.08),
        match("three", "leave entitlement", 0.2),
    )

    metadata = result.as_metadata(knowledge_base)
    assert len(result.retained) == 3
    assert metadata["embedding_dimensions"] == 768
    assert "_embedding" not in str(metadata)


def test_close_scores_prefer_the_later_higher_authority_document(knowledge_base):
    result, _ = search(
        knowledge_base,
        "current expense deadline",
        "balanced",
        match(
            "old",
            "The old expense deadline is 45 days.",
            0.20,
            authority_rank=10,
            effective_date="2025-01-01",
        ),
        match(
            "new",
            "The current expense deadline is 30 days.",
            0.22,
            authority_rank=50,
            effective_date="2026-01-15",
        ),
    )

    assert result.retained[0].chunk_id == "new"


# Scope guard -----------------------------------------------------------------


@pytest.fixture
def bases(db):
    return {
        slug: KnowledgeBase.objects.create(name=name, slug=slug)
        for name, slug in (
            ("MacroSoft Vietnam", "macrosoft-vietnam"),
            ("VinaQuick Motors", "vinaquick-motors"),
            ("Sắm Đi Vietnam", "sam-di-vietnam"),
        )
    }


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("How many leave days do MacroSoft employees receive?", "macrosoft-vietnam"),
        ("What is the return window on Sắm Đi Vietnam?", "sam-di-vietnam"),
        ("What is the return window on Sắm Đi?", "sam-di-vietnam"),
        ("What is the return window on Sam Di?", "sam-di-vietnam"),
        ("What are the employee leave rules?", None),
        ("Did I submit it?", None),
    ],
)
def test_scope_guard_only_flags_explicitly_named_other_bases(bases, question, expected):
    selected = bases["vinaquick-motors"]

    found = explicitly_named_other_base(question, selected, KnowledgeBase.objects.all())

    assert found == (bases[expected] if expected else None)


# Sample corpus (fake mode) ---------------------------------------------------


def test_sample_store_returns_chunks_linked_to_real_document_ids(db):
    base = KnowledgeBase.objects.create(name="Sắm Đi Vietnam", slug="sam-di-vietnam")
    document = KnowledgeDocument.objects.create(
        knowledge_base=base,
        title="Dispute Resolution Policy",
        original_name="08-dispute-resolution.md",
        size_bytes=1,
        sha256="e" * 64,
        document_type="md",
        status=KnowledgeDocument.STATUS_READY,
    )

    matches = SampleCorpusStore().search(
        base, FakeEmbeddingProvider().embed_query("escalate seller rejection"), 4
    )

    top = matches[0]
    assert top.metadata["original_filename"] == document.original_name
    assert top.metadata["document_id"] == str(document.pk)
    assert top.metadata["section_title"]
    assert top.chunk_id.startswith("sam-di-vietnam:")


def test_sample_store_searches_audio_transcripts(db):
    base = KnowledgeBase.objects.create(
        name="VinaQuick Motors", slug="vinaquick-motors"
    )

    matches = SampleCorpusStore(link_documents=False).search(
        base,
        FakeEmbeddingProvider().embed_query(
            "service advisor briefing switched centers"
        ),
        3,
    )

    audio = next(
        m
        for m in matches
        if m.metadata["original_filename"] == "10-service-advisor-briefing.wav"
    )
    # Offline audio chunks keep the same timestamp provenance as indexed ones.
    assert audio.metadata["source_kind"] == "audio"
    assert 0 <= audio.metadata["start_seconds"] < audio.metadata["end_seconds"]


# Explore questions, embeddings, and the graph --------------------------------


def test_starter_questions_are_cleaned_and_cached(knowledge_base):
    provider = FakeStructuredProvider(
        {"questions": ["What is MacroSoft?", "What is MacroSoft?", "", "x" * 181]}
    )

    questions = generate_starter_questions(knowledge_base, provider=provider)

    assert (
        questions
        == knowledge_base.generated_starter_questions
        == ["What is MacroSoft?"]
    )
    assert knowledge_base.starter_questions_generated_at is not None
    assert "MacroSoft Vietnam" in provider.requests[0].prompt


def test_gemini_embedding_provider_sends_one_content_object_per_chunk():
    sent = {}

    def embed_content(*, model, contents, config):
        sent["contents"] = contents
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=[0.0] * 768) for _ in contents]
        )

    client = SimpleNamespace(models=SimpleNamespace(embed_content=embed_content))
    provider = GeminiEmbeddingProvider(api_key="test-only", client=client)

    vectors = provider.embed_documents(["first chunk", "second chunk"])

    assert [len(vector) for vector in vectors] == [768, 768]
    assert [item.parts[0].text for item in sent["contents"]] == [
        "first chunk",
        "second chunk",
    ]


def test_graph_edges_cite_a_document_and_chunk(knowledge_base, tmp_path):
    from django.core.files.base import ContentFile

    document = KnowledgeDocument.objects.create(
        knowledge_base=knowledge_base,
        title="Returns policy",
        original_name="returns.md",
        size_bytes=1,
        sha256="d" * 64,
        document_type="md",
    )
    document.file.save(
        "returns.md",
        ContentFile("Seller official store returns defective electronics for refund."),
        save=True,
    )
    store = ChromaKnowledgeStore(tmp_path / "graph-chroma")
    index_document(document, embedding_provider=FakeEmbeddings(), vector_store=store)

    result = build_graph(knowledge_base, FakeGraphExtractionProvider(), store)

    edge = KnowledgeGraphEdge.objects.filter(knowledge_base=knowledge_base).first()
    assert result["nodes"] >= 3 and result["edges"] >= 2
    assert edge.evidence_document_id == document.pk
    assert edge.evidence_chunk_id and edge.evidence_excerpt
