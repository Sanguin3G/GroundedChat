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
    apps/evaluation checkpointed benchmark and report tooling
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

Every external integration is resolved through one factory:
`get_generation_provider`, `get_verification_provider`,
`get_embedding_provider`, `get_transcription_provider`, and
`get_search_store`. With `GROUNDEDCHAT_FAKE_PROVIDER=true` they return the
deterministic fakes, and search reads the tracked sample corpus instead of
Chroma. The supported models and their thinking levels are one registry,
`GEMINI_MODELS` in `chat/providers/__init__.py`; model-field choices,
settings validation, and the thinking control all derive from it.

The outer workbench remains mounted during normal HTMX actions. The message
viewport, composer, settings, sidebar, and notification regions are stable;
the message list and other narrow regions are replaceable. Small OOB swaps
keep independent regions synchronized without replacing `#app-shell`.

The Knowledge sidebar separates temporary current-turn attachments from
persistent Knowledge Source management. Each KnowledgeBase card owns its Add
source form; upload, reindex, and delete actions return only the inner
`#knowledge-region`, while source inspection loads a bounded inspector into
the selected document row. Message copy/edit/retry actions are also scoped to
the message list: editing populates the existing composer, while retry
regenerates one assistant answer in place. The surrounding conversation,
composer, settings, and disclosure state stay mounted.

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
  -> validate, save as Processing, return the panel at once
  -> (background thread after commit; the row polls every 2 s)
  -> extract PDF/TXT/Markdown
  -> normalize
  -> split into chunks labelled with their nearest heading
  -> Gemini Embedding 2 @ 768 dimensions
  -> one isolated Chroma collection per KnowledgeBase

question
  -> query embedding
  -> selected collection only
  -> Balanced, Strict, or Hybrid retrieval
  -> evidence IDs E1, E2, ...
  -> structured grounded Gemini generation
  -> local structural citation validation
  -> claim-level grounding verifier
  -> at most one mode-specific repair
  -> grounded answer, safe partial answer, or abstention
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
local citation validation, and claim-level verification. Balanced preserves
supported content and can return a repaired partial answer. Strict repairs once
and fails closed if company claims remain unsupported. Hybrid verifies every
company-specific claim while keeping clearly separated general context allowed.
The verifier receives only the question, selected base, retained evidence,
metadata, answer, status, and citations; it never receives hidden reasoning.

Generation, citation checks, and verification for one request live in
`generation.answer_request`, which both the chat view and the evaluator call;
the evidence handed to the prompt comes from `generation.grounding_payload`.
Provider failures are persisted as an error turn that Retry regenerates in
place. Retrieval thresholds and candidate budgets are centralized and
calibrated with `evaluation/cases/groundedchat_v1.yaml`; the evaluator is
developer-only tooling, not another runtime path.

Raw embedding vectors never enter SQLite. Chroma collection metadata records
the knowledge-base identity, embedding model, dimensions, cosine metric, and
schema version. A model/dimension mismatch is an explicit index-contract
error and requires re-indexing.

## Boundaries

Chat attachments are immediate current-turn Gemini multimodal context and are
never indexed. Knowledge documents are reusable sources and are never silently
sent as chat attachments.

Google Search grounding is a separate optional web-source capability and is
off. It cannot rescue a selected knowledge base. Audio knowledge, the
lightweight evidence graph, and RAG Lab are implemented. Search execution, Codex, streaming, video/YouTube, agents, and full GraphRAG
remain deferred.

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

Process details stay as native
`details`/`summary` disclosures keyed by message ID. Sidebar Conversations and
Knowledge sections use the same local disclosure pattern. Both sections start
open and use proportional flex space; their conversation/knowledge lists are
the actual scroll containers, so long content cannot overlap the sibling
section or footer. Closing one section reallocates its space to the other.
Run Settings auto-persist on control change through `RunSettingsForm`. The
HTMX response is `settings_update.html`, which contains only the fragments a
setting can change (status, thinking control, knowledge controls,
capabilities, composer summary, empty state); it never replaces the settings
pane or message list. Requests use `queue last`, and the
server normalizes only direct dependencies. Below the wide desktop breakpoint,
the settings pane becomes a right-side drawer; on phones the sidebar becomes
a left-side drawer.

Audio knowledge follows the same selected-KB boundary:

```text
audio upload -> timestamped transcription -> transcript sidecar
  -> timestamp-aware chunks -> Gemini Embedding 2 @ 768
  -> selected Chroma collection -> normal retrieval / citation / verification
```

The persistent source UI accepts PDF, TXT, MD, MP3, WAV, and M4A according to
the same server-side validation used by ingestion. Current-turn attachments
remain a separate composer action and are sent directly with that one message.

The experimental RAG Lab adds a separate evidence path rather than a fourth
trust mode: vector seeds -> bounded one-hop SQLite graph expansion ->
evidence-backed nodes and edges -> inspectable comparison.

## Known limitations

This is a local, single-user educational application. SQLite, local uploads,
and Chroma are not production storage boundaries; background indexing is an
in-process thread rather than a job queue; the
verifier is probabilistic and adds latency; audio quality depends on the input
and transcription model; and the graph path is an experiment whose results
must be compared honestly with direct vector retrieval. OCR, Search grounding,
streaming, video/YouTube, authentication, deployment, and the Research Agent
are intentionally deferred.
