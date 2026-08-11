# Architecture

GroundedChat is intentionally server-driven. This document distinguishes the
initial foundation from the later homework features.

## Implemented now

```text
Browser
  |
  v
Django Templates
  |
  v
Django
  |
  v
SQLite
```

The frontend enhancement foundation is:

```text
HTMX + Alpine.js + Tailwind CSS
```

The root page is a Django-rendered template. HTMX and Alpine are bundled and
ready, but no chat interaction exists yet.

## Planned

```text
Browser
  |
  v
Django
  |-- Chat
  |-- Knowledge
  `-- RagService
        |-- LangChain utilities
        |-- Gemini embeddings
        |-- Chroma
        |-- retrieval
        |-- grounded generation
        `-- verifier
              |
              v
          Gemini API
```

The future RAG flow must remain visible:

```text
question -> retrieve -> relevance check -> grounded context
         -> generate -> verify -> answer + citations
```

LangChain may supply documents, splitters, embeddings, Chroma adapters, and
retriever utilities. It must not turn the homework's important behavior into
an unexplained one-line chain.

## Data ownership

- **SQLite** -> normal application data such as conversations, messages,
  uploaded-document metadata, and appropriate application settings.
- **Chroma** -> future vectorized knowledge chunks and embeddings, persisted
  locally under `data/chroma/` by default.

SQLite is not vector storage.

## Two future file flows

An ad-hoc chat attachment will eventually provide direct multimodal context to
Gemini for one conversation turn. A knowledge-base upload will instead go
through extraction, chunking, embedding, and Chroma persistence. These are
different flows and should not be conflated.

## Frontend boundary

Django returns HTML. HTMX handles normal server interactions returning HTML
fragments. Alpine handles small local browser state. Ky is deferred until a
real structured JSON/API interaction justifies it. No SPA framework is planned.
