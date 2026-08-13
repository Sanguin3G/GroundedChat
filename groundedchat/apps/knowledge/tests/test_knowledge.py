from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from django.core.files.base import ContentFile
from django.urls import reverse

from groundedchat.apps.knowledge.models import KnowledgeBase, KnowledgeDocument
from groundedchat.apps.knowledge.services.chunking import chunk_pages
from groundedchat.apps.knowledge.services.embeddings import (
    EmbeddingError,
    GeminiEmbeddingProvider,
)
from groundedchat.apps.knowledge.services.exploration import generate_starter_questions
from groundedchat.apps.knowledge.services.extraction import (
    ExtractedPage,
    ExtractionError,
    extract_document,
)
from groundedchat.apps.knowledge.services.indexing import index_document
from groundedchat.apps.knowledge.services.retrieval import retrieve
from groundedchat.apps.knowledge.services.vector_store import (
    VectorMatch,
)


class FakeEmbeddingProvider:
    def __init__(self) -> None:
        self.document_batches: list[list[str]] = []
        self.query_calls: list[str] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_batches.append(texts)
        return [self.vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        self.query_calls.append(text)
        return self.vector(text)

    @staticmethod
    def vector(text: str) -> list[float]:
        values = [0.0] * 768
        lowered = text.lower()
        values[0] = 1.0 if "expense" in lowered else 0.0
        values[1] = 1.0 if "leave" in lowered else 0.0
        values[2] = 1.0 if "vehicle" in lowered else 0.0
        values[3] = 1.0 if "unrelated" in lowered else 0.0
        return values


class FakeStore:
    def __init__(self, matches_by_base: dict[int, list[VectorMatch]]) -> None:
        self.matches_by_base = matches_by_base
        self.queried_base: int | None = None

    def search(self, knowledge_base, query_embedding, limit):
        self.queried_base = knowledge_base.pk
        return self.matches_by_base.get(knowledge_base.pk, [])[:limit]


class FakeEmbeddingModels:
    def __init__(self) -> None:
        self.contents = None

    def embed_content(self, *, model, contents, config):
        self.contents = contents
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=[0.0] * 768) for _ in contents]
        )


class FakeEmbeddingClient:
    def __init__(self) -> None:
        self.models = FakeEmbeddingModels()


class FakeStructuredProvider:
    def __init__(self, payload):
        self.payload = payload
        self.request = None

    def generate_structured(self, request):
        self.request = request
        return self.payload


@pytest.fixture
def knowledge_base(db) -> KnowledgeBase:
    return KnowledgeBase.objects.create(
        name="MacroSoft Vietnam",
        slug="macrosoft-test",
        description="Test base",
    )


def match(
    chunk_id: str, text: str, distance: float, document_id: str = "1"
) -> VectorMatch:
    return VectorMatch(
        chunk_id=chunk_id,
        text=text,
        metadata={
            "document_id": document_id,
            "document_title": "Expense Policy",
            "original_filename": "expense.md",
            "chunk_index": 0,
            "authority_rank": 30,
        },
        distance=distance,
        embedding=FakeEmbeddingProvider.vector(text),
    )


@pytest.mark.django_db
def test_knowledge_base_gets_stable_collection_name(knowledge_base):
    assert knowledge_base.collection_name == f"groundedchat-kb-{knowledge_base.pk}"


@pytest.mark.django_db
def test_create_knowledge_base_returns_source_option_oob(client):
    response = client.post(
        reverse("knowledge:create_knowledge_base"),
        {"name": "Sắm Đi Test"},
        HTTP_HX_REQUEST="true",
    )

    assert response.status_code == 200
    assert b"Knowledge base created." in response.content
    assert b'hx-swap-oob="beforeend:#knowledge-source"' in response.content
    assert KnowledgeBase.objects.filter(name="Sắm Đi Test").exists()


def test_text_and_markdown_extraction_preserve_paragraphs():
    pages = extract_document(b"# Heading\r\n\r\nA   paragraph.\n\n\nNext.", "md")

    assert pages == [ExtractedPage("# Heading\n\nA paragraph.\n\nNext.")]


def test_malformed_and_empty_pdf_fail_usefully():
    with pytest.raises(ExtractionError, match="PDF could not be read"):
        extract_document(b"not a pdf", "pdf")
    with pytest.raises(ExtractionError, match="empty"):
        extract_document(b"", "txt")


def test_chunk_metadata_preserves_page_and_section():
    chunks = chunk_pages([ExtractedPage("# Expense\n\nSubmit the expense.", 2)])

    assert chunks[0].page_number == 2
    assert chunks[0].section_title == "Expense"
    assert chunks[0].chunk_index == 0


@pytest.mark.django_db
def test_index_reindex_and_delete_have_no_duplicate_vectors(
    knowledge_base, tmp_path: Path
):
    document = KnowledgeDocument.objects.create(
        knowledge_base=knowledge_base,
        title="Expense Policy",
        original_name="expense.md",
        mime_type="text/markdown",
        size_bytes=44,
        sha256="a" * 64,
        document_type="md",
    )
    document.file.save(
        "expense.md",
        ContentFile("# Expense\n\nSubmit expenses within 30 days."),
        save=True,
    )
    fake = FakeEmbeddingProvider()
    from groundedchat.apps.knowledge.services.vector_store import ChromaKnowledgeStore

    store = ChromaKnowledgeStore(tmp_path / "chroma")
    index_document(document, embedding_provider=fake, vector_store=store)
    first_count = store.collection_for(knowledge_base).count()
    index_document(document, embedding_provider=fake, vector_store=store)

    assert first_count == store.collection_for(knowledge_base).count()
    assert document.refresh_from_db() is None
    assert document.status == KnowledgeDocument.STATUS_READY
    assert len(fake.document_batches) == 2

    store.delete_document(knowledge_base, document.pk)
    assert store.collection_for(knowledge_base).count() == 0


@pytest.mark.django_db
def test_retrieval_isolated_and_balanced_keeps_top_results(knowledge_base):
    other = KnowledgeBase.objects.create(name="VinaQuick", slug="vinaquick-test")
    store = FakeStore(
        {
            knowledge_base.pk: [
                match("a", "expense deadline", 0.1),
                match("b", "leave", 0.2),
            ],
            other.pk: [match("v", "vehicle battery", 0.1)],
        },
    )
    result = retrieve(
        knowledge_base,
        "expense deadline",
        "balanced",
        embedding_provider=FakeEmbeddingProvider(),
        vector_store=store,
    )

    assert store.queried_base == knowledge_base.pk
    assert result.evidence_sufficient is True
    assert [item.evidence_id for item in result.retained] == ["E1", "E2"]
    assert all(item.metadata["document_id"] == "1" for item in result.retained)


@pytest.mark.django_db
def test_strict_relevance_gate_abstains(knowledge_base):
    store = FakeStore({knowledge_base.pk: [match("weak", "unrelated", 1.2)]})

    result = retrieve(
        knowledge_base,
        "expense deadline",
        "strict",
        embedding_provider=FakeEmbeddingProvider(),
        vector_store=store,
    )

    assert result.evidence_sufficient is False
    assert result.generation_skipped is True
    assert result.retained == []


@pytest.mark.django_db
def test_strict_retains_diverse_evidence(knowledge_base):
    store = FakeStore(
        {
            knowledge_base.pk: [
                match("one", "expense deadline", 0.05),
                match("two", "expense receipt deadline", 0.08),
                match("three", "leave entitlement", 0.2),
            ],
        },
    )

    result = retrieve(
        knowledge_base,
        "expense deadline",
        "strict",
        embedding_provider=FakeEmbeddingProvider(),
        vector_store=store,
    )

    assert result.evidence_sufficient is True
    assert len(result.retained) == 3
    assert result.as_metadata(knowledge_base)["embedding_dimensions"] == 768
    assert "_embedding" not in str(result.as_metadata(knowledge_base))


@pytest.mark.django_db
def test_authority_tie_break_prefers_later_higher_authority_document(knowledge_base):
    old = match("old", "The old expense deadline is 45 days.", 0.20)
    current = match("current", "The current expense deadline is 30 days.", 0.22)
    old.metadata.update({"authority_rank": 10, "effective_date": "2025-01-01"})
    current.metadata.update({"authority_rank": 50, "effective_date": "2026-01-15"})
    store = FakeStore({knowledge_base.pk: [old, current]})

    result = retrieve(
        knowledge_base,
        "current expense deadline",
        "balanced",
        embedding_provider=FakeEmbeddingProvider(),
        vector_store=store,
    )

    assert result.retained[0].chunk_id == "current"


def test_fake_embedding_contract_is_deterministic():
    provider = FakeEmbeddingProvider()
    assert provider.embed_query("expense") == provider.embed_query("expense")
    assert len(provider.embed_query("expense")) == 768
    with pytest.raises(EmbeddingError):
        raise EmbeddingError("test contract error")


@pytest.mark.django_db
def test_starter_questions_are_generated_from_inventory_and_cached(knowledge_base):
    provider = FakeStructuredProvider(
        {"questions": ["What is MacroSoft?", "What is MacroSoft?", "", "x" * 181]}
    )

    questions = generate_starter_questions(knowledge_base, provider=provider)

    assert questions == ["What is MacroSoft?"]
    assert provider.request.model == "gemini-3.5-flash-lite"
    assert "MacroSoft Vietnam" in provider.request.prompt
    assert "other knowledge base" not in provider.request.prompt
    assert knowledge_base.generated_starter_questions == ["What is MacroSoft?"]
    assert knowledge_base.starter_questions_generated_at is not None


def test_gemini_embedding_provider_batches_content_objects():
    client = FakeEmbeddingClient()
    provider = GeminiEmbeddingProvider(api_key="test-only", client=client)

    vectors = provider.embed_documents(["first chunk", "second chunk"])

    assert len(vectors) == 2
    assert all(len(vector) == 768 for vector in vectors)
    assert [item.parts[0].text for item in client.models.contents] == [
        "first chunk",
        "second chunk",
    ]
