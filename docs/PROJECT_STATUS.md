# GroundedChat Project Status

## Last verified

2026-08-11. Verified with `uv sync`, Django check and migrations, pytest,
Ruff lint/format checks, `npm install`, `npm run build`, a live `GET /` smoke
test, and `git diff --check`.

## Current milestone

Project initialization.

## Implemented

- Django project boots on Python 3.14.
- uv dependency management with a locked environment.
- `chat` and `knowledge` Django app boundaries.
- SQLite configuration for ordinary application data.
- Tailwind CLI build pipeline.
- HTMX and Alpine.js frontend bundle.
- Minimal root initialization page.
- Chroma, LangChain, and Gemini dependencies resolve without API calls.
- `.env` loading and future Chroma path configuration.
- pytest-django and Ruff configuration.
- Project setup and architecture documentation.

## Not implemented yet

- Gemini chat
- Conversation and Message behavior
- File attachment workflow
- Document ingestion
- Chunking
- Embeddings
- Chroma indexing
- Retrieval
- RAG
- Citations
- Hallucination controls
- Evaluator
- GraphRAG

## Planned next milestone

Day 1: Gemini chat foundation, conversation persistence, an AI Studio-inspired
application shell, and basic ad-hoc file attachment support.

## Known limitations

- Local development only.
- SQLite only.
- No authentication.
- No LLM calls yet.
- No vector index yet.

## Verification

| Check | Result |
| --- | --- |
| `uv sync` | PASS |
| `uv run python manage.py check` | PASS |
| `uv run python manage.py migrate` | PASS — no migrations to apply |
| `uv run pytest` | PASS — 3 passed |
| `uv run ruff check .` | PASS |
| `uv run ruff format --check .` | PASS |
| `npm install` | PASS |
| `npm run build` | PASS |
| `GET /` via local runserver | PASS — HTTP 200 |
| `git diff --check` | PASS |
