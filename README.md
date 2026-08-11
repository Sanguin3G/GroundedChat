# GroundedChat

GroundedChat is a small educational Django application for learning and
demonstrating persistent Gemini chat, multimodal prompts, Retrieval-Augmented
Generation, source-grounded answers, hallucination reduction, and a later
GraphRAG comparison.

## Goal

Build an understandable four-day baseline that makes model behavior,
attachments, retrieval, evidence, and evaluation visible instead of hiding
them behind a large framework.

## Current status

Day 1.75 is implemented: persistent local conversations and messages, explicit
Gemini model/thinking settings, text/image/PDF prompts, safe Markdown, a
three-pane workbench, and a stable server-rendered interaction foundation with
Smart Latest scrolling, Jump to latest, drafts, focus restoration, and
targeted HTMX updates. RAG and knowledge ingestion are not implemented yet.
See [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Stack

- Python 3.14, uv, Django, SQLite
- Django Templates, HTMX, Alpine.js, Tailwind CSS
- `google-genai` for Gemini generation
- LangChain and Chroma reserved for the Day 2 knowledge path
- Python-Markdown and Bleach for safe server-rendered answers

## Quick start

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

Copy `.env.example` to `.env`. Keep `GEMINI_API_KEY` and
`DJANGO_SECRET_KEY` only in that ignored file. The default model is
`gemini-3.5-flash-lite`; `gemini-3.6-flash` is an explicit demo choice.
Search grounding defaults off. The system/dark/light theme preference is
stored only in the local browser.

## Development commands

```text
uv run python manage.py check
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm run build
```

See [docs/development.md](docs/development.md) for Windows/PyCharm setup and
the opt-in provider smoke utility.

## Roadmap

Day 1: persistent multimodal Gemini chat. Day 1.75: server-rendered
interaction QoL. Day 2: knowledge ingestion, Embedding 2, Chroma, and basic
RAG. Day 3: hallucination controls and evaluation. Day 4: polish,
documentation, and optional GraphRAG analysis.

## Documentation

- [Project status](docs/PROJECT_STATUS.md)
- [Architecture](docs/architecture.md)
- [UI design](docs/ui-design.md)
- [Scope](docs/scope.md)
- [Development](docs/development.md)

## Data and privacy

Use only public, synthetic, or personally owned test material with external
LLM APIs. Do not use confidential, regulated, or sensitive data. Local
SQLite, uploads, and future Chroma files are development data, not a
production privacy boundary. Never commit credentials.
