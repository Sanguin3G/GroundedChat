# Local development

Commands target Windows (PowerShell or PyCharm's terminal).

## First run

```text
uv sync
npm install
copy .env.example .env
uv run python manage.py migrate
npm run build
uv run python manage.py runserver
```

Open <http://127.0.0.1:8000/>. The app starts without a Gemini key; answers
need `GEMINI_API_KEY` in `.env`. Never paste the key into source, templates,
JavaScript, logs, screenshots, or fixtures.

## Offline mode (no key, no quota)

Set `GROUNDEDCHAT_FAKE_PROVIDER=true` in `.env`. Generation, verification,
embeddings, transcription, and search then use the deterministic fakes in
`knowledge/services/fake_runtime.py` and `chat/providers/fake.py`; retrieval
searches the tracked sample corpus directly. Seed and build graphs offline:

```text
uv run python manage.py seed_demo_knowledge --provider=fake
uv run python manage.py build_knowledge_graph --kb sam-di-vietnam --provider=fake
```

## Local data

| Path | Contents |
|---|---|
| `data/db.sqlite3` | Conversations, settings, knowledge metadata, graph |
| `data/media/` | Chat attachments, knowledge files, transcript sidecars |
| `data/chroma/` | One vector collection per knowledge base |
| `data/evaluation/` | Evaluator checkpoints and reports |

All of `data/` and `.env` are Git-ignored. The embedding contract is
`gemini-embedding-2` at 768 dimensions; changing it requires re-indexing.

## Checks

```text
uv run python manage.py check
uv run python manage.py makemigrations --check --dry-run
uv run pytest
uv run ruff check .
uv run ruff format --check .
npm run build
```

Tests never call Gemini or touch `data/`: the root `conftest.py` points media
and Chroma at a temporary directory and indexes synchronously, and the shared
test doubles live in `groundedchat/testing.py`.

## Demo knowledge corpus

`samples/knowledge/<base>/manifest.json` lists each document with its title,
version, effective date, authority rank, and scope. PDFs and recordings are
tracked as binaries next to their sources (`*.source.md`, `*.transcript.json`)
so the offline seed and fake search can read them without extraction or
transcription calls.

```text
uv run python manage.py seed_demo_knowledge
uv run python manage.py seed_demo_knowledge --base macrosoft-vietnam
```

The real seed uses Gemini Embedding 2 (and transcription for audio). It is
never run by migrations, startup, or pytest, and it skips documents that are
already ready.

## Grounding evaluation

Cases live in `evaluation/cases/groundedchat_v1.yaml`. Start with the
quota-free run:

```text
uv run python manage.py evaluate_grounding --provider=fake --split=all --mode=all
```

Real runs are sequential, use Flash-Lite with Low thinking, and keep Search,
attachments, and Explore off:

```text
uv run python manage.py evaluate_grounding --provider=real --split=calibration --mode=all --max-rpm=12 --output=data/evaluation/real-baseline.json --verify=off
uv run python manage.py evaluate_grounding --provider=real --split=calibration --mode=all --max-rpm=12 --output=data/evaluation/real-calibration.json --verify=on
uv run python manage.py compare_grounding --baseline=data/evaluation/real-baseline.json --after=data/evaluation/real-calibration.json --output=data/evaluation/real-calibration-comparison.md
uv run python manage.py evaluate_grounding --provider=real --split=holdout --mode=all --max-rpm=12 --output=data/evaluation/real-holdout.json --verify=on
```

Run the holdout only after calibration decisions are frozen, and never retune
against holdout failures. `--resume` continues a checkpoint without repeating
finished `(case, mode)` pairs. Reports contain metrics, flags, call counts,
token usage, and latency, never credentials or hidden reasoning.

## Frontend

Source is in `groundedchat/static/src/`; `static/dist/` is generated.

```text
npm run build
npm run css:watch
npm run js:watch
```

- HTMX returns HTML for server interactions; the outer `#app-shell` stays
  mounted and responses target the smallest region (settings saves return only
  `chat/partials/settings_update.html`).
- Alpine components are registered with `Alpine.data()` in `app.js` and own
  only transient state: scroll, drafts, focus, drawers, attachments, timers.
- Session storage keys: `groundedchat:sidebar:sections:v2`,
  `groundedchat:conversation:<id>:process-open`, and
  `groundedchat:knowledge:expanded`.
- Ky is not installed; add it only for a real structured-JSON need.

For browser checks use the fake-provider server and keep screenshots and
browser profiles outside the repository.

### README screenshots

The images in `docs/images/` come from `scripts/readme_screenshots.mjs`, which
drives headless Edge through the DevTools protocol with no npm packages
(set `EDGE_PATH` if Edge lives elsewhere). Run it against a freshly seeded
offline server with no chats, because it creates three and the hero shot shows
the sidebar:

```text
uv run python manage.py seed_demo_knowledge --provider=fake
uv run python manage.py build_knowledge_graph --kb sam-di-vietnam --provider=fake
uv run python manage.py runserver
node scripts/readme_screenshots.mjs http://127.0.0.1:8000 docs/images
```

In offline mode the answer quotes the best-matching evidence sentences and
cites them, so the screenshots show real corpus text, not placeholder text.

## Provider smoke checks (opt-in, uses quota)

```text
uv run python scripts/smoke_gemini.py
uv run python scripts/smoke_gemini.py --search
uv run python scripts/smoke_audio_rag.py C:/path/to/short-spoken.wav
```

`smoke_gemini.py` makes one generation and one embedding call;
`smoke_audio_rag.py` runs transcription through a cited answer in a disposable
runtime. The quota-free `scripts/smoke_clean_runtime.py` rebuilds text, audio,
graph, and RAG Lab retrieval in a temporary runtime. None of these belong in
pytest or CI. Inspect Codex only with `codex --version` and
`codex login status`; never read its tokens.

## Audio and graph

```text
audio upload -> timestamped transcript sidecar -> timestamp chunks -> embeddings -> Chroma
```

Reindexing reuses a valid transcript; failed indexing removes partial vectors
and any newly created transcript. Timestamps travel through retrieval,
citations, the Process panel, and the player.

```text
uv run python manage.py build_knowledge_graph --kb sam-di-vietnam --provider=real
```

The graph is SQLite-backed and every edge cites a document and chunk. It powers
`/lab/` and is an experiment, not a fourth trust mode.
