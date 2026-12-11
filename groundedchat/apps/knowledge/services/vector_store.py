"""The small Chroma boundary used by knowledge indexing and retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import chromadb
from django.conf import settings


class VectorIndexContractError(ValueError):
    """A persisted collection does not match the active embedding contract."""


@dataclass(frozen=True)
class VectorMatch:
    chunk_id: str
    text: str
    metadata: dict[str, Any]
    distance: float
    embedding: list[float]


def get_search_store():
    """Chroma, or the tracked sample corpus in fake-provider (browser) mode."""
    from groundedchat.apps.chat.providers import fake_providers_enabled

    if fake_providers_enabled():
        from .fake_runtime import SampleCorpusStore

        return SampleCorpusStore()
    return ChromaKnowledgeStore()


class ChromaKnowledgeStore:
    """One persistent Chroma collection per KnowledgeBase."""

    distance_metric = "cosine"
    schema_version = "day2-v1"

    def __init__(self, persist_directory: str | Path | None = None) -> None:
        path = Path(persist_directory or settings.CHROMA_PERSIST_DIRECTORY)
        path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(path))

    def collection_for(self, knowledge_base) -> Any:
        expected = self.expected_metadata(knowledge_base)
        collection = self.client.get_or_create_collection(
            name=knowledge_base.collection_name
            or f"groundedchat-kb-{knowledge_base.pk}",
            configuration={"hnsw": {"space": self.distance_metric}},
            metadata=expected,
        )
        existing = collection.metadata or {}
        for key, value in expected.items():
            if existing.get(key) != value:
                raise VectorIndexContractError(
                    "The knowledge index contract changed. Re-index this knowledge base.",
                )
        return collection

    @staticmethod
    def expected_metadata(knowledge_base) -> dict[str, Any]:
        return {
            "knowledge_base_id": str(knowledge_base.pk),
            "knowledge_base_slug": knowledge_base.slug,
            "embedding_model": settings.GROUNDING_EMBEDDING_MODEL,
            "embedding_dimension": settings.GROUNDING_EMBEDDING_DIMENSIONS,
            "distance_metric": "cosine",
            "schema_version": "day2-v1",
        }

    def add_chunks(
        self,
        knowledge_base,
        ids: list[str],
        texts: list[str],
        metadatas: list[dict[str, Any]],
        embeddings: list[list[float]],
    ) -> None:
        collection = self.collection_for(knowledge_base)
        collection.add(
            ids=ids,
            documents=texts,
            metadatas=metadatas,
            embeddings=embeddings,
        )

    def delete_document(self, knowledge_base, document_id: int) -> None:
        collection = self.collection_for(knowledge_base)
        if collection.count():
            collection.delete(where={"document_id": str(document_id)})

    def search(
        self, knowledge_base, query_embedding: list[float], limit: int
    ) -> list[VectorMatch]:
        collection = self.collection_for(knowledge_base)
        if not collection.count():
            return []
        result = collection.query(
            query_embeddings=[query_embedding],
            n_results=limit,
            include=["documents", "metadatas", "distances", "embeddings"],
        )
        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        embeddings = (result.get("embeddings") or [[]])[0]
        return [
            VectorMatch(
                chunk_id=str(chunk_id),
                text=str(documents[index]),
                metadata=dict(metadatas[index] or {}),
                distance=float(distances[index]),
                embedding=(
                    list(embeddings[index]) if embeddings[index] is not None else []
                ),
            )
            for index, chunk_id in enumerate(ids)
        ]
