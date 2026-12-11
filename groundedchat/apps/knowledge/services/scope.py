"""Cheap, generic semantic boundary checks for explicitly named KBs."""

from __future__ import annotations

import re
import unicodedata


def explicitly_named_other_base(question: str, selected, bases):
    normalized_question = _normalize(question)
    selected_id = getattr(selected, "pk", None)
    for base in bases:
        if getattr(base, "pk", None) == selected_id:
            continue
        aliases = _aliases(base)
        if any(
            alias and re.search(rf"\b{re.escape(alias)}\b", normalized_question)
            for alias in aliases
        ):
            return base
    return None


def _aliases(base) -> set[str]:
    name = _normalize(getattr(base, "name", ""))
    slug = _normalize(getattr(base, "slug", ""))
    common = {"vietnam", "motors", "company", "limited", "ltd", "official"}
    distinctive = [word for word in name.split() if word not in common]
    aliases = {slug} if slug else set()
    # Long single words are distinctive on their own ("macrosoft"); short ones
    # only count together ("sam di"), so "di" alone never matches.
    aliases.update(word for word in distinctive if len(word) >= 4)
    if len(distinctive) >= 2:
        aliases.add(" ".join(distinctive))
    return aliases


def _normalize(value: str) -> str:
    # NFKD does not decompose Vietnamese đ/Đ, so map it before stripping marks.
    decomposed = unicodedata.normalize(
        "NFKD", (value or "").replace("đ", "d").replace("Đ", "D")
    )
    ascii_value = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_value.lower()).split())
