# Scope

## Objective

Build a small educational application that demonstrates and explains:

- normal LLM chat;
- document retrieval and embeddings;
- vector search and grounding;
- citations and hallucination reduction;
- multimodal input;
- optional current-web grounding;
- evaluation;
- GraphRAG concepts as bonus work.

## Four-day limit

Keep the baseline small, explicit, and understandable. Use Django, SQLite,
local persistent Chroma, and Gemini without enterprise infrastructure.

## Must-have final project

- persistent Gemini chat with explicit model choice;
- knowledge upload and local Chroma RAG;
- grounded answers with knowledge citations;
- abstention when evidence is insufficient;
- measurable hallucination comparison;
- understandable server-driven UI.

## Roadmap

- **Day 1:** persistent multimodal Gemini chat and redesigned workspace.
- **Day 1.75:** server-rendered interaction foundation, smart scrolling,
  composer QoL, targeted HTMX updates, Alpine coordination, and browser
  regression verification.
- **Day 2:** knowledge ingestion, Gemini Embedding 2, Chroma, and basic RAG.
- **Day 2.5:** retrieval threshold, simple reranking/MMR, citations, and abstention.
- **Day 3:** hallucination verifier and evaluation benchmark.
- **Day 3.5:** optional Codex fallback, YouTube, audio, local video, streaming polish,
  GraphRAG investigation, Google Search if available, and visual polish.
- **Final Day 4:** freeze, bug fixes, documentation, and demo preparation.

## Nice-to-have

- Google Search grounding;
- audio file input;
- Codex generation backup experiment;
- GraphRAG spike or comparison.

## Non-goals

Production authentication, deployment, multi-tenancy, PostgreSQL, pgvector,
Redis, Celery, Docker, Kubernetes, REST/SPA frameworks, WebSockets, MCP,
agent tool calling, multiple production LLM providers, external tracing,
Google Drive, Maps, YouTube as a core feature, camera, microphone, sensitive
data, and enterprise observability.
