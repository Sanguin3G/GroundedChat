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

All runtime data and `.env` are Git-ignored. No Day 1 product flow creates
Chroma collections or calls Gemini Embedding 2.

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

## Frontend

Source is under `groundedchat/static/src/`; generated assets are under
`groundedchat/static/dist/` and are regenerated rather than committed.

```text
npm run build
npm run css:watch
npm run js:watch
```

HTMX handles HTML-returning server interactions. Alpine handles local state
such as Process expansion, attachment chips, scrolling, drafts, focus,
request feedback, and the system/dark/light theme choice. Ky remains
intentionally deferred until a real structured JSON or streaming use case
exists. The outer workbench should remain mounted; ordinary HTMX actions
should target smaller regions rather than replacing `#app-shell`.

For browser interaction verification, use Microsoft Edge with Playwright. The
Day 1.75 browser checks use deterministic mocked responses and must not consume
Gemini quota. Verify long-chat scrolling, Jump to latest, settings scroll
preservation, draft restoration, Process expansion, and narrow viewport
behavior. Keep temporary Playwright artifacts outside the repository.

## Provider smoke checks

The development smoke utility is opt-in:

```text
uv run python scripts/smoke_gemini.py
uv run python scripts/smoke_gemini.py --search
```

The first command uses one Flash-Lite generation call and one Embedding 2
call. The Search probe is a separate one-request capability check. Neither
uses the 3.6 model and neither belongs in pytest or CI.

Inspect Codex manually with `codex --version` and `codex login status`; do not
read or copy authentication tokens.
