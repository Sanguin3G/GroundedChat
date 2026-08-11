# GroundedChat

GroundedChat is a small educational Django application for experimenting with
RAG, source-grounded answers, hallucination reduction, and a later GraphRAG
comparison. It is intentionally scoped to a four-day homework project.

## Project goal

Build an understandable server-driven chat application that can compare plain
LLM answers with retrieved, source-backed answers and measure when evidence is
insufficient.

## Current status

Project initialization is complete. Gemini chat, persistence models, document
ingestion, retrieval, citations, and hallucination controls are planned but
not implemented yet. See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Technology stack

- Python 3.14, uv, and Django
- Django Templates, HTMX, Alpine.js, and Tailwind CSS
- SQLite for ordinary application data
- Chroma for future local vector persistence
- LangChain and the Google GenAI SDK for future RAG/LLM plumbing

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

Copy `.env.example` to `.env`. The project can start without a Gemini key;
`GOOGLE_API_KEY` is only needed once Gemini functionality is implemented.
`CHROMA_PERSIST_DIRECTORY` reserves the future local vector-store location.

## Development commands

```text
uv run python manage.py check
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm run build
```

See [docs/development.md](docs/development.md) for the local workflow and
watch commands.

## Documentation

- [Project status](docs/PROJECT_STATUS.md)
- [Architecture](docs/architecture.md)
- [Scope](docs/scope.md)
- [Development](docs/development.md)

## Four-day roadmap

Day 1 is chat foundation and persistence. Day 2 adds knowledge upload and
local Chroma RAG. Day 3 focuses on grounding gates, verification, and
evaluation. Day 4 polishes the experience and studies GraphRAG as bonus work.

## Data and privacy

Use only public, synthetic, or personally owned documents with third-party LLM
APIs during this homework. Do not use confidential, regulated, or sensitive
data. SQLite and future Chroma files are local development data and are not a
production privacy boundary.
