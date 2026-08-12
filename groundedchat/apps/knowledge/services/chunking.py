"""Small, inspectable text chunking helpers."""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from .extraction import ExtractedPage


@dataclass(frozen=True)
class ChunkRecord:
    text: str
    chunk_index: int
    page_number: int | None
    section_title: str
    start_index: int


def chunk_pages(pages: list[ExtractedPage]) -> list[ChunkRecord]:
    """Split each extracted page/document independently to preserve provenance."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.RAG_CHUNK_SIZE,
        chunk_overlap=settings.RAG_CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks: list[ChunkRecord] = []
    for page in pages:
        section_title = _section_title(page.text)
        cursor = 0
        for part in splitter.split_text(page.text):
            start_index = page.text.find(part, cursor)
            if start_index < 0:
                start_index = cursor
            chunks.append(
                ChunkRecord(
                    text=part,
                    chunk_index=len(chunks),
                    page_number=page.page_number,
                    section_title=section_title,
                    start_index=start_index,
                ),
            )
            cursor = start_index + max(1, len(part) - settings.RAG_CHUNK_OVERLAP)
    return chunks


def _section_title(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("#"):
            return line.lstrip("# ").strip()[:180]
    return ""
