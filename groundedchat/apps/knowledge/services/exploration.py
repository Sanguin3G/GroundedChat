"""Small, cached Gemini assistance for discovering a selected knowledge base."""

from __future__ import annotations

from pathlib import Path

from django.conf import settings
from django.utils import timezone

from groundedchat.apps.chat.providers import (
    StructuredGenerationProvider,
    StructuredGenerationRequest,
)
from groundedchat.apps.chat.providers.gemini import GeminiGenerationProvider

from ..models import KnowledgeBase

STARTER_QUESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {"type": "string"},
        }
    },
    "required": ["questions"],
}
STARTER_SYSTEM_INSTRUCTION = (
    "You generate concise exploration questions for a fictional/private knowledge "
    "base. Use only the supplied inventory. Do not use outside facts, live data, "
    "or real-world companies that a fictional name may resemble. Every question "
    "should be answerable from the represented material. Return JSON only."
)


def generate_starter_questions(
    knowledge_base: KnowledgeBase,
    provider: StructuredGenerationProvider | None = None,
) -> list[str]:
    """Generate and cache a bounded set of questions for one knowledge base."""
    inventory = _inventory(knowledge_base)
    request = StructuredGenerationRequest(
        prompt=(
            "Knowledge-base inventory:\n"
            f"{inventory}\n\n"
            "Generate four to six useful broad and specific starter questions. "
            "Do not ask about facts absent from the inventory."
        ),
        model=settings.GEMINI_DEFAULT_MODEL,
        schema=STARTER_QUESTION_SCHEMA,
        system_instruction=STARTER_SYSTEM_INSTRUCTION,
    )
    payload = (
        provider or GeminiGenerationProvider(api_key=settings.GEMINI_API_KEY)
    ).generate_structured(request)
    questions = clean_questions(payload.get("questions"))
    knowledge_base.generated_starter_questions = questions
    knowledge_base.starter_questions_generated_at = timezone.now()
    knowledge_base.save(
        update_fields=(
            "generated_starter_questions",
            "starter_questions_generated_at",
            "updated_at",
        )
    )
    return questions


def clean_questions(value: object) -> list[str]:
    """Normalize provider output without allowing empty/duplicate/huge labels."""
    if not isinstance(value, list):
        return []
    questions: list[str] = []
    for item in value:
        question = " ".join(str(item).split()).strip()
        if question and len(question) <= 180 and question not in questions:
            questions.append(question)
    return questions[:6]


def _inventory(knowledge_base: KnowledgeBase) -> str:
    lines = [
        f"Name: {knowledge_base.name}",
        f"Description: {knowledge_base.description or 'No description provided.'}",
        "Documents:",
    ]
    for document in knowledge_base.documents.order_by("id")[:24]:
        line = f"- {document.title} ({document.document_type}, {document.status})"
        if document.version:
            line += f", version {document.version}"
        if document.effective_date:
            line += f", effective {document.effective_date}"
        lines.append(line)
        if document.is_overview and document.file:
            lines.append(f"  overview excerpt: {_overview_excerpt(document.file.path)}")
    return "\n".join(lines)[:9000]


def _overview_excerpt(file_path: str) -> str:
    try:
        text = Path(file_path).read_text(encoding="utf-8")
    except OSError:
        return "(overview text unavailable)"
    except UnicodeDecodeError:
        return "(overview text unavailable)"
    return " ".join(text.split())[:700]
