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
