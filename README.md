# GroundedChat

GroundedChat is a small educational Django application for learning and
demonstrating persistent Gemini chat, multimodal prompts, Retrieval-Augmented
Generation, source-grounded answers, hallucination reduction, and a later
GraphRAG comparison.

## Goal

Make model behavior, attachments, retrieval, evidence, and evaluation visible
instead of hiding them behind a large framework.

## Current status

GroundedChat is feature-frozen: it provides persistent multimodal Gemini chat,
isolated selectable knowledge bases, PDF/TXT/Markdown/audio ingestion, Gemini
Embedding 2 at 768 dimensions, local Chroma persistence, Balanced, Strict, and
Hybrid retrieval, claim-level grounding verification, one-at-most repair,
reproducible calibration/holdout evaluation, retrieval diagnostics, citations,
and evidence-based abstention. The Knowledge pane exposes an explicit Add
source flow for reusable sources; audio is transcribed into timestamped
evidence and remains queryable on later turns. `/lab/` compares vector
retrieval with a bounded evidence-backed graph expansion. The composer keeps
temporary current-turn attachments separate from reusable Knowledge sources.
Conversations can also be pinned, archived/restored, or permanently deleted
with confirmation. See
[docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## Stack

- Python 3.14, uv, Django, SQLite
- Django Templates, HTMX, Alpine.js, Tailwind CSS
- `google-genai` for Gemini generation and embeddings
- `langchain-text-splitters` for chunking and Chroma for vectors (no other LangChain packages)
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
`gemini-3.5-flash-lite`; `gemini-4-hydrogen` is the explicit demo choice.
Search grounding defaults off. The system/dark/light theme preference is
stored only in the local browser.

Seed the fictional Vietnam-focused demo corpus explicitly when the Gemini key
is available, or offline with `GROUNDEDCHAT_FAKE_PROVIDER=true`:

```text
uv run python manage.py seed_demo_knowledge
uv run python manage.py seed_demo_knowledge --provider=fake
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

## Deferred scope

Research Agent, Search grounding, streaming, video/YouTube, authentication,
deployment, production storage, and full GraphRAG remain intentionally out of
scope. The bounded graph experiment remains available through `/lab/`.

## Documentation

- [Project status](docs/PROJECT_STATUS.md)
- [Architecture](docs/architecture.md)
- [UI design](docs/ui-design.md)
- [Scope](docs/scope.md)
- [Development](docs/development.md)
- [Project map](docs/PROJECT_MAP.md)

## Known limitations

GroundedChat is a local, single-user educational application. SQLite, local
uploads, and Chroma are development storage rather than production boundaries;
background indexing is an in-process thread, not a job queue; the verifier is probabilistic and adds latency; and
the graph path is an inspectable experiment, not a proven replacement for
vector retrieval. OCR, web/Search grounding, streaming, video/YouTube,
authentication, deployment, and the Research Agent remain out of scope.

## Data and privacy

Use only public, synthetic, or personally owned test material with external
LLM APIs. Do not use confidential, regulated, or sensitive data. Local
SQLite, uploads, and Chroma files are development data, not a
production privacy boundary. Never commit credentials.
