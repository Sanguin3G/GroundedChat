# Architecture

GroundedChat is intentionally server-driven. This document separates the
verified foundation from planned product behavior.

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

Frontend foundation:

```text
HTMX + Alpine.js + Tailwind CSS
```

External provider configuration and a development smoke utility exist, but no
real product AI flow exists yet.

## Planned

```text
                        GroundedChat
                             |
                     Chat orchestration
                             |
              +--------------+--------------+
              |                             |
         Generation                      Knowledge
              |                             |
              v                             v
       Gemini Provider                RagService
       |-- Flash-Lite                       |-- extraction
       `-- 3.6 Flash                        |-- chunking
              |                             |-- Embedding 2
              |                             |-- Chroma
              |                             `-- retrieval
              |
              |-- optional Google Search
              `-- direct multimodal attachments
```

Later optional provider:

```text
Generation provider
|-- Gemini
`-- Codex App Server / ChatGPT OAuth
```

The future RAG flow must stay visible:

```text
question -> retrieve -> relevance check -> grounded context
         -> generate -> verify -> answer + citations
```

## Data and source ownership

- **SQLite** -> normal application state: conversations, messages, document
  metadata, generation metadata, and appropriate settings.
- **Chroma** -> vectorized reusable knowledge chunks and embeddings.
- **Ad-hoc attachment** -> direct multimodal Gemini context for one prompt;
  this is not RAG.
- **Knowledge ingestion** -> extraction, normalization, chunking, embedding,
  and Chroma persistence; this is the RAG path.
- **RAG grounding** and **Google Search grounding** remain distinct source
  types and must not be silently merged.

Embedding model and dimensionality are index invariants. Changing either
requires rebuilding the vector index.

## Frontend boundary

Django returns HTML. HTMX handles HTML-returning interactions. Alpine handles
small local browser state. Ky remains deferred until a real structured
JSON/API interaction appears. No SPA framework is planned.
