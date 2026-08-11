# GroundedChat project guidance

## Project

GroundedChat is a small educational Django project focused on:

- RAG and grounded generation;
- hallucination reduction and citations;
- multimodal Gemini interaction;
- optional Google Search grounding;
- GraphRAG exploration as bonus work.

## Required reading

Before substantial work, read:

- `docs/PROJECT_STATUS.md`
- `docs/architecture.md`
- `docs/scope.md`
- `docs/development.md`

Planned technology is not necessarily implemented. `PROJECT_STATUS.md`
determines actual implementation state.

## Stable stack

- Python 3.14 and uv
- Django and Django Templates
- HTMX, Alpine.js, and Tailwind
- SQLite for relational application data
- Chroma for vectorized knowledge
- LangChain as explicit RAG plumbing
- Gemini Developer API

Node.js is frontend build tooling only; there is no Node backend.

## Provider rules

- Primary provider: Gemini Developer API.
- Development/default model: `gemini-3.5-flash-lite`.
- Selected demo model: `gemini-3.6-flash`.
- Embeddings: `gemini-embedding-2` at 768 dimensions.
- Search grounding: optional, explicit, and off for RAG evaluation.
- Codex/ChatGPT authentication: deferred backup-provider experiment.

Keep `GEMINI_API_KEY` server-side in local `.env`; never print, commit, or
place it in browser code. Rotate credentials exposed in screenshots, logs, or
chat attachments. Do not inspect or copy Codex tokens.

## Frontend rule

- HTML-returning server interaction -> HTMX
- small local browser state -> Alpine
- structured client-side JSON need -> Ky
- avoid raw `fetch` when Ky is appropriate
- do not add Ky until a real use case exists
- no SPA framework

## Data ownership

- SQLite stores normal application state.
- Chroma stores future vectorized knowledge chunks and embeddings.
- Uploads are untrusted and must be validated before future serving/processing.
- Use public, synthetic, or personally owned homework material only.

## AI/RAG rule

Keep the educational flow visible:

`chunk -> embed -> retrieve -> ground -> generate -> verify -> cite`

LangChain may provide plumbing, but it must not hide the important behavior.
Ad-hoc attachments and knowledge-base ingestion are different flows. RAG
grounding and Google Search grounding are different source types.

## Change discipline

- Inspect before changing.
- Preserve unrelated work.
- Do not use destructive Git commands.
- Do not commit or push automatically.
- Minimize dependencies.
- Do not claim tests passed unless run.

Prefer boring, explicit Django. Keep views thin and introduce service seams
only when a real responsibility or provider boundary exists.

## Scope discipline

Do not add authentication, PostgreSQL, pgvector, Redis, Celery, Docker,
WebSockets, REST frameworks, extra LLM providers, LangGraph, GraphRAG,
scraping, production deployment, MCP, agents, or observability platforms
unless explicitly requested.

## Verification

Use the commands that apply:

```text
uv sync
uv run python manage.py check
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm install
npm run build
uv run python scripts/smoke_gemini.py
```

Provider smoke tests are never part of pytest or CI and must not expose keys.

## Documentation discipline

After a verified milestone, update `docs/PROJECT_STATUS.md`. Update
`architecture.md` only when architecture changes and `scope.md` only when
scope changes. Keep this file stable: no current day numbers, volatile quota
values, test counts, transient bugs, or temporary TODO lists.
