# GroundedChat Project Status

## Last verified

2026-08-11. Repository, provider configuration, and local checks verified.
The replacement local credential was detected without printing its value.
One Flash-Lite generation request and one Embedding 2 request passed. The
single Search probe returned 429 RESOURCE_EXHAUSTED and was not retried.

## Current milestone

Day 0.5 — project foundation, provider configuration, and smoke verification.

## Implemented

- Python 3.14 selected through `.python-version` and uv.
- Django project with `config`, `chat`, and `knowledge` boundaries.
- SQLite configuration for normal application data.
- Tailwind CLI build pipeline.
- HTMX and Alpine.js bundle.
- Minimal root initialization page.
- Gemini Developer API configuration using `GEMINI_API_KEY`.
- Flash-Lite, protected demo-model, Embedding 2, dimensions, Search flag,
  and Chroma path configuration.
- Direct `google-genai` smoke utility with generation, embedding, and optional
  one-request Search grounding probes; generation and embedding passed.
- Chroma, LangChain, and Google SDK dependencies resolve on Python 3.14.
- pytest-django and Ruff configuration.
- Updated project documentation and provider policy.

## External provider status

### Gemini

- Safe local `GEMINI_API_KEY` detected: YES (presence only; value not printed).
- `.env` present: YES and Git-ignored.
- Flash-Lite generation smoke: PASS.
- Embedding 2 at 768 dimensions smoke: PASS.
- Search grounding smoke: FAIL — HTTP 429 `RESOURCE_EXHAUSTED`; the current
  quota/plan is exhausted or unavailable for this request. No retry made.
- Gemini 3.6 requests during Day 0.5: 0.

The user-provided screenshot visibly contained an API key. It was not copied,
printed, stored, or used. Revoke that exposed key in Google AI Studio; the
replacement is stored only in the ignored local `.env` file. Search grounding
remains an optional capability and is currently unavailable for this account
or quota state.

### Observed quota snapshot

These values were supplied as an external snapshot dated 2026-08-11 and are
not application logic: Flash-Lite 15 RPM / 250K TPM / 500 RPD; Flash 3.6 5
RPM / 250K TPM / 20 RPD; Embedding 2 100 RPM / 30K TPM / 1000 RPD.

### Codex

- CLI available: YES (`codex-cli 0.147.0`).
- Authentication status: logged in using ChatGPT.
- Tokens inspected or copied: NO.
- Codex provider integration: deferred.

## Not implemented yet

- Real chat or Conversation/Message persistence.
- Explicit model picker or generation service.
- Multimodal product attachments.
- Knowledge upload or document ingestion.
- Chunking, embeddings in Chroma, indexing, or retrieval.
- RAG, citations, hallucination controls, or evaluator.
- Search-grounded application flow.
- Codex generation provider.
- GraphRAG.

## Planned next milestone

Day 1: AI Studio-inspired shell, Conversation/Message persistence, Gemini
generation, explicit Flash-Lite/3.6 model selection, and basic ad-hoc
image/PDF attachments.

## Known limitations

- Local development only.
- SQLite only.
- No authentication.
- Search grounding currently unavailable due to the recorded 429 response.
- Product AI calls do not exist; only the explicit development smoke calls
  have been made.
- No vector index exists.

## Verification matrix

| Check | Result |
| --- | --- |
| Python 3.14 | PASS — 3.14.5 |
| `uv sync` | PASS |
| `uv run python manage.py check` | PASS |
| `uv run python manage.py migrate` | PASS — no migrations to apply |
| `npm install` | PASS |
| `npm run build` | PASS |
| `uv run pytest` | PASS — 3 passed |
| `uv run ruff check .` | PASS |
| `uv run ruff format --check .` | PASS |
| Root page `GET /` | PASS — HTTP 200 |
| Gemini generation smoke | PASS |
| Gemini embedding smoke | PASS — 768 dimensions |
| Search grounding smoke | FAIL — 429 `RESOURCE_EXHAUSTED`; not retried |
| Codex auth status | PASS — logged in using ChatGPT |
| `git diff --check` | PASS |
