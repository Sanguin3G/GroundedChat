"""Embedding provider boundary with an explicit 768-dimensional contract."""

from __future__ import annotations

import os
from typing import Protocol

from django.conf import settings
from google import genai
from google.genai import types


class EmbeddingError(ValueError):
    """An embedding request failed or violated the index contract."""


class EmbeddingProvider(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Embed a modest batch of source chunks."""

    def embed_query(self, text: str) -> list[float]:
        """Embed one retrieval question."""


def get_embedding_provider() -> EmbeddingProvider:
    """Gemini embeddings, or deterministic hashed vectors in fake-provider mode."""
    from groundedchat.apps.chat.providers import fake_providers_enabled

    if fake_providers_enabled():
        from .fake_runtime import FakeEmbeddingProvider

        return FakeEmbeddingProvider()
    return GeminiEmbeddingProvider()


class GeminiEmbeddingProvider:
    """Direct adapter around google-genai's embedding endpoint."""

    def __init__(
        self,
        api_key: str | None = None,
        client: genai.Client | None = None,
        model: str | None = None,
        dimensions: int | None = None,
    ) -> None:
        self.api_key = (
            api_key if api_key is not None else os.getenv("GEMINI_API_KEY", "")
        ).strip()
        self.model = model or settings.GROUNDING_EMBEDDING_MODEL
        self.dimensions = dimensions or settings.GROUNDING_EMBEDDING_DIMENSIONS
        self._client = client

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "RETRIEVAL_DOCUMENT")

    def embed_query(self, text: str) -> list[float]:
        values = self._embed([text], "RETRIEVAL_QUERY")
        return values[0]

    def _embed(self, texts: list[str], task_type: str) -> list[list[float]]:
        if not texts:
            return []
        if not self.api_key and self._client is None:
            raise EmbeddingError(
                "Gemini is not configured for knowledge embeddings. Add GEMINI_API_KEY locally.",
            )
        try:
            response = self._get_client().models.embed_content(
                model=self.model,
                contents=[
                    types.Content(parts=[types.Part(text=text)]) for text in texts
                ],
                config=types.EmbedContentConfig(
                    taskType=task_type,
                    outputDimensionality=self.dimensions,
                ),
            )
        except Exception as error:
            raise EmbeddingError(
                "Gemini could not create the knowledge embeddings.",
            ) from error

        embeddings = getattr(response, "embeddings", None) or []
        values = [list(item.values or []) for item in embeddings]
        if len(values) != len(texts) or any(
            len(vector) != self.dimensions for vector in values
        ):
            raise EmbeddingError(
                f"Embedding contract failed: expected {self.dimensions} dimensions.",
            )
        return values

    def _get_client(self) -> genai.Client:
        if self._client is None:
            self._client = genai.Client(api_key=self.api_key)
        return self._client
