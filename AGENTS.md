# GroundedChat project guidance

## Project

GroundedChat is a small four-day Django educational project focused on:

- RAG
- grounded generation
- hallucination reduction
- source citations
- GraphRAG exploration as a bonus

## Required reading

Before substantial changes, read:

- `docs/PROJECT_STATUS.md`
- `docs/architecture.md`
- `docs/scope.md`
- `docs/development.md`
- `README.md` when setup matters

`PROJECT_STATUS.md` is the source for implementation status. Planned
technology in the other documents is not necessarily implemented yet.

## Stable stack

- Python 3.14
- Django
- Django Templates
- HTMX
- Alpine.js
- Tailwind
- SQLite
- Chroma
- LangChain
- Gemini Developer API

Keep the server-driven architecture. Node.js is frontend build tooling only;
there is no Node backend.

## Frontend rule

- HTML-returning server interaction -> HTMX
- small local browser state -> Alpine
- JavaScript needing structured JSON/API data -> Ky
- do not use raw `fetch` when Ky is the chosen tool
- do not add Ky until a concrete use case exists
- do not add a SPA framework

## Data ownership

- SQLite stores normal relational application data.
- Chroma stores vectorized knowledge chunks and embeddings.
- Use public, synthetic, or personally owned homework files only.
- Never commit secrets or real API keys.

## AI/RAG rule

Keep RAG orchestration explicit enough to explain. LangChain may provide
infrastructure, but it must not obscure the flow:

`chunk -> embed -> retrieve -> ground -> generate -> verify -> cite`

The baseline application must not depend on GraphRAG or other deferred
platforms.

## Change discipline

- Inspect before changing.
- Preserve unrelated work.
- Do not use destructive Git commands.
- Do not commit or push automatically.
- Avoid unnecessary dependencies.
- Do not report tests as passing unless they were executed.

Prefer boring, explicit Django. Keep views thin and put future business logic
in clear, responsibility-driven application functions. Add abstractions only
when a real seam or multiple implementations exists.

## Scope discipline

Do not add authentication, PostgreSQL, pgvector, Redis, Celery, Docker,
WebSockets, REST frameworks, agent frameworks, extra LLM providers, web
scraping, production deployment, or observability platforms unless explicitly
requested.

## Verification

Run the project commands that apply to the change:

```text
uv sync
uv run python manage.py check
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm install
npm run build
```

Do not list or claim a command works without running it when verification is
required.

## Documentation maintenance

After a substantial verified milestone, update `docs/PROJECT_STATUS.md`.
Update `docs/architecture.md` only when architecture really changes. Keep
this file stable; do not put current day numbers, test counts, transient bugs,
or temporary TODOs here. Those belong in `PROJECT_STATUS.md`.
