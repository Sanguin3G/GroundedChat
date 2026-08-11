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

Visit <http://127.0.0.1:8000/> to see the initialization page.

`uv sync` uses the project-local `.venv` and the Python version selected by
`.python-version`. `npm install` uses `package-lock.json` for the frontend
toolchain.

## Checks and tests

```text
uv run python manage.py check
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

## Frontend development

Regenerate both assets with:

```text
npm run build
```

During active CSS work, use:

```text
npm run css:watch
```

The JavaScript bundle can be watched separately with:

```text
npm run js:watch
```

Source files are in `static/src/`. Generated files in `static/dist/` are
ignored and should be regenerated from source.

## Local data and environment

Create `.env` from `.env.example`. SQLite is stored at `db.sqlite3` and is
ignored by Git. Future Chroma persistence defaults to `data/chroma/` and is
also ignored except for its directory marker. No Gemini API key is needed
until Gemini functionality is implemented; initialization makes no provider
requests.
