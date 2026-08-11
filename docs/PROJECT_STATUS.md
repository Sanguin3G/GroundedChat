# GroundedChat Project Status

## Last verified

2026-08-11. Day 1.75 interaction foundation, Django checks, migration drift,
15 quota-free tests, Ruff, frontend build, and Microsoft Edge Playwright
verification were completed. Gemini credentials were not printed or used by
the browser regression tests.

## Current milestone

Day 1.75 — server-rendered chat interaction foundation and QoL.

## Implemented

- Cookiecutter-inspired first-party package under `groundedchat/`.
- `groundedchat.apps.chat` and `groundedchat.apps.knowledge` feature boundaries.
- Shared templates/static moved beneath `groundedchat/`.
- SQLite moved to `data/db.sqlite3`; local uploads use `data/media/`.
- `Conversation`, `Message`, and `MessageAttachment` models with migration.
- Multiple local conversations, switching, local titles, and persisted settings.
- Small `GenerationProvider` contract and direct `GeminiGenerationProvider`.
- Explicit Flash-Lite/3.6 model selection and default/minimal/low/medium/high thinking choices.
- Provider-returned thought-summary handling without claiming to show hidden chain-of-thought.
- Text, PNG, JPEG, WEBP, and PDF ad-hoc attachments with a 15 MB per-file limit.
- Safe server-side Markdown rendering with arbitrary HTML/unsafe links removed.
- Three-pane workbench, Process panel, loading/error states, and system/dark/light theme control.
- HTMX server interactions and Alpine local UI state; Ky remains deferred.
- Stable workbench/message/composer/settings region boundaries for targeted HTMX updates.
- Smart Latest scrolling, Jump to latest, stable message anchors, and viewport preservation.
- Alpine chat/composer coordination for focus, request state, textarea resizing, attachment chips, and per-conversation drafts.
- Narrow HTMX selection/OOB updates without routine whole-workbench replacement.
- Conversation navigation with HTMX URL/history attributes and synchronized sidebar/settings regions.
- Client-side attachment size/type checks matching the 15 MB server limit, with Edge verification of chip display and removal.
- Edge Playwright regression verification with deterministic mocked message responses and inspected screenshots.
- Quota-free fake-provider tests and updated engineering documentation.

## External provider status

### Gemini

- Safe local `GEMINI_API_KEY` detected: YES (presence only; value not printed).
- Flash-Lite text smoke: PASS.
- Flash-Lite thought-summary probe: PASS request; NOT RETURNED by provider.
- Flash-Lite image smoke: PASS.
- Flash-Lite PDF smoke: PASS.
- Gemini 3.6 explicit demo smoke: PASS; one request.
- Day 1 real Gemini generation calls: approximately 5.
- Search grounding: unavailable from the recorded Day 0.5 probe (429 `RESOURCE_EXHAUSTED`);
  no Day 1 Search call was made.

### Codex

- CLI available and logged in using ChatGPT.
- Tokens inspected or copied: NO.
- Codex provider: not implemented.

## Not implemented yet

- Knowledge upload and document ingestion.
- Extraction, chunking, Embedding 2 product calls, Chroma indexing, or retrieval.
- RAG, knowledge citations, reranking, hallucination controls, or evaluator.
- Search-grounded application behavior.
- Codex provider, audio, video, YouTube, camera, microphone, or GraphRAG.
- Authentication, deployment, or answer streaming.

## Planned next milestone

Day 2: knowledge upload → extraction → chunking → Gemini Embedding 2 at 768
dimensions → Chroma → retrieval → grounded answer with knowledge sources.

## Known limitations

- Local development only; SQLite and local media are not production storage.
- No authentication or multi-user ownership.
- Search grounding is currently unavailable for this account/quota state.
- Attachments are immediate context for their submitted turn, not reusable knowledge.
- Browser regression coverage currently uses Microsoft Edge through Playwright.

## Verification matrix

| Check | Result |
| --- | --- |
| Python 3.14 | PASS — 3.14.5 |
| `uv sync` / dependency resolution | PASS — uv resolution completed after Day 1 additions |
| Django check | PASS |
| migrations | PASS — `chat.0001_initial` applied |
| pytest | PASS — 15 passed; no network calls |
| Ruff lint | PASS |
| Ruff format check | PASS |
| npm build | PASS |
| root HTTP render | PASS — HTTP 200 |
| CSS/JS static assets | PASS — HTTP 200 |
| three-pane/theme markup | PASS — HTTP smoke inspection |
| Gemini Flash-Lite text | PASS |
| Gemini thought summary | NOT RETURNED |
| Gemini image | PASS |
| Gemini PDF | PASS |
| Gemini 3.6 | PASS — one explicit request |
| Search grounding | NOT RUN in Day 1; prior Day 0.5 probe failed 429 |
| Codex auth status | PASS — logged in using ChatGPT |
| `git diff --check` | PASS |
| Playwright Edge long-chat scroll | PASS — message viewport 432 px high with 3213 px content; Jump to latest reached the bottom |
| Playwright Edge Send/settings/Process/draft checks | PASS — mocked Send, settings preserved scroll, Process preserved scroll, draft restored |
| Playwright Edge attachment chip/remove check | PASS — valid PDF chip displayed and removed locally |
| Playwright Edge narrow viewport | PASS — composer and message content remained reachable |
| Playwright Edge console errors | PASS — 0 application errors |
| Playwright Edge browser history with multiple conversations | NOT RUN — local verification database contained one conversation |
