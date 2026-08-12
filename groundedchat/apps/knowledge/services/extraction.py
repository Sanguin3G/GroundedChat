"""Conservative text extraction for the Day 2 document formats."""

from __future__ import annotations

import re
from dataclasses import dataclass
from io import BytesIO

from pypdf import PdfReader


class ExtractionError(ValueError):
    """A source could not be converted into useful text."""


@dataclass(frozen=True)
class ExtractedPage:
    text: str
    page_number: int | None = None


def extract_document(data: bytes, document_type: str) -> list[ExtractedPage]:
    """Extract normalized pages while retaining PDF page identity."""
    if not data:
        raise ExtractionError("The document is empty.")

    if document_type == "pdf":
        try:
            reader = PdfReader(BytesIO(data))
            pages = [
                ExtractedPage(normalize_text(page.extract_text() or ""), index)
                for index, page in enumerate(reader.pages, start=1)
            ]
        except Exception as error:
            raise ExtractionError("The PDF could not be read.") from error
        pages = [page for page in pages if page.text]
        if not pages:
            raise ExtractionError(
                "This PDF contains little or no extractable text. OCR is not supported in Day 2.",
            )
        return pages

    if document_type in {"txt", "md"}:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise ExtractionError("Text documents must be UTF-8 encoded.") from error
        text = normalize_text(text)
        if not text:
            raise ExtractionError("The document contains no usable text.")
        return [ExtractedPage(text)]

    raise ExtractionError("Only PDF, TXT, and Markdown documents are supported.")


def normalize_text(text: str) -> str:
    """Normalize whitespace without destroying paragraph or heading boundaries."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    normalized: list[str] = []
    blank_count = 0
    for line in lines:
        line = re.sub(r"[ \t]+", " ", line).strip()
        if not line:
            blank_count += 1
            if blank_count <= 1:
                normalized.append("")
            continue
        blank_count = 0
        normalized.append(line)
    return "\n".join(normalized).strip()
