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

Day 3.5 is implemented: persistent multimodal Gemini chat, isolated selectable
knowledge bases, PDF/TXT/Markdown ingestion, Gemini Embedding 2 at 768
dimensions, local Chroma persistence, Balanced, Strict, and Hybrid retrieval,
claim-level grounding verification, one-at-most repair behavior, reproducible
calibration/holdout evaluation, retrieval diagnostics, citations, and
evidence-based abstention. Knowledge audio is transcribed into timestamped
reusable evidence, and `/lab/` compares vector retrieval with a bounded
evidence-backed graph expansion. The composer includes a compact AI Studio-like
upload dock for implemented current-turn actions. Conversations can also be pinned,
archived/restored, or permanently deleted with confirmation. See
[docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Stack

- Python 3.14, uv, Django, SQLite
- Django Templates, HTMX, Alpine.js, Tailwind CSS
- `google-genai` for Gemini generation and embeddings
- LangChain text splitting and Chroma for the explicit Day 2 knowledge path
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

Seed the fictional Vietnam-focused demo corpus explicitly when the Gemini key
is available:

```text
uv run python manage.py seed_demo_knowledge
```

## Development commands

```text
uv run python manage.py check
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm run build

# quota-free evaluator smoke
uv run python manage.py evaluate_grounding --provider=fake --split=calibration --mode=all
```

See [docs/development.md](docs/development.md) for Windows/PyCharm setup and
the opt-in provider smoke utility.

## Roadmap

Day 1: persistent multimodal Gemini chat. Day 1.75: server-rendered
interaction QoL. Day 2: multi-knowledge-base ingestion, Embedding 2, Chroma,
Balanced/Strict/Hybrid RAG, citations, abstention, and Knowledge exploration.
Day 3: claim-level verifier, calibration/holdout evaluation, and measured
grounding hardening. Day 3.5: Audio RAG, lightweight graph retrieval,
visualization, and RAG Lab.
Final Day 4: freeze, documentation, demo preparation, and optional GraphRAG
analysis.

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
