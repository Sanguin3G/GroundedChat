"""Quota-free test doubles shared by every app's test suite.

Nothing here calls Gemini or touches Chroma; fixtures live in the root
`conftest.py`.
"""

from __future__ import annotations

import io
import wave

from django.core.files.uploadedfile import SimpleUploadedFile

from groundedchat.apps.chat.providers import GenerationRequest, GenerationResult
from groundedchat.apps.knowledge.services.vector_store import VectorMatch

UNIT_VECTOR = [1.0] + [0.0] * 767


def generation_result(content: str = "A safe answer.", **fields) -> GenerationResult:
    fields.setdefault("provider", "fake")
    fields.setdefault("model", "gemini-3.5-flash-lite")
    fields.setdefault("thinking_level", "low")
    return GenerationResult(content=content, **fields)


def grounded_result(
    content: str = "The deadline is 30 days. [E1]",
    *,
    status: str = "supported",
    citations: tuple[str, ...] = ("E1",),
    **grounding,
) -> GenerationResult:
    return generation_result(
        content, grounding={"status": status, "citations": list(citations), **grounding}
    )


class FakeGenerationProvider:
    """Returns queued results in order (the last one repeats); raises exceptions."""

    def __init__(self, *results: GenerationResult | Exception) -> None:
        self.results = list(results) or [
            generation_result(
                "A **safe** answer with a [link](https://example.com).",
                thought_summary="I checked the request and selected a concise answer.",
                latency_ms=42,
                usage={"input_tokens": 12, "output_tokens": 8},
            )
        ]
        self.requests: list[GenerationRequest] = []

    @property
    def request(self) -> GenerationRequest | None:
        return self.requests[-1] if self.requests else None

    @property
    def calls(self) -> int:
        return len(self.requests)

    def generate(self, request: GenerationRequest) -> GenerationResult:
        self.requests.append(request)
        result = self.results[min(len(self.requests), len(self.results)) - 1]
        if isinstance(result, Exception):
            raise result
        return result


class FakeStructuredProvider:
    """Structured-output double for the claim verifier and Explore questions."""

    def __init__(self, *payloads: dict) -> None:
        self.payloads = list(payloads)
        self.requests: list = []

    @property
    def calls(self) -> int:
        return len(self.requests)

    def generate_structured(self, request) -> dict:
        self.requests.append(request)
        return self.payloads[min(len(self.requests), len(self.payloads)) - 1]


class FakeEmbeddings:
    """Every text embeds to the same unit vector; `forbidden` fails on any call."""

    def __init__(self, *, forbidden: bool = False) -> None:
        self.forbidden = forbidden
        self.queries: list[str] = []
        self.batches: list[list[str]] = []

    def embed_query(self, text: str) -> list[float]:
        if self.forbidden:
            raise AssertionError("This turn must not query embeddings.")
        self.queries.append(text)
        return UNIT_VECTOR

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.batches.append(texts)
        return [UNIT_VECTOR for _ in texts]


class StaticVectorStore:
    """Returns fixed matches; `by_base` maps knowledge-base pk to matches."""

    def __init__(self, *matches: VectorMatch, by_base: dict | None = None) -> None:
        self.matches = list(matches)
        self.by_base = by_base
        self.queried: list[int] = []

    def search(self, knowledge_base, _query_embedding, limit) -> list[VectorMatch]:
        self.queried.append(knowledge_base.pk)
        found = (
            self.by_base.get(knowledge_base.pk, []) if self.by_base else self.matches
        )
        return found[:limit]


def vector_match(
    text: str = "Eligible expense claims must be submitted within 30 days.",
    *,
    distance: float = 0.1,
    chunk_id: str = "kb:1:doc:1:chunk:0",
    embedding: list[float] | None = None,
    **metadata,
) -> VectorMatch:
    return VectorMatch(
        chunk_id=chunk_id,
        text=text,
        metadata={
            "document_id": "1",
            "document_title": "Expense Policy",
            "original_filename": "expense.md",
            "chunk_index": 0,
            "authority_rank": 30,
            **metadata,
        },
        distance=distance,
        embedding=embedding or UNIT_VECTOR,
    )


def png_upload(name: str = "diagram.png") -> SimpleUploadedFile:
    return SimpleUploadedFile(
        name, b"\x89PNG\r\n\x1a\ntiny-image", content_type="image/png"
    )


def pdf_upload(name: str = "notes.pdf") -> SimpleUploadedFile:
    return SimpleUploadedFile(
        name, b"%PDF-1.7\nsmall document", content_type="application/pdf"
    )


def wav_bytes(frames: int = 80) -> bytes:
    """A tiny structurally valid PCM WAV file."""
    stream = io.BytesIO()
    with wave.open(stream, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\x00\x00" * frames)
    return stream.getvalue()
