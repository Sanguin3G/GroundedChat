# GroundedChat

A small Django workbench for answering questions **only from your own sources**:
documents, PDFs, and recorded audio. Every claim is cited, checked against the
retrieved evidence, and refused when the evidence isn't there. Built to make
Retrieval-Augmented Generation visible rather than hidden behind a framework.

![GroundedChat answering a seller question from a recorded webinar, with a timestamped source](docs/images/workbench.webp)

<sub>The December handling-time rule exists only in a recorded seller webinar, so
the answer cites the recording and its timestamp range. All screenshots were
taken in offline demo mode (no Gemini calls), where the answer is quoted
straight from the retrieved evidence. With a Gemini key, Gemini writes the
answer and the same citation checks apply.</sub>

## What it does

- **Grounded answers with citations.** Pick one knowledge base; answers cite
  evidence IDs that are checked to exist, and a claim verifier allows at most
  one repair. Weak evidence means an honest "the sources don't cover this",
  never a silent fallback to the model's general knowledge.
- **Three trust modes.** Balanced (useful synthesis), Strict (evidence-first,
  fails closed), and Hybrid (general context kept visibly separate from
  company facts).
- **Documents, PDFs, and audio.** Audio is transcribed into timestamped
  segments, so a cited recording plays from the right moment.
- **Inspectable retrieval.** Every answer has a Process panel showing
  candidates, similarity scores, retained evidence, and the verification
  result.
- **Measured, not assumed.** A 40-case evaluation set with calibration and
  holdout splits scores retrieval hits, citation validity, abstention, and
  knowledge-base leakage.

## Inside an answer

```text
chunk -> embed -> retrieve -> ground -> generate -> verify -> cite
```

![Process panel with retrieved evidence, similarity scores, and a playable audio source](docs/images/evidence.webp)

Each retrieved chunk shows its source file, similarity score, and full text.
Audio evidence keeps its transcript range and a player that starts at the
cited moment.

## It stays inside the selected source

![Asking about Sắm Đi while MacroSoft is selected is stopped instead of answered](docs/images/scope-guard.webp)

Asking about another configured company, here the marketplace *Sắm Đi* while
the employer *MacroSoft* is selected, is stopped before retrieval. The app does
not quietly search somewhere else, and it never borrows facts from a real
company with a similar name.

## RAG Lab

![RAG Lab comparing vector retrieval with an evidence-backed graph expansion](docs/images/lab.webp)

`/lab/` puts direct vector retrieval beside a bounded graph expansion over the
same knowledge base. Every graph edge cites the document and chunk it came
from. It's an experiment for comparing the two paths, not a fourth trust mode.

## On a phone

<img src="docs/images/phone.webp" alt="GroundedChat on a phone, answering a flood-safety question with a citation" width="300">

Conversations and knowledge open as a left drawer and Run Settings as a right
drawer, so the chat keeps the whole screen.

## Quick start

Requires Python 3.14, [uv](https://docs.astral.sh/uv/), and Node.js (for the
frontend build only).

```text
uv sync
npm install
copy .env.example .env
uv run python manage.py migrate
npm run build
```

**Offline (no API key):** set `GROUNDEDCHAT_FAKE_PROVIDER=true` in `.env`, then

```text
uv run python manage.py seed_demo_knowledge --provider=fake
uv run python manage.py runserver
```

**With Gemini:** put `GEMINI_API_KEY` in `.env`, then run
`uv run python manage.py seed_demo_knowledge` (uses Gemini Embedding 2) and
`runserver`. Open <http://127.0.0.1:8000/>.

`gemini-3.5-flash-lite` is the default model and `gemini-4-hydrogen` the demo
choice. Each model offers only the thinking levels it supports.

## Demo knowledge

Three fictional Vietnam-focused companies under `samples/knowledge/`: an
employer (MacroSoft Vietnam), a marketplace (Sắm Đi Vietnam), and an EV maker
(VinaQuick Motors), with 11 to 16 documents each, including a multi-page PDF and a
synthetic recording. Some rules deliberately conflict across versions, so the
evidence has to be read carefully.

## Development

```text
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run python manage.py evaluate_grounding --provider=fake --split=all --mode=all
```

Tests and the fake evaluation never call Gemini. See
[docs/development.md](docs/development.md) for the real evaluation runs, smoke
checks, and frontend notes.

## Stack

Python 3.14 · Django · SQLite · Django Templates · HTMX · Alpine.js ·
Tailwind CSS · Chroma · `google-genai` · `langchain-text-splitters` (chunking
only) · Python-Markdown and Bleach for safe rendered answers.

## Limits

A local, single-user educational app: SQLite, local uploads, and local Chroma
are not production storage, and background indexing is an in-process thread
rather than a job queue. The verifier is probabilistic and adds latency, and
there is no OCR for scanned PDFs. Search grounding, streaming, video,
authentication, and deployment are out of scope.

Use only public, synthetic, or personally owned material with external LLM
APIs. Keep credentials in the ignored `.env` and never commit them.

## Documentation

[Project status](docs/PROJECT_STATUS.md) ·
[Architecture](docs/architecture.md) ·
[Development](docs/development.md) ·
[UI design](docs/ui-design.md) ·
[Scope](docs/scope.md) ·
[Project map](docs/PROJECT_MAP.md)
