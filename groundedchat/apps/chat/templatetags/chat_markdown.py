"""Safe, intentionally small Markdown rendering for assistant responses."""

from __future__ import annotations

import re

import bleach
import markdown
from django import template
from django.utils.safestring import mark_safe

register = template.Library()

ALLOWED_TAGS = {
    "a",
    "blockquote",
    "br",
    "code",
    "del",
    "em",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "hr",
    "li",
    "ol",
    "p",
    "pre",
    "strong",
    "table",
    "tbody",
    "td",
    "th",
    "thead",
    "tr",
    "ul",
}
ALLOWED_ATTRIBUTES = {"a": {"href", "title"}}
ALLOWED_PROTOCOLS = {"http", "https", "mailto"}


@register.filter
def markdown_safe(value: str) -> str:
    """Render Markdown while removing arbitrary HTML and unsafe links."""
    rendered = markdown.markdown(
        value or "",
        extensions=("extra", "sane_lists", "nl2br"),
        output_format="html",
    )
    cleaned = bleach.clean(
        rendered,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols=ALLOWED_PROTOCOLS,
        strip=True,
    )
    return mark_safe(cleaned)


@register.filter
def evidence_preview(value: str) -> str:
    """Make raw document chunks readable in compact evidence cards."""
    text = str(value or "")
    text = re.sub(r"#{1,6}\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


@register.filter
def format_timestamp(value: object) -> str:
    """Render audio evidence timestamps as a compact player-friendly clock."""
    try:
        total_seconds = max(0, int(float(value or 0)))
    except TypeError, ValueError:
        return "00:00"
    minutes, seconds = divmod(total_seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes:02d}:{seconds:02d}"


@register.filter
def timestamp_range(start: object, end: object) -> str:
    """Render a start/end range without exposing raw floating-point seconds."""
    return f"{format_timestamp(start)}–{format_timestamp(end)}"
