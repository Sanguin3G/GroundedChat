# Scope

## Objective

A small educational application that makes these ideas visible:

- ordinary LLM chat and multimodal input;
- embeddings, vector search, and grounding;
- citations, abstention, and hallucination reduction;
- measuring all of the above with a fixed evaluation set;
- graph-based retrieval as a bonus comparison.

Keep it small, explicit, and understandable: Django, SQLite, local persistent
Chroma, and Gemini, without enterprise infrastructure.

## Delivered

- Persistent Gemini chat with explicit model and thinking choice, and
  current-turn image/PDF attachments.
- Isolated knowledge bases with PDF, TXT, Markdown, and audio ingestion.
- Balanced, Strict, and Hybrid grounded answers with citations, a claim
  verifier, one repair, and evidence-based abstention.
- A scope guard against questions about another configured knowledge base.
- Calibration/holdout evaluation with fake and real providers.
- The evidence-backed graph and RAG Lab comparison.
- A server-driven UI that works on desktop and phone.

## Deferred

Google Search-grounded answers, a Codex backup provider, streaming,
video/YouTube, agents, and full GraphRAG. Each would need an explicit decision
to reopen scope.

## Non-goals

Production authentication, deployment, multi-tenancy, PostgreSQL, pgvector,
Redis, Celery, Docker, Kubernetes, REST/SPA frameworks, WebSockets, MCP, agent
tool calling, multiple production LLM providers, external tracing, Google
Drive, Maps, camera, microphone, sensitive data, and enterprise observability.
