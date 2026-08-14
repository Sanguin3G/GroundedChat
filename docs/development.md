# Local development

These instructions target Windows and PyCharm's terminal.

## First run

```text
uv sync
npm install
copy .env.example .env
uv run python manage.py migrate
npm run build
uv run python manage.py runserver
```

Open <http://127.0.0.1:8000/>. The project starts without a Gemini key, but
generation requires `GEMINI_API_KEY` in the local `.env` file.

## Environment and local data

Copy `.env.example` to `.env` and add the replacement Gemini key locally.
Never paste it into source, templates, JavaScript, logs, screenshots, or
fixtures. The Django secret key is also local-only.

- SQLite: `data/db.sqlite3`
- ad-hoc uploads: `data/media/`
- future Chroma persistence: `data/chroma/`
- attachment limit: 15 MB per file by default
- knowledge document limit: 15 MB per document
- embedding contract: `gemini-embedding-2` at 768 dimensions
- Balanced, Strict, and Hybrid retrieval modes; `None` is General Gemini/RAG off

All runtime data and `.env` are Git-ignored. Chat attachments remain
current-turn multimodal input; only knowledge documents are embedded and
stored in Chroma.

## Checks and tests

```text
uv run python manage.py check
uv run python manage.py migrate
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

The regular test suite uses a fake provider and makes no network calls or
Gemini quota usage.

Tests use deterministic fake embeddings and temporary Chroma locations. They
must never query the real `data/chroma/` directory or Gemini.

## Grounding evaluation

The tracked dataset is `evaluation/cases/groundedchat_v1.yaml`; generated
checkpoints and reports go under ignored `data/evaluation/`. It contains
calibration and holdout cases covering all three fictional knowledge bases,
retrieval hits, citations, abstention, false premises, authority/version
conflicts, wrong-KB isolation, partial answers, and Hybrid contamination.

Run the quota-free fixture evaluator first:

```text
uv run python manage.py evaluate_grounding --provider=fake --split=all --mode=all --max-rpm=0
```

The real provider is explicit, sequential, and fixed to the configured
Flash-Lite model with Low thinking, no Search grounding, no attachments, and
Explore off. A preserved pre-verifier baseline uses `--verify=off`; a verified
run uses `--verify=on`:

```text
uv run python manage.py evaluate_grounding --provider=real --split=calibration --mode=all --max-rpm=12 --output=data/evaluation/real-baseline.json --verify=off
uv run python manage.py evaluate_grounding --provider=real --split=calibration --mode=all --max-rpm=12 --output=data/evaluation/real-calibration.json --verify=on
uv run python manage.py compare_grounding --baseline=data/evaluation/real-baseline.json --after=data/evaluation/real-calibration.json --output=data/evaluation/real-calibration-comparison.md
uv run python manage.py evaluate_grounding --provider=real --split=holdout --mode=all --max-rpm=12 --output=data/evaluation/real-holdout.json --verify=on
```

Use `--split=holdout` only after calibration decisions are frozen. `--resume`
continues an existing JSON checkpoint and does not repeat completed
`(case_id, mode)` pairs. Query embeddings are cached by `(knowledge base,
question)` within one run. The evaluator writes structural metrics, case-level
flags, provider call counts, available token usage, and latency; it never
writes credentials or verifier hidden reasoning. Provider errors are saved at
case level so the run can be resumed rather than silently losing its state.

The recorded Day 3 run used 22 calibration cases and 13 holdout cases at 12
RPM. Keep the baseline file unchanged when making later calibration changes;
do not retune against holdout failures. Generated JSON and Markdown files are
ignored runtime artifacts, not source-controlled documentation.

Automated evaluator and verifier tests use fixture generation, verification,
embeddings, and temporary Chroma-compatible stores. They never invoke the real
Gemini API.

## Demo knowledge corpus

The tracked fictional corpus lives under `samples/knowledge/`. It contains
MacroSoft Vietnam, Sắm Đi Vietnam, and VinaQuick Motors. Seed it explicitly:

```text
uv run python manage.py seed_demo_knowledge
uv run python manage.py seed_demo_knowledge --base macrosoft-vietnam
```

The command is synchronous and uses Gemini Embedding 2. It is never called by
migrations, Django startup, or pytest. Re-running it skips ready documents;
reindexing first removes that document's existing Chroma chunks.

Exploration questions use one bounded `gemini-3.5-flash-lite` structured request
from KnowledgeBase/document inventory and are cached on the KnowledgeBase.
Normal page renders, New Chat, and Send do not regenerate them; Refresh
suggestions is explicit. Grounded follow-up questions are part of the existing
answer response, so they do not trigger a second post-answer call. Starter and
follow-up generation must use fake providers in automated tests.

The effective state hierarchy is:

```text
Knowledge Source=None -> General Gemini (mode N/A, Explore N/A)
Knowledge Source=KB   -> Balanced / Strict / Hybrid
                           Balanced or Hybrid may enable Explore
                           Strict disables Explore
```

The Knowledge pane's expanded rows are transient Alpine/sessionStorage state,
not the selected KnowledgeBase used for retrieval. Inspect
`groundedchat:knowledge:expanded` when diagnosing expansion behavior.

Conversation organization is local and unauthenticated. Pin and archive are
reversible database state. Delete is permanent after confirmation and removes
the conversation's local chat attachments, but never removes knowledge-base
documents or Chroma collections. Archiving the currently open conversation
opens the newest remaining active conversation, creating a blank one only if
none remains.

To reset one local demo base, first remove its documents through the UI or
admin, then remove only its known Chroma collection under `data/chroma/` (or
recreate the ignored `data/chroma/` directory). Do not delete the whole
repository or use broad cleanup commands.

## Frontend

Source is under `groundedchat/static/src/`; generated assets are under
`groundedchat/static/dist/` and are regenerated rather than committed.

```text
npm run build
npm run css:watch
npm run js:watch
```

HTMX handles HTML-returning server interactions. Alpine coordinates local
disclosure persistence, settings-drawer state, attachment chips, scrolling, drafts, focus,
request feedback, and the system/dark/light theme choice. Ky remains
intentionally deferred until a real structured JSON or streaming use case
exists. The outer workbench should remain mounted; ordinary HTMX actions
should target smaller regions rather than replacing `#app-shell`.

Run Settings auto-persist on each model, thinking, source, mode, or Explore
change. There is no Save-first step; the status moves through `Saving…`,
`Saved`, or an error state. The response updates only the status, dependent
knowledge controls, and composer summary. `hx-sync="this:queue last"` keeps
the latest user intent authoritative. At widths below 1180px, open Run Settings from the
conversation header to use the right-side drawer; Escape or the backdrop closes
it and restores focus.

The sidebar stores only transient disclosure state in sessionStorage:
`groundedchat:sidebar:sections:v2` for Conversations/Knowledge and
`groundedchat:conversation:<id>:process-open` for Process panels. Both top-level
sidebar sections open by default, while each long list scrolls inside its own
bounded region. Native details controls remain the source of truth for their
open/closed state; the `:v2` key intentionally ignores the previous
fully-collapsed default.

For browser interaction verification, use Microsoft Edge with Playwright. The
Day 1.75 and Day 2 browser checks use deterministic local/fake behavior where
possible and must not consume Gemini quota. Verify long-chat scrolling, Jump
to latest, settings scroll preservation, knowledge-base selection, citations,
abstention, Process retrieval diagnostics, and narrow viewport behavior. Keep
temporary Playwright artifacts outside the repository.

## Provider smoke checks

The development smoke utility is opt-in:

```text
uv run python scripts/smoke_gemini.py
uv run python scripts/smoke_gemini.py --search
```

The first command uses one Flash-Lite generation call and one Embedding 2
call. The Search probe is a separate one-request capability check. Neither
uses the 3.6 model and neither belongs in pytest or CI. For a final local
demo, use the seeded corpus and a small number of explicit Flash-Lite calls;
do not loop over documents or retry quota failures.

Inspect Codex manually with `codex --version` and `codex login status`; do not
read or copy authentication tokens.

## Audio and graph tooling

Targeted grounding regressions live in
`evaluation/cases/day35_regressions.yaml`; they are separate from the frozen
Day 3 holdout. Explicit mentions of another configured knowledge base are
stopped by a generic scope guard. Strict keeps its `0.70` gate while using the
Day 3.5 recall experiment defaults of 10 candidates and 5 retained items.

Knowledge audio is indexed as:

```text
upload -> transcription -> transcript sidecar -> timestamp chunks -> embeddings -> Chroma
```

`FakeAudioTranscriptionProvider` is used by pytest. The opt-in production seam
is `GeminiAudioTranscriptionProvider`. Reindexing reuses a valid transcript
sidecar, while failed indexing removes partial vectors and newly-created
transcript output. Audio evidence carries `start_seconds` and `end_seconds`
through retrieval, citations, Process, and the native player.

The graph can be built explicitly:

For an isolated local rebuild check, run:

```text
uv run python scripts/smoke_clean_runtime.py
```

It creates a temporary SQLite database, indexes text and fake timestamped
audio with temporary Chroma, builds the fake evidence graph, exercises RAG Lab
retrieval, and checks audio vector cleanup. The runtime is disposable and is
not the normal project database.

For the opt-in real audio path, provide a short spoken fixture:

```text
uv run python scripts/smoke_audio_rag.py C:/path/to/short-spoken.wav
```

This uses an isolated runtime and reports transcription, embedding, generation,
verification, retrieved timestamp, and citation counts without touching the
normal project database or Chroma directory.

The final real-provider smoke used a generated 24.892-second WAV, produced five
timestamped segments, indexed one audio chunk, and answered a later question
with “17 days” and citation E1 covering `00:00–00:24.892`. The original audio
was not attached to that later question.

Build the local graph explicitly:

```text
uv run python manage.py build_knowledge_graph --kb sam-di-vietnam --provider=fake
uv run python manage.py build_knowledge_graph --kb sam-di-vietnam --provider=real
```

The graph is SQLite-backed, bounded, generic, and evidence-backed. It is an
experiment used by `/lab/`, not a fourth Balanced/Strict/Hybrid mode. The
builder stages extraction before replacing the selected KB graph. Tests use
`FakeGraphExtractionProvider`; they never call Gemini.

The composer’s plus button follows the compact AI Studio visual language but
only exposes implemented actions. Current-turn uploads remain image/PDF
context; reusable audio belongs to Knowledge ingestion.
