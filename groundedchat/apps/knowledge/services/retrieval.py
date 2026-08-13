"""Inspectable Balanced, Strict, and Hybrid retrieval."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from django.conf import settings

from .embeddings import EmbeddingProvider, GeminiEmbeddingProvider
from .vector_store import ChromaKnowledgeStore, VectorMatch

BALANCED_MODE = "balanced"
STRICT_MODE = "strict"
HYBRID_MODE = "hybrid"
GROUNDING_MODES = (BALANCED_MODE, STRICT_MODE, HYBRID_MODE)


@dataclass(frozen=True)
class RetrievedEvidence:
    evidence_id: str
    chunk_id: str
    text: str
    title: str
    original_filename: str
    page_number: int | None
    section_title: str
    distance: float
    similarity: float
    metadata: dict[str, Any]

    @property
    def is_overview(self) -> bool:
        return bool(self.metadata.get("is_overview"))

    def as_metadata(self) -> dict[str, object]:
        safe_metadata = {
            key: value
            for key, value in self.metadata.items()
            if not key.startswith("_")
        }
        return {
            "evidence_id": self.evidence_id,
            "chunk_id": self.chunk_id,
            "title": self.title,
            "original_filename": self.original_filename,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "distance": round(self.distance, 4),
            "similarity": round(self.similarity, 4),
            "is_overview": self.is_overview,
            "source_kind": safe_metadata.get("source_kind", ""),
            "start_seconds": safe_metadata.get("start_seconds"),
            "end_seconds": safe_metadata.get("end_seconds"),
            "speaker": safe_metadata.get("speaker", ""),
            "source_url": safe_metadata.get("source_url", ""),
            "excerpt": self.text[:420],
            "full_text": self.text,
            "metadata": safe_metadata,
        }


@dataclass(frozen=True)
class RetrievalResult:
    query: str
    mode: str
    candidate_count: int
    retained: list[RetrievedEvidence]
    candidates: list[dict[str, object]]
    generation_skipped: bool
    threshold: float | None
    best_similarity: float | None
    gate_reason: str
    embedding_model: str
    embedding_dimensions: int
    distance_metric: str = "cosine"

    @property
    def evidence_sufficient(self) -> bool:
        """Compatibility name for older persisted/template consumers."""
        return bool(self.retained)

    def as_metadata(self, knowledge_base) -> dict[str, object]:
        return {
            "knowledge_base_id": knowledge_base.pk,
            "knowledge_base": knowledge_base.name,
            "knowledge_base_slug": knowledge_base.slug,
            "mode": self.mode,
            "strategy": self.mode,
            "query": self.query,
            "candidate_count": self.candidate_count,
            "retained_count": len(self.retained),
            "evidence_sufficient": self.evidence_sufficient,
            "generation_skipped": self.generation_skipped,
            "threshold": self.threshold,
            "best_similarity": self.best_similarity,
            "gate_reason": self.gate_reason,
            "embedding_model": self.embedding_model,
            "embedding_dimensions": self.embedding_dimensions,
            "distance_metric": self.distance_metric,
            "candidates": self.candidates,
            "retained": [item.as_metadata() for item in self.retained],
        }


def retrieve(
    knowledge_base,
    query: str,
    mode: str,
    *,
    embedding_provider: EmbeddingProvider | None = None,
    vector_store: ChromaKnowledgeStore | None = None,
) -> RetrievalResult:
    """Retrieve only from the selected base using the requested mode."""
    if mode not in GROUNDING_MODES:
        raise ValueError(f"Unsupported grounding mode: {mode}")

    embedder = embedding_provider or GeminiEmbeddingProvider()
    store = vector_store or ChromaKnowledgeStore()
    candidate_k, retained_k, threshold = _mode_configuration(mode)
    query_embedding = embedder.embed_query(query)
    matches = store.search(knowledge_base, query_embedding, candidate_k)
    candidates = [_evidence(match, index + 1) for index, match in enumerate(matches)]
    best_similarity = max((item.similarity for item in candidates), default=None)

    if not candidates:
        return _result(
            query,
            mode,
            candidates,
            [],
            True,
            threshold,
            best_similarity,
            "no_candidates",
        )

    if not _passes_gate(candidates, mode, threshold):
        return _result(
            query,
            mode,
            candidates,
            [],
            True,
            threshold,
            best_similarity,
            "below_relevance_gate",
        )

    retained = _mmr_select(candidates, retained_k, mode)
    retained = [
        RetrievedEvidence(
            evidence_id=f"E{index}",
            chunk_id=item.chunk_id,
            text=item.text,
            title=item.title,
            original_filename=item.original_filename,
            page_number=item.page_number,
            section_title=item.section_title,
            distance=item.distance,
            similarity=item.similarity,
            metadata=item.metadata,
        )
        for index, item in enumerate(retained, start=1)
    ]
    return _result(
        query,
        mode,
        candidates,
        retained,
        False,
        threshold,
        best_similarity,
        "evidence_retained",
    )


def _mode_configuration(mode: str) -> tuple[int, int, float]:
    if mode == STRICT_MODE:
        return (
            settings.RAG_STRICT_CANDIDATE_K,
            settings.RAG_STRICT_RETAINED_K,
            settings.RAG_STRICT_RELEVANCE_THRESHOLD,
        )
    return (
        settings.RAG_BALANCED_CANDIDATE_K,
        settings.RAG_BALANCED_RETAINED_K,
        settings.RAG_BALANCED_RELEVANCE_THRESHOLD,
    )


def _passes_gate(
    candidates: list[RetrievedEvidence], mode: str, threshold: float
) -> bool:
    similarities = sorted((item.similarity for item in candidates), reverse=True)
    if not similarities:
        return False
    if similarities[0] >= threshold:
        return True

    # Several coherent moderate matches are useful for broad synthesis. Strict
    # remains more conservative while still allowing collective evidence.
    if mode == STRICT_MODE:
        return (
            len(similarities) >= 2
            and similarities[0] >= 0.60
            and (sum(similarities[:2]) / 2 >= threshold * 0.94)
        )
    return len([score for score in similarities if score >= threshold * 0.78]) >= 2


def _result(
    query,
    mode,
    candidates,
    retained,
    skipped,
    threshold,
    best,
    gate_reason,
):
    return RetrievalResult(
        query=query,
        mode=mode,
        candidate_count=len(candidates),
        retained=retained,
        candidates=[item.as_metadata() for item in candidates],
        generation_skipped=skipped,
        threshold=threshold,
        best_similarity=best,
        gate_reason=gate_reason,
        embedding_model=settings.GROUNDING_EMBEDDING_MODEL,
        embedding_dimensions=settings.GROUNDING_EMBEDDING_DIMENSIONS,
    )


def _evidence(match: VectorMatch, ordinal: int) -> RetrievedEvidence:
    metadata = dict(match.metadata)
    page = metadata.get("page_number")
    return RetrievedEvidence(
        evidence_id=f"C{ordinal}",
        chunk_id=match.chunk_id,
        text=match.text,
        title=str(metadata.get("document_title", "Untitled document")),
        original_filename=str(metadata.get("original_filename", "")),
        page_number=int(page) if page is not None else None,
        section_title=str(metadata.get("section_title", "")),
        distance=match.distance,
        similarity=1.0 - match.distance,
        metadata=metadata | {"_embedding": match.embedding},
    )


def _mmr_select(
    candidates: list[RetrievedEvidence], limit: int, mode: str
) -> list[RetrievedEvidence]:
    selected: list[RetrievedEvidence] = []
    remaining = list(candidates)
    while remaining and len(selected) < limit:
        if not selected:
            chosen = max(remaining, key=lambda item: _rank_key(item, candidates, mode))
        else:
            chosen = max(
                remaining,
                key=lambda item: (
                    0.72 * item.similarity
                    - 0.28 * max(_cosine(item, prior) for prior in selected)
                ),
            )
        selected.append(chosen)
        remaining.remove(chosen)
    return selected


def _rank_key(item: RetrievedEvidence, candidates: list[RetrievedEvidence], mode: str):
    authority = int(item.metadata.get("authority_rank", 0) or 0)
    effective = str(item.metadata.get("effective_date", ""))
    best_similarity = max(candidate.similarity for candidate in candidates)
    authority_tie_break = authority if best_similarity - item.similarity <= 0.08 else 0
    overview_bonus = 0.0
    if mode in {BALANCED_MODE, HYBRID_MODE} and item.is_overview:
        if best_similarity - item.similarity <= 0.08:
            overview_bonus = 0.03
    return (authority_tie_break, effective, item.similarity + overview_bonus)


def _cosine(left: RetrievedEvidence, right: RetrievedEvidence) -> float:
    a = left.metadata.get("_embedding", [])
    b = right.metadata.get("_embedding", [])
    if not a or not b:
        return 0.0
    numerator = sum(x * y for x, y in zip(a, b, strict=False))
    left_norm = math.sqrt(sum(x * x for x in a))
    right_norm = math.sqrt(sum(y * y for y in b))
    if not left_norm or not right_norm:
        return 0.0
    return numerator / (left_norm * right_norm)
