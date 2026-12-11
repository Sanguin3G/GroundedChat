# GroundedChat Project Status

The source of truth for what is implemented today. History lives in Git; this
file describes the current state only.

## Last verified

2026-12-11, on branch `refine/review-pass`: `uv sync`, Django check,
migrations, 73 quota-free tests, Ruff lint and format, `npm run build`, the
offline demo seed (`seed_demo_knowledge --provider=fake`), the fake
evaluation (40 cases × 4 modes), and a browser pass against the fake-provider
server. No Gemini calls were made in this pass; the real-provider results
below date from 2026-08-14.

## What works

**Chat workbench**
- Persistent conversations with rename, pin, reversible archive, and confirmed
  permanent delete (removes chat attachments, never knowledge data).
- Current-turn image/PDF attachments; copy, edit, and in-place retry actions.
- Provider failures become a persisted error turn that can be retried; failed
  turns are left out of later model history.
- Run Settings auto-save through targeted HTMX fragments; the message list and
  sidebar are never replaced by a settings change. Saves always target the
  conversation on screen, including right after New Chat or a sidebar switch.
- Enter sends, Shift+Enter adds a line. The in-flight indicator names the steps
  the turn will actually run and shows elapsed time.
- Phone layout: conversations and knowledge open as a left drawer, Run Settings
  as a right drawer.

**Models** (`groundedchat/apps/chat/providers/__init__.py`)

| Model | Role | Thinking levels |
|---|---|---|
| `gemini-3.5-flash-lite` | Development default | minimal, low, medium, high |
| `gemini-4-hydrogen` | Demo choice (replaced `gemini-3.6-flash`) | low, medium, high, xhigh |

Each model offers only the levels it supports; an unsupported saved level
falls back to the model default. Migration `chat.0005` moved stored 3.6 Flash
conversations to Hydrogen.

**Knowledge**
- One isolated Chroma collection per knowledge base; `gemini-embedding-2` at
  768 dimensions is the index contract.
- PDF (page-aware), TXT, Markdown, and audio (MP3/WAV/M4A, timestamped
  transcript sidecar) sources.
- Chunks carry their nearest Markdown heading as the section title.
- Uploads and reindexing run in a background thread after commit; the
  document row polls every 2 s until it is ready or failed.
- Document delete removes vectors first, then the row, then files.

**Grounded answers**
- `chunk -> embed -> retrieve -> ground -> generate -> verify -> cite`, with
  Balanced, Strict, and Hybrid gates, MMR diversity, authority/version
  tie-breaks, structural citation validation, a claim verifier, and at most one
  repair. Weak evidence abstains; a selected base never falls back to general
  Gemini.
- Explicitly naming another configured base (including Vietnamese names such as
  "Sắm Đi" / "Sam Di") is stopped by the scope guard.
- Explore starter questions are cached per base; curated sample questions from
  the manifests appear in the empty state.

**Experiments**: evidence-backed SQLite graph and the RAG Lab at `/lab/`.

**Offline demo mode** (`GROUNDEDCHAT_FAKE_PROVIDER=true`): answers quote the
best-matching evidence sentences with citations, and audio evidence keeps its
timestamps and player. The README screenshots in `docs/images/` are captured
this way by `scripts/readme_screenshots.mjs`.

## Demo corpus

Three fictional Vietnam-focused bases under `samples/knowledge/`:

| Base | Documents | Words | Includes |
|---|---:|---:|---|
| MacroSoft Vietnam (employer) | 16 | ~4,900 | 3-page PDF policy, 95 s town hall recording |
| Sắm Đi Vietnam (marketplace) | 11 | ~3,100 | 3-page PDF policy, 78 s seller webinar |
| VinaQuick Motors (EV maker) | 11 | ~2,900 | 3-page PDF guide, 67 s service briefing |

Recordings are synthetic (Windows speech voices) and ship with a tracked
transcript so the offline seed needs no transcription call. Deliberate version
conflicts include the 45-day legacy expense reference, a proposed learning
allowance announced only at a town hall, a temporary seller handling time
announced only in a webinar, and the VQ Grand battery limit.

## Evaluation

`evaluation/cases/groundedchat_v1.yaml` has 40 cases (calibration and holdout)
across the three bases, including five that need a single section of a long
document, a PDF page, or a recording. The evaluator in
`groundedchat/apps/evaluation/` (`cases.py`, `runner.py`, `report.py`) runs
the production `retrieve -> grounding_payload -> answer_request` path, so it
measures the same prompt users get.

Last real-provider run (2026-08-14, `gemini-3.5-flash-lite`, frozen holdout,
on the earlier 23-document corpus; rerun it against the expanded corpus):

| Holdout metric | Balanced | Strict | Hybrid |
| --- | ---: | ---: | ---: |
| Retrieval candidate hit | 84.6% | 84.6% | 84.6% |
| Correct status | 84.6% | 76.9% | 92.3% |
| False accept | 7.7% | 7.7% | 7.7% |
| Citation validity | 100.0% | 100.0% | 100.0% |
| Unsupported company claims | 0.0% | 0.0% | 0.0% |
| KB leakage | 0 | 0 | 0 |

The main weakness then was semantic wrong-KB handling; the scope guard was
added afterwards.

## Provider status

- Gemini key: configured locally (presence only; never printed).
- Real smoke checks last run 2026-08-14: Flash-Lite generation, Embedding 2,
  grounded answer, evaluation, and a 25-second audio RAG round trip all passed.
- Gemini 4 Hydrogen: wired and covered by fake-provider tests; no real call has
  been made from this project yet.
- Search grounding: off; the last probe returned 429 `RESOURCE_EXHAUSTED`.
- Codex: not implemented (deferred backup-provider experiment).

## Known limitations

- Local, single-user, unauthenticated; SQLite, local media, and local Chroma
  are not production storage.
- Background indexing is an in-process thread, not a job queue. A server
  restart mid-index leaves the document in Processing; reindex it.
- No OCR for scanned PDFs; PDF section titles are not detected (pages are).
- Relevance thresholds are corpus-calibrated heuristics, and the verifier is
  probabilistic and adds latency.

## Deferred

Search-grounded answers, Codex provider, streaming, video/YouTube, agents,
full GraphRAG, authentication, and deployment.
