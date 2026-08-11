# Local development

These commands target Windows and PyCharm's terminal.

## First run

```text
uv sync
npm install
copy .env.example .env
uv run python manage.py migrate
npm run build
uv run python manage.py runserver
```

Visit <http://127.0.0.1:8000/> to see the foundation page.

`uv sync` uses the project-local `.venv` and `.python-version`. `npm install`
uses `package-lock.json`. Keep `.env` local and ignored; never paste
`GEMINI_API_KEY` into source, templates, browser JavaScript, logs, screenshots,
or chat attachments.

## Checks and tests

```text
uv run python manage.py check
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

The regular test suite makes no network calls and consumes no Gemini quota.

## Frontend development

```text
npm run build
npm run css:watch
npm run js:watch
```

Source files are in `static/src/`. Generated files in `static/dist/` are
ignored and regenerated from source. Ky is intentionally not installed until
a real JSON-oriented browser interaction requires it.

## Gemini smoke checks

After placing a replacement key in `.env`, run:

```text
uv run python scripts/smoke_gemini.py
```

This makes at most one `gemini-3.5-flash-lite` generation request and one
`gemini-embedding-2` request at 768 dimensions. It never uses the 3.6 model,
does not persist vectors, and is not part of pytest or CI.

Probe Search grounding at most once, only when explicitly desired:

```text
uv run python scripts/smoke_gemini.py --search
```

Search failure due to billing, quota, permissions, or free-tier availability
is recorded as a capability result and does not invalidate local setup.

## Local data and provider tools

SQLite is stored at `db.sqlite3` and ignored by Git. Future Chroma persistence
defaults to `data/chroma/` and is also ignored. Inspect Codex manually with:

```text
codex --version
codex login status
```

Do not read or copy Codex tokens. Codex is a deferred backup provider and is
not required for the Gemini path.
