# GroundedChat Project Status

## Last verified

2026-08-12. Python 3.14.5, Django checks, migrations, 41 quota-free tests,
Ruff, frontend build, seeded fictional knowledge corpora, real Gemini
Embedding 2 indexing, a real Flash-Lite grounded answer, and Microsoft Edge
browser verification were run. Credentials were not printed or stored in
source, tests, HTML, screenshots, or metadata.

## Current milestone

Day 2.5 — RAG behavior refinement, knowledge exploration, and conversation
QoL after the verified Day 2 RAG milestone.

## Day 2.5 implemented

- Knowledge Source is the top-level state: `None` is General Gemini/RAG off;
  a selected KnowledgeBase activates Balanced, Strict, or Hybrid.
- Balanced is the default knowledge mode, Strict disables Explore, and Hybrid
  separates general-domain context from evidence-backed fictional company facts.
- Server normalization prevents `None + mode`, `None + Explore`, and
  `Strict + Explore` from affecting generation.
- Answer metadata now distinguishes supported, partial, contradicted, and
  insufficient outcomes; social turns skip retrieval conservatively.
- Explore starter questions are generated from bounded KnowledgeBase inventory,
  cached per KnowledgeBase, and inserted into the composer without auto-send.
  Explore-next questions are returned in the same grounded generation call.
- Conversations support custom rename protection, and Knowledge accordion
  expansion is separate transient sessionStorage state rather than source
  selection. Send and New Chat no longer force the first row open.

## Workbench interaction refinement

- Process panels now use native message-scoped disclosures; replies do not
  expand historical Process details unexpectedly.
- Run Settings uses a local dirty snapshot and a distinguished explicit Save
  settings button. Settings changes no longer trigger per-control requests or
  replace the message list/settings pane; successful saves still update only
  targeted fragments.
- Medium and narrow layouts expose Run Settings through a right-side drawer.
- Conversations and Knowledge are independently collapsible and open by default
  with proportional bounded regions; their long lists scroll internally without
  overlapping each other or the sidebar footer. Pin and Send controls use
  dedicated tactile SVG icons.

## Implemented

- Python 3.14 + uv project foundation and Django feature packages.
- `groundedchat.apps.chat` and `groundedchat.apps.knowledge` boundaries.
- Persistent `KnowledgeBase` and `KnowledgeDocument` metadata models.
- Nullable conversation knowledge-base selection; `None` is General Gemini and
  selected bases use Balanced, Strict, or Hybrid.
- PDF, TXT, and Markdown extraction with conservative normalization.
- Page-aware PDF extraction and useful empty/scanned-PDF failure messages.
- LangChain recursive character chunking with a 1000-character / 150-character-overlap baseline.
- SHA-256 duplicate handling within a knowledge base.
- Synchronous indexing with safe failure cleanup, reindex, and document deletion.
- Direct Gemini Embedding 2 adapter with an explicit 768-dimensional contract.
- Persistent Chroma under `data/chroma/`, one isolated cosine collection per knowledge base.
- Collection metadata validation for knowledge-base identity, embedding model, dimensions, metric, and schema.
- Mode-aware similarity retrieval with Balanced synthesis, Strict evidence
  gating, Hybrid provenance, and simple diversity selection.
- Configurable mode-specific relevance thresholds; Day 3 evaluation remains
  responsible for calibration.
- Structured grounded Gemini output with evidence IDs and citation validation.
- Evidence-based abstention; selected knowledge bases never silently fall back to general Gemini.
- Retrieval metadata, source excerpts, scores, counts, and embedding contract in the Process panel.
- Three tracked fictional Vietnam-focused demo corpora:
  - MacroSoft Vietnam: 11 documents, 12 chunks.
  - Sắm Đi Vietnam: 6 documents, 6 chunks.
  - VinaQuick Motors: 6 documents, 6 chunks.
- Explicit `uv run python manage.py seed_demo_knowledge` command; no indexing on startup or migration.
- Run Settings is the only editable model/thinking/source/mode/Explore control;
  the composer summary is read-only and reflects effective behavior.
- Narrow HTMX/OOB knowledge-panel synchronization without replacing the workbench.
- Quota-free fake-provider, fake-embedding, temporary-Chroma, citation, abstention, isolation, and ingestion tests.
- Existing Day 1.75 interaction foundation preserved: stable workbench, Smart Latest, Jump to latest, drafts, focus, loading states, and targeted HTMX.
- Persistent conversation pinning, reversible archiving, archived-sidebar access,
  and confirmed permanent deletion of chat data/attachments.

## External provider status

### Gemini

- `GEMINI_API_KEY` detected locally: YES (presence only; value not printed).
- Flash-Lite generation smoke: PASS — one request.
- Embedding 2 @ 768 smoke: PASS — one request.
- Final fictional corpus indexing: PASS — 23 documents indexed in isolated collections.
- Real grounded Flash-Lite answer: PASS — one request against MacroSoft Vietnam.
- Cross-base abstention probe: PASS after threshold calibration; no final provider generation was needed for the weak-evidence path.
- Search grounding: NOT RUN during Day 2; the prior Day 0.5 probe was unavailable with 429 `RESOURCE_EXHAUSTED`.
- Gemini 3.6 requests during Day 2: 0.

During implementation, one initial multi-text embedding request exposed the
current SDK batch shape, and one Chroma NumPy conversion bug was found through
real verification and fixed. These were development diagnostics, not product
features.

### Codex

- CLI available and logged in using ChatGPT, based on the prior safe status inspection.
- Tokens inspected or copied: NO.
- Codex provider: not implemented.

## Not implemented yet

- Post-generation hallucination verifier.
- Evaluation dataset/dashboard and General Gemini vs Balanced vs Strict vs Hybrid metrics.
- Claim-level factuality checks and deeper threshold calibration.
- Google Search-grounded application behavior.
- Codex provider, streaming, audio/video/YouTube, agents, and GraphRAG.
- Authentication, deployment, background workers, and production storage.

## Planned next milestone

Day 3 — post-generation verifier, benchmark corpus, comparison metrics,
abstention/citation evaluation, and retrieval-threshold tuning.

## Known limitations

- Local development only; SQLite, local uploads, and local Chroma are not production storage.
- No authentication or multi-user ownership.
- Synchronous document indexing is appropriate only for this small homework corpus.
- OCR is not supported for scanned PDFs.
- The `0.70` relevance threshold is an initial corpus-calibrated heuristic, not a universal semantic guarantee.
- Search grounding remains off and unavailable in the recorded account/quota state.
- Chat attachments are immediate current-turn context and are not reusable knowledge.

## Verification matrix

| Check | Result |
| --- | --- |
| Python 3.14 | PASS — 3.14.5 |
| `uv sync` / dependency resolution | PASS |
| Django check | PASS |
| migrations | PASS — knowledge initial migration and chat Day 2 migration applied |
| migration drift | PASS — `makemigrations --check --dry-run` |
| pytest | PASS — 41 passed; no network calls |
| Ruff lint | PASS |
| Ruff format check | PASS |
| npm build | PASS |
| root HTTP render | PASS — HTTP 200 on controlled local servers |
| demo corpus seed | PASS — 23 documents / 24 chunks |
| Gemini Flash-Lite text | PASS |
| Gemini Embedding 2 @ 768 | PASS |
| real MacroSoft grounded answer | PASS |
| cross-base weak-evidence abstention | PASS after threshold calibration |
| Search grounding | NOT RUN in Day 2; prior Day 0.5 probe failed 429 |
| Codex auth status | PASS — logged in using ChatGPT |
| `git diff --check` | PASS |
| Playwright Edge settings/source synchronization | PASS |
| Playwright Edge grounded citations/Process diagnostics | PASS |
| Playwright Edge abstention path | PASS — verified with real isolated VinaQuick query during calibration |
| Playwright Edge narrow viewport sanity | PASS — 1024x800; composer and latest-message control remained usable |
| Conversation pin/archive/delete tests | PASS |
| Playwright Edge conversation lifecycle actions | PASS — pin, archive, restore, confirmed delete |
| Playwright Edge console | PASS except harmless missing `/favicon.ico` 404 |

## Scope guard

Day 3 owns verification and evaluation. Day 2 stops at retrieval, structured
grounding, citation validation, and abstention; no verifier, Search, Codex,
streaming, or GraphRAG work has been started.
