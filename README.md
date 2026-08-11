# GroundedChat

GroundedChat is a small educational Django application for learning and
demonstrating Retrieval-Augmented Generation, source-grounded answers,
hallucination reduction, multimodal Gemini interaction, optional web
grounding, and a later GraphRAG comparison.

## Goal

Build an understandable server-driven application that compares plain LLM
answers with retrieved, source-backed answers and measures when evidence is
insufficient. The project is intentionally limited to four focused days.

## Current status

Day 0.5 foundation is implemented. Gemini and Embedding 2 configuration plus a
safe opt-in smoke utility are ready. Product chat, persistence models,
attachments, document ingestion, retrieval, citations, and hallucination
controls are not implemented yet. See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Stack

- Python 3.14, uv, and Django
- Django Templates, HTMX, Alpine.js, and Tailwind CSS
- SQLite for normal application data
- Chroma for future local vector persistence
- LangChain as explicit future RAG plumbing
- Google GenAI SDK for future Gemini generation and embeddings

## Architecture summary

The current foundation is Browser -> Django Templates -> Django -> SQLite,
with HTMX, Alpine.js, and Tailwind ready for server-driven UI work. Planned
AI flows distinguish Gemini generation, optional Google Search grounding,
direct ad-hoc attachments, and reusable Chroma-backed knowledge retrieval.
See [docs/architecture.md](docs/architecture.md).

## Quick start

On Windows or in PyCharm's terminal:

```text
uv sync
npm install
copy .env.example .env
uv run python manage.py migrate
npm run build
uv run python manage.py runserver
```

Open <http://127.0.0.1:8000/>.

## Environment variables

Copy `.env.example` to `.env`. Keep `GEMINI_API_KEY` only in that local,
ignored file. The Django project boots without it. Rotate any key that has
been exposed in screenshots, terminals, logs, or chat attachments before
using it again.

The default development model is `gemini-3.5-flash-lite`; the protected demo
model is `gemini-3.6-flash`. Embeddings are fixed to `gemini-embedding-2` at
768 dimensions. Search grounding defaults to off.

## Development commands

```text
uv run python manage.py check
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm run build
```

Provider configuration smoke checks are opt-in and never run in pytest:

```text
uv run python scripts/smoke_gemini.py
uv run python scripts/smoke_gemini.py --search
```

The first command makes at most one Flash-Lite generation request and one
Embedding 2 request. The second makes at most one Search grounding request.
Neither command uses the 3.6 model. See [docs/development.md](docs/development.md).

## Provider choices

Flash-Lite is for development and repeated tests. Flash 3.6 is reserved for
selected quality checks and demos. Embedding model and dimensions are index
invariants, not casual generation-model choices. Google Search is optional,
user-controlled later, and off for controlled RAG evaluation. Codex/ChatGPT
authentication is a deferred backup-provider experiment, not an application
dependency.

## Roadmap

Day 1: explicit Gemini chat and persistence. Day 2: knowledge upload and
Chroma RAG. Day 3: grounding gates, verification, and evaluation. Day 4:
polish, optional web-grounded examples, and GraphRAG analysis.

## Documentation

- [Project status](docs/PROJECT_STATUS.md)
- [Architecture](docs/architecture.md)
- [Scope](docs/scope.md)
- [Development](docs/development.md)

## Data and privacy

Use only public, synthetic, or personally owned test material with external
LLM APIs. Do not use confidential, regulated, or sensitive data. Local SQLite
and future Chroma files are development data, not a production privacy
boundary. Never commit API keys or other credentials.
