"""Deterministic, network-free embeddings and sample-corpus search.

Shared by browser fake mode (`GROUNDEDCHAT_FAKE_PROVIDER=true`) and the
`evaluate_grounding --provider=fake` fixtures. Sample documents are split with
the production chunker; scores are lexical overlap, so they are explainable.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Iterator
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.conf import settings

from .vector_store import VectorMatch

DIMENSIONS = 768
TOKEN_PATTERN = re.compile(r"[\wÀ-ỹ]+")
# Words the browser fixtures use to steer fake generation; never evidence.
CONTROL_TOKENS = frozenset(
    {
        "balanced",
        "contamination",
        "failure",
        "hybrid",
        "partial",
        "prices",
        "repair",
        "strict",
        "version",
    }
)


def tokens(text: str) -> set[str]:
    return set(TOKEN_PATTERN.findall(text.lower()))


def hashed_vector(text: str) -> list[float]:
    """A bag-of-words vector: each distinct token hashes into one dimension."""
    vector = [0.0] * DIMENSIONS
    for token in tokens(text):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        vector[int.from_bytes(digest[:4], "big") % DIMENSIONS] += 1.0
    return vector


def cosine(left: list[float], right: list[float]) -> float:
    numerator = sum(a * b for a, b in zip(left, right, strict=False))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    return numerator / (left_norm * right_norm) if left_norm and right_norm else 0.0


class FakeQueryVector(list):
    """A query vector that still remembers its text for lexical scoring."""

    def __init__(self, values: list[float], text: str) -> None:
        super().__init__(values)
        self.text = text


class FakeEmbeddingProvider:
    def embed_query(self, text: str) -> list[float]:
        return FakeQueryVector(hashed_vector(text), text)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


@dataclass(frozen=True)
class SampleChunk:
    ordinal: int
    filename: str
    chunk_index: int
    text: str
    tokens: frozenset[str]
    vector: tuple[float, ...]
    metadata: dict[str, object]


def sample_root() -> Path:
    return Path(settings.BASE_DIR) / "samples" / "knowledge"


@lru_cache(maxsize=16)
def load_sample_base(base_dir: Path) -> tuple[SampleChunk, ...]:
    """Read and chunk one tracked sample knowledge base once per process."""
    from .chunking import chunk_pages
    from .extraction import ExtractedPage, normalize_text

    manifest = json.loads((base_dir / "manifest.json").read_text(encoding="utf-8"))
    chunks = []
    for ordinal, item in enumerate(manifest.get("documents", []), start=1):
        filename = str(item["filename"])
        if item.get("transcript_filename"):
            payload = json.loads(
                (base_dir / item["transcript_filename"]).read_text(encoding="utf-8")
            )
            text = " ".join(segment["text"] for segment in payload["segments"])
        else:
            text_path = base_dir / str(item.get("text_filename", filename))
            text = normalize_text(text_path.read_text(encoding="utf-8"))
        extra = {
            key: value
            for key, value in item.items()
            if key not in {"filename", "title", "text_filename", "transcript_filename"}
        }
        for chunk in chunk_pages([ExtractedPage(text)]):
            chunks.append(
                SampleChunk(
                    ordinal=ordinal,
                    filename=filename,
                    chunk_index=chunk.chunk_index,
                    text=chunk.text,
                    tokens=frozenset(tokens(chunk.text)),
                    vector=tuple(hashed_vector(chunk.text)),
                    metadata={
                        "document_id": str(ordinal),
                        "document_title": str(item["title"]),
                        "original_filename": filename,
                        "section_title": chunk.section_title,
                        "chunk_index": chunk.chunk_index,
                        "knowledge_base_slug": base_dir.name,
                        **extra,
                    },
                )
            )
    return tuple(chunks)


def iter_sample_bases(root: Path | None = None) -> Iterator[Path]:
    for base_dir in sorted((root or sample_root()).iterdir()):
        if base_dir.is_dir() and (base_dir / "manifest.json").exists():
            yield base_dir


class SampleCorpusStore:
    """Search tracked samples without Chroma or network access.

    Browser mode scores lexical overlap after removing fixture control words and
    links results to real SQLite document IDs so graph provenance lines up.
    Evaluation mode (`link_documents=False`) also blends hashed-vector cosine.
    """

    def __init__(
        self,
        root: Path | None = None,
        *,
        link_documents: bool = True,
        ignored_tokens: frozenset[str] = CONTROL_TOKENS,
    ) -> None:
        self.root = root or sample_root()
        self.link_documents = link_documents
        self.ignored_tokens = ignored_tokens

    def search(self, knowledge_base, query_embedding, limit) -> list[VectorMatch]:
        base_dir = self.root / knowledge_base.slug
        if not (base_dir / "manifest.json").exists():
            return []
        query_text = getattr(query_embedding, "text", "")
        query_tokens = tokens(query_text) - self.ignored_tokens
        document_ids = self._document_ids(knowledge_base)
        matches: list[VectorMatch] = []
        for chunk in load_sample_base(base_dir):
            overlap = (
                len(query_tokens & chunk.tokens) / len(query_tokens)
                if query_tokens
                else 0.0
            )
            similarity = overlap
            if not self.link_documents:
                similarity = max(overlap, cosine(query_embedding, chunk.vector))
            metadata = dict(chunk.metadata)
            if chunk.filename in document_ids:
                metadata["document_id"] = str(document_ids[chunk.filename])
            matches.append(
                VectorMatch(
                    chunk_id=f"{knowledge_base.slug}:{chunk.ordinal}:{chunk.chunk_index}",
                    text=chunk.text,
                    metadata=metadata,
                    distance=max(0.0, 1.0 - similarity),
                    embedding=list(chunk.vector),
                )
            )
        return sorted(matches, key=lambda item: item.distance)[:limit]

    def _document_ids(self, knowledge_base) -> dict[str, int]:
        if not self.link_documents or not hasattr(knowledge_base, "documents"):
            return {}
        return dict(
            knowledge_base.documents.filter(status="ready").values_list(
                "original_name", "pk"
            )
        )
