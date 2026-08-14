"""Deterministic local-only retrieval seam for browser verification."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from django.conf import settings

from .vector_store import VectorMatch

DIMENSIONS = 768
CONTROL_TOKENS = {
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


class FakeQueryVector(list):
    def __init__(self, values: list[float], text: str) -> None:
        super().__init__(values)
        self.text = text


class FakeEmbeddingProvider:
    def embed_query(self, text: str) -> list[float]:
        values = [0.0] * DIMENSIONS
        for token in set(re.findall(r"[\wÀ-ỹ]+", text.lower())):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            values[int.from_bytes(digest[:4], "big") % DIMENSIONS] += 1.0
        return FakeQueryVector(values, text)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


class FakeBrowserVectorStore:
    """Read tracked fictional samples without Chroma or network access."""

    def __init__(self) -> None:
        self.root = Path(settings.BASE_DIR) / "samples" / "knowledge"

    def search(self, knowledge_base, query_embedding, limit) -> list[VectorMatch]:
        base = self.root / knowledge_base.slug
        manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
        query_tokens = (
            set(re.findall(r"[\wÀ-ỹ]+", getattr(query_embedding, "text", "").lower()))
            - CONTROL_TOKENS
        )
        matches: list[VectorMatch] = []
        for index, item in enumerate(manifest.get("documents", []), start=1):
            filename = str(item["filename"])
            text = (base / filename).read_text(encoding="utf-8")
            document = knowledge_base.documents.filter(
                original_name=filename,
                status="ready",
            ).first()
            document_tokens = set(re.findall(r"[\wÀ-ỹ]+", text.lower()))
            overlap = (
                len(query_tokens & document_tokens) / len(query_tokens)
                if query_tokens
                else 0.0
            )
            metadata = {
                # Join fake vector seeds to the real SQLite document identity
                # so graph provenance does not depend on fixture ordering.
                "document_id": str(document.pk if document is not None else index),
                "document_title": str(item["title"]),
                "original_filename": filename,
                "page_number": None,
                "section_title": "",
                "chunk_index": 0,
                "knowledge_base_slug": knowledge_base.slug,
                **{
                    key: value
                    for key, value in item.items()
                    if key not in {"filename", "title"}
                },
            }
            matches.append(
                VectorMatch(
                    chunk_id=f"fake:{knowledge_base.slug}:{index}:0",
                    text=text,
                    metadata=metadata,
                    distance=max(0.0, 1.0 - overlap),
                    embedding=[0.0] * DIMENSIONS,
                )
            )
        return sorted(matches, key=lambda item: item.distance)[:limit]
