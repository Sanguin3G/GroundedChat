# Architecture

GroundedChat is a server-driven Django modular monolith. SQLite owns normal
application/document metadata; Chroma owns vectorized knowledge chunks.

## Implemented now

```text
config/
    Django settings, URLs, ASGI, WSGI

groundedchat/
    apps/chat       conversations, messages, generation
    apps/knowledge  knowledge bases, documents, ingestion, retrieval
    templates       shared templates
    static          first-party CSS/JS source and generated assets

Browser
   |
   +-- Django Templates
   +-- HTMX       targeted HTML updates
   +-- Alpine.js  transient browser state
        |
        v
       Django
        |
        +-- Chat workflow ------------------------> SQLite
        |       Conversation / Message / metadata
        |
        +-- Knowledge workflow
        |       KnowledgeBase / KnowledgeDocument -> SQLite
        |       extracted chunks + embeddings ----> Chroma
        |
        +-- GenerationProvider -> Gemini API
```

The outer workbench remains mounted during normal HTMX actions. The message
viewport, composer, settings, sidebar, and notification regions are stable;
the message list and other narrow regions are replaceable. Small OOB swaps
keep independent regions synchronized without replacing `#app-shell`.

Django is canonical for conversations, messages, settings, documents, and
grounding metadata. Alpine owns only transient scroll, focus, draft,
attachment-chip, Process, loading, notification, and theme state. Ky is not
installed; it remains reserved for a genuine structured JSON or streaming
boundary.

Conversation lifecycle state is also server truth: `is_pinned` controls active
sidebar ordering and `archived_at` hides/restores conversations without
deleting their messages or grounding metadata. Pin/archive/delete actions
update the sidebar through targeted HTMX responses. Current-chat archive and
delete intentionally navigate to another active conversation so the workbench
always has a usable center pane.

## Knowledge and generation flows

Normal Gemini mode:

```text
question -> Gemini generation -> persisted Message
```

Selected knowledge-base mode:

```text
upload
  -> validate
  -> extract PDF/TXT/Markdown
  -> normalize
  -> split into chunks
  -> Gemini Embedding 2 @ 768 dimensions
  -> one isolated Chroma collection per KnowledgeBase

question
  -> query embedding
  -> selected collection only
  -> Balanced, Strict, or Hybrid retrieval
  -> evidence IDs E1, E2, ...
  -> structured grounded Gemini generation
  -> citation validation
  -> grounded answer or abstention
  -> persisted Message + retrieval diagnostics
```

Knowledge Source is the top-level switch. `None — General Gemini` is RAG off:
there is no query embedding, Chroma retrieval, knowledge citation, mode, or
Explore behavior. A selected KnowledgeBase activates exactly one knowledge
mode: Balanced favors broad grounded synthesis, Strict applies the stronger
evidence-first gate, and Hybrid permits clearly separated general-domain
context while still requiring knowledge evidence for every company-specific
claim. Explore is an optional modifier for Balanced and Hybrid only.

All three modes use the visible retrieval stages: candidate retrieval,
relevance gating, MMR-style diversity, retained evidence, grounded generation,
and citation validation. The mode-specific thresholds and candidate budgets
are configurable; Day 3 evaluation will tune them against the fictional
corpora rather than treating a single score as universal.

Raw embedding vectors never enter SQLite. Chroma collection metadata records
the knowledge-base identity, embedding model, dimensions, cosine metric, and
schema version. A model/dimension mismatch is an explicit index-contract
error and requires re-indexing.

## Boundaries

Day 1 chat attachments remain immediate current-turn Gemini multimodal
context. They are not indexed. Day 2 knowledge documents are reusable,
extractable text sources and are not silently sent as chat attachments.

Google Search grounding is a separate optional web-source capability and is
off. It cannot rescue a selected knowledge base. Post-generation claim
verification, evaluation, Search execution, Codex, streaming, and GraphRAG
remain Day 3 or later work.

Permanent conversation deletion removes local ad-hoc chat attachment files;
it does not remove reusable knowledge documents or Chroma collections.

Normal Django conventions remain primary. Knowledge services exist because
extraction, chunking, embeddings, indexing, and retrieval are substantial
workflows. Providers exist only for external Gemini integration; there are no
ORM repositories, DI containers, or Clean Architecture layers.

Generated exploration starter questions are cached on each KnowledgeBase and
follow-up questions are returned in the same grounded generation response.
Conversation rename state and Knowledge-pane expansion are separate from
canonical selected-source state: the former is persisted/transient UI state,
while the latter determines retrieval routing.

Day 2.5 interaction refinements keep Process details as native
`details`/`summary` disclosures keyed by message ID. Sidebar Conversations and
Knowledge sections use the same local disclosure pattern. Both sections start
open and use proportional flex space; their conversation/knowledge lists are
the actual scroll containers, so long content cannot overlap the sibling
section or footer. Closing one section reallocates its space to the other.
Settings use a local dirty snapshot and an explicit submit. The save response
targets only a small status fragment plus the dependent controls and composer
summary; it never replaces the settings pane or message list. Below the wide
desktop breakpoint, the existing settings pane becomes a right-side drawer
rather than disappearing.
