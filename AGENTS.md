# GroundedChat project guidance

## Project

GroundedChat is a small educational Django project focused on:

- RAG and grounded generation;
- hallucination reduction and source citations;
- multimodal Gemini interaction;
- optional Search grounding;
- GraphRAG exploration as bonus work.

First-party application code lives under `groundedchat/`. Django feature apps
live under `groundedchat/apps/`. `config/` contains Django/runtime
configuration and is not a feature app.

## Required reading

Before substantial changes, read:

- `docs/PROJECT_STATUS.md`
- `docs/architecture.md`
- `docs/scope.md`
- `docs/development.md`
- `README.md` when setup or privacy context matters

`PROJECT_STATUS.md` is the source of truth for what is implemented. Planned
technology in architecture or scope documents is not necessarily available.

## Stable stack

- Python 3.14 and uv
- Django and Django Templates
- HTMX, Alpine.js, and Tailwind CSS
- SQLite for normal relational application data
- local Chroma for future vectorized knowledge
- LangChain as explicit future RAG plumbing
- Gemini Developer API through `google-genai`

Node.js is frontend build tooling only. There is no Node backend or SPA.

## Provider rules

- Gemini is the primary provider.
- `gemini-3.5-flash-lite` is the development default.
- `gemini-3.6-flash` is an explicit, conserved demo choice.
- `gemini-embedding-2` at 768 dimensions is the future index invariant.
- Google Search is optional, explicit, and off for controlled RAG evaluation.
- Codex/ChatGPT authentication is a deferred backup-provider experiment.

Keep `GEMINI_API_KEY` server-side in local `.env`. Never print, commit, or
place credentials in templates, browser code, logs, screenshots, or fixtures.
Do not inspect or copy Codex tokens.

## Django organization

Follow normal Django conventions first: `models.py`, `views.py`, `forms.py`,
`admin.py`, `urls.py`, templates, and tests. Do not create services,
providers, repositories, interfaces, or directories merely for symmetry.

Create a service module only when a workflow is substantial enough to make a
view unclear. Create provider modules only for genuine external integrations.
Do not wrap ordinary Django ORM calls in repositories or add a DI container.

## Frontend rules

- HTML-returning server interaction -> HTMX
- small local browser state -> Alpine
- structured client-side JSON need -> Ky
- avoid raw `fetch` when Ky is appropriate
- do not add Ky until a real use case exists
- no React, Vue, Svelte, SPA routing, or large client-side state framework

Keep the outer chat workbench mounted during ordinary HTMX interactions and
target the smallest meaningful HTML region. Alpine may coordinate scroll,
focus, drafts, attachments, and loading state, but must not duplicate the
canonical conversation/message store.

Keep forms semantic, CSRF-protected, server-validated, and usable without
JavaScript where practical.

## Data ownership

- `data/db.sqlite3` stores normal application state.
- `data/media/` stores local development uploads.
- `data/chroma/` will store future vectorized knowledge chunks.
- Ad-hoc attachments and reusable knowledge ingestion are different flows.
- Use public, synthetic, or personally owned homework material only.

## AI/RAG rule

Keep the educational flow visible:

`chunk -> embed -> retrieve -> ground -> generate -> verify -> cite`

LangChain may provide plumbing but must not hide the important behavior.
Never expose or claim to expose raw hidden chain-of-thought. Only provider-
returned safe reasoning summaries may be displayed.

## Change discipline

- inspect before changing;
- preserve unrelated work;
- never use destructive Git cleanup;
- do not commit or push automatically;
- minimize dependencies;
- do not claim checks passed unless they were executed.

## Scope discipline

Do not add authentication, PostgreSQL, pgvector, Redis, Celery, Docker,
WebSockets, REST frameworks, extra LLM providers, LangGraph, GraphRAG,
scraping, deployment, MCP, agents, or observability platforms unless
explicitly requested.

## Verification

Use the commands that apply:

```text
uv sync
uv run python manage.py check
uv run python manage.py migrate
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm install
npm run build
```

Provider smoke calls are opt-in, never part of pytest or CI, and must not
expose credentials.

## Documentation discipline

After a verified milestone, update `docs/PROJECT_STATUS.md`. Update
`architecture.md` when architecture changes and `scope.md` when scope
changes. Keep this file stable; do not put current test counts, quotas,
transient bugs, or temporary TODO lists here.
