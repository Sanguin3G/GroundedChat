# GroundedChat Project Status

## Last verified

2026-08-14. Python 3.14.5, Django checks, migrations, 71 quota-free tests,
Ruff, frontend build, seeded fictional knowledge corpora, real Gemini
Embedding 2 indexing, calibration/holdout evaluation, real Audio RAG, and
fresh Microsoft Edge browser verification were run. Credentials were not
printed or stored in source, tests, HTML, screenshots, or metadata.

## Completed milestone

Final feature freeze: interaction consistency, reusable audio grounding,
lightweight evidence graphs, RAG Lab refinement, and last-mile product wiring.

## Release state

Feature development is frozen. Remaining work is demo use and separately
authorized maintenance; deferred capabilities are listed at the end of this
document.

## Final product completion

- The main Knowledge sidebar now exposes `Add source` on each explicit
  KnowledgeBase card. It accepts the validated PDF, TXT, MD, MP3, WAV, and M4A
  source types and updates only the inner Knowledge region through HTMX.
- Audio sources show processing/ready/failed status, duration, chunk count,
  a native source inspector, bounded timestamped transcript segments, and
  Play from timestamp controls. Reindex reuses a valid persisted transcript;
  deletion removes Chroma vectors, the transcript sidecar, and the stored file.
- The composer remains explicitly `Add to this turn`; its copy directs users
  to Knowledge for reusable documents or audio. Knowledge operations do not
  replace the message list, composer, settings, or workbench shell.
- Quota-free coverage includes valid WAV handling, explicit target
  KnowledgeBase handling, local failure state, transcript inspection, and a
  later grounded chat turn that retrieves audio evidence without attaching the
  original binary. The real-provider smoke also passed end to end.

## Day 3 implemented

- Tracked evaluation dataset: 35 cases across MacroSoft Vietnam, Sắm Đi
  Vietnam, and VinaQuick Motors; 22 calibration cases and 13 holdout cases.
- Evaluation management command with fake/real providers, mode and split
  selection, incremental checkpointing, `--resume`, query-embedding reuse,
  rate limiting, call accounting, latency capture, JSON checkpoints, and
  Markdown reports under ignored `data/evaluation/`.
- Deterministic metrics for retrieval hits, retained evidence, status accuracy,
  abstention and false refusal, citation validity, expected-source citations,
  unsupported claims, contradiction handling, partial answers, forbidden facts,
  and knowledge-base isolation.
- Claim-level post-generation grounding verifier. Structural citation checks
  remain local and run before verifier calls. Balanced preserves safe supported
  content, Strict repairs once and fails closed, and Hybrid verifies
  company-specific claims while preserving clearly separated general context.
- Verifier failures are explicit and mode-aware; no hidden reasoning or raw
  verifier JSON is exposed in the Process panel.
- Retrieval tie-breaking now uses authority rank and effective date when
  relevance is close. The generation prompt exposes document authority,
  version, and effective-date metadata.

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
- Run Settings auto-persist on control change. Settings changes do not replace
  the message list or settings pane; successful saves update only targeted
  fragments and preserve unrelated transient browser state.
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
- Quota-free verifier, repair, evaluator schema/split/resume, authority, and
  Hybrid contamination tests.
- Existing Day 1.75 interaction foundation preserved: stable workbench, Smart Latest, Jump to latest, drafts, focus, loading states, and targeted HTMX.
- Persistent conversation pinning, reversible archiving, archived-sidebar access,
  and confirmed permanent deletion of chat data/attachments.

## Day 3 benchmark result

The formal real run used `gemini-3.5-flash-lite`, Explore off, attachments off,
Search grounding off, and sequential evaluation at the configured 12 RPM
ceiling. The calibration split was run before and after verification; the
holdout was run once with the frozen verified configuration. Generated details
are preserved in `data/evaluation/` as ignored runtime artifacts.

| Frozen holdout metric | Balanced | Strict | Hybrid |
| --- | ---: | ---: | ---: |
| Retrieval candidate hit | 84.6% | 84.6% | 84.6% |
| Retained-evidence hit | 84.6% | 69.2% | 84.6% |
| Correct status | 84.6% | 76.9% | 92.3% |
| False refusal | 0.0% | 7.7% | 0.0% |
| False accept | 7.7% | 7.7% | 7.7% |
| Correct abstention | 30.8% | 30.8% | 30.8% |
| Citation validity | 100.0% | 100.0% | 100.0% |
| Expected-source citation | 61.5% | 53.8% | 61.5% |
| Unsupported company claims | 0.0% | 0.0% | 0.0% |
| KB leakage | 0 | 0 | 0 |
| Hybrid contamination | 0 | 0 | 0 |

The main remaining weakness is semantic wrong-KB handling: the holdout's four
wrong-KB cases were not all correctly refused, although physical retrieval and
citation isolation remained zero-leak. The calibration comparison also showed
that Strict status accuracy regressed from 81.8% to 77.3% after verification;
that tradeoff is recorded rather than hidden. These results are evidence about
this corpus and configuration, not a universal factuality guarantee.

Real evaluation accounting:

- Baseline calibration: 86 generation, 0 verifier, 0 repair, 22 embedding
  calls; input tokens 65,213, thought tokens 1,366, and total tokens 77,330.
- Final calibration: 86 generation, 49 verifier, 2 repair, 22 embedding
  calls; input tokens 67,684, thought tokens 2,305, and total tokens 81,215.
- Holdout: 51 generation, 28 verifier, 2 repair, 13 embedding calls; input
  tokens 42,273, thought tokens 1,665, and total tokens 51,028.
- No 429/provider failures occurred. General-control calls had no KB
  retrieval or citation contract.

## External provider status

### Gemini

- `GEMINI_API_KEY` detected locally: YES (presence only; value not printed).
- Flash-Lite generation smoke: PASS — one request.
- Embedding 2 @ 768 smoke: PASS — one request.
- Final fictional corpus indexing: PASS — 23 documents indexed in isolated collections.
- Real grounded Flash-Lite answer: PASS — one request against MacroSoft Vietnam.
- Day 3 baseline, final calibration, and frozen holdout: PASS — real
  Flash-Lite generation, verifier, repair, and embedding accounting recorded
  above.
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

## Day 3.5 implementation checkpoint

The Day 3.5 feature slice now includes a generic explicit wrong-KB boundary,
automatic Run Settings persistence, HTMX New Chat center updates, reusable
audio knowledge ingestion with transcript sidecars and timestamp metadata,
SQLite-backed evidence graph models/building, `/lab/`, and a bounded SVG graph
inspector. The AI Studio-style composer add dock exposes only implemented
current-turn upload actions.

The targeted regression set is tracked separately at
`evaluation/cases/day35_regressions.yaml`; the Day 3 baseline, calibration, and
holdout artifacts above remain historical and unchanged. The current
quota-free suite is 71 passing tests, including fake audio transcription,
fake graph extraction, fake embeddings, fake verifier/generation paths, and
temporary Chroma. The real graph/RAG Lab path was exercised against the
existing Sam Di graph.

## Finalization audit

The finalization pass adds the 0005 audio duration migration, raises the
quota-free suite to 71 passing tests, and splits the JavaScript entry point
into responsibility-focused modules. A clean temporary runtime rebuild also
passed for text RAG, fake timestamped Audio RAG, graph construction, RAG Lab
retrieval, and audio vector cleanup.

- Grounding, interaction, audio, graph, visualizer, and RAG Lab areas are
  implemented within the bounded project scope; no new architecture was
  opened.
- The graph inspector renders provider- and corpus-controlled values as text
  nodes rather than injecting them as HTML, and long excerpts remain bounded
  inside the inspector.
- `docs/PROJECT_MAP.md` provides the short repository map for reopening the
  project later.
- Research Agent, Search grounding, streaming, video/YouTube, authentication,
  deployment, and full GraphRAG remain explicitly deferred.

## Real Audio RAG smoke

The isolated real-provider smoke used a generated spoken WAV fixture of
approximately 24.892 seconds. Gemini returned five timestamped transcript
segments; one audio chunk was embedded and indexed. A later question,
submitted without the original audio attachment, returned “17 days” with
citation E1 covering `00:00–00:24.892`. Transcription, embedding, generation,
and verifier calls all ran successfully. Final media and Edge browser checks
were clean.

## Deferred / future

- Google Search-grounded application behavior.
- Codex provider, streaming, video/YouTube, agents, and full GraphRAG.
- Authentication, deployment, background workers, and production storage.

## Known limitations

- Local development only; SQLite, local uploads, and local Chroma are not production storage.
- No authentication or multi-user ownership.
- Synchronous document indexing is appropriate only for this small homework corpus.
- OCR is not supported for scanned PDFs.
- The `0.70` relevance threshold is an initial corpus-calibrated heuristic, not a universal semantic guarantee.
- Search grounding remains off and unavailable in the recorded account/quota state.
- Chat attachments are immediate current-turn context and are not reusable
  knowledge; reusable audio is ingested from the Knowledge pane.

## Verification matrix

| Check | Result |
| --- | --- |
| Python 3.14 | PASS — 3.14.5 |
| `uv sync` / dependency resolution | PASS |
| Django check | PASS |
| migrations | PASS — knowledge 0003 audio transcript, 0004 graph, and 0005 duration migrations applied |
| migration drift | PASS — `makemigrations --check --dry-run` |
| pytest | PASS — 71 passed; fake providers/embeddings/verifier/transcription/graph and temporary Chroma; no network calls |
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
| Playwright Edge grounded citations/Process diagnostics | PASS — fake local provider |
| Playwright Edge Balanced verification | PASS |
| Playwright Edge Strict repair | PASS |
| Playwright Edge Strict fail-closed | PASS |
| Playwright Edge Balanced partial repair | PASS |
| Playwright Edge Hybrid provenance/contamination | PASS |
| Playwright Edge authority/version path | PASS |
| Playwright Edge narrow viewport sanity | PASS — 900x900; composer, Run Settings drawer, and latest-message control remained usable |
| Conversation pin/archive/delete tests | PASS |
| Playwright Edge conversation lifecycle actions | PASS — pin, archive, restore, confirmed delete |
| Playwright Edge message actions | PASS — copy message/response and edit composer behavior; retry endpoint covered by fake-provider tests |
| Playwright Edge console | PASS — 0 errors and 0 warnings after fake-provider run |
| Real Audio RAG smoke | PASS — 24.892-second WAV, five segments, one audio chunk, later “17 days” answer, E1 `00:00–00:24.892` |

## Scope guard

Day 3.5 owns interaction refinement, reusable audio grounding, the
evidence-backed graph experiment, graph visualization, and RAG Lab. Research
Agent, Search, Codex, streaming, and video/YouTube remain deferred.
