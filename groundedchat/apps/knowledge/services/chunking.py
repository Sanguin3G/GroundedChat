"""Small, inspectable text chunking helpers."""

from __future__ import annotations

import re
from dataclasses import dataclass

from django.conf import settings
from langchain_text_splitters import RecursiveCharacterTextSplitter

from .extraction import ExtractedPage

HEADING = re.compile(r"^#{1,6}\s+(.+?)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class ChunkRecord:
    text: str
    chunk_index: int
    page_number: int | None
    section_title: str


def chunk_pages(pages: list[ExtractedPage]) -> list[ChunkRecord]:
    """Split each page independently; label every chunk with its nearest heading."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.RAG_CHUNK_SIZE,
        chunk_overlap=settings.RAG_CHUNK_OVERLAP,
        separators=["\n## ", "\n### ", "\n\n", "\n", ". ", " ", ""],
        keep_separator="start",
    )
    chunks: list[ChunkRecord] = []
    for page in pages:
        headings = [
            (match.start(), match.group(1)) for match in HEADING.finditer(page.text)
        ]
        cursor = 0
        for part in splitter.split_text(page.text):
            start = page.text.find(part, cursor)
            start = cursor if start < 0 else start
            chunks.append(
                ChunkRecord(
                    text=part,
                    chunk_index=len(chunks),
                    page_number=page.page_number,
                    section_title=_section_for(headings, start, part),
                ),
            )
            cursor = start + max(1, len(part) - settings.RAG_CHUNK_OVERLAP)
    return chunks


def _section_for(headings: list[tuple[int, str]], start: int, part: str) -> str:
    """The last heading before the chunk's first line of body text."""
    body = start
    for line in part.splitlines(keepends=True):
        if line.strip() and not HEADING.match(line.strip()):
            break
        body += len(line)
    title = ""
    for position, text in headings:
        if position > body:
            break
        title = text
    return title.strip()[:180]
