# Architecture

GroundedChat is a server-driven Django modular monolith. Current behavior is
separated from future RAG work below.

## Implemented now

```text
config/
    Django settings, root URLs, ASGI, WSGI

groundedchat/
    apps/chat          Conversation, Message, MessageAttachment, chat views
    apps/knowledge     reserved feature boundary; no RAG behavior yet
    templates          shared base template
    static             first-party CSS/JS source and generated assets

Browser
   |
   +-- Django Templates
   +-- HTMX
   +-- Alpine.js
        |
        v
       Django
        |
        +-- chat workflow -> SQLite
        |
        +-- GenerationProvider
                |
                v
        GeminiGenerationProvider -> Gemini API
```

The workbench keeps its outer DOM mounted during ordinary interactions:

```text
#app-shell
    +-- conversation sidebar region
    +-- conversation region
    |       +-- stable #message-scroll
    |       |       +-- replaceable #message-list
    |       |       +-- latest-message sentinel
    |       +-- stable composer region
    +-- settings region
    +-- notification region
```

HTMX selects the primary HTML region that changed and uses narrow out-of-band
updates for independent sidebar, header, settings, or alert changes. Alpine
owns transient scroll, focus, draft, attachment-chip, Process, loading, and
notification state. Django remains canonical for conversations, messages,
settings, and generated metadata. Ky remains a future boundary for a genuine
structured JSON or streaming interaction; it is not needed for normal HTML
responses.

SQLite stores conversations, messages, attachment metadata, and generation
metadata. Local uploads live under `data/media/`. The app has a three-pane
workbench, explicit model/thinking settings, local titles, safe Markdown, and
an inspectable Process panel.

Day 1 attachments are immediate multimodal prompt context:

```text
image / PDF -> Gemini multimodal request
```

They are not chunked, embedded, indexed, or retrieved.

## Planned

```text
Knowledge file
    -> extract -> chunk -> Gemini Embedding 2 @ 768
    -> Chroma -> retrieve -> grounded generation -> sources
```

Chroma will own future reusable vector knowledge. It is not a replacement for
SQLite and is not used by the current product path. The planned RAG flow must
remain explicit:

```text
question -> retrieve -> relevance check -> grounded context
         -> generate -> verify -> answer + citations
```

Google Search grounding is a separate optional web-source flow and must never
silently replace local retrieval. Codex/ChatGPT authentication is a future
provider experiment, not a current dependency.

## Organization rule

Use normal Django files first. `chat/services/generation.py` exists because
generation coordinates persistence, attachments, and an external provider.
`chat/providers/` exists because Gemini is a real external integration. No
repository wrappers, DI container, or generic architecture layers are used.
