# Scope

## Objective

Build a small educational application that demonstrates and explains:

- LLM chat;
- document retrieval and embeddings;
- vector search and grounding;
- citations and hallucination reduction;
- multimodal input;
- optional current-web grounding;
- evaluation;
- GraphRAG concepts as bonus work.

## Four-day limit

Keep the baseline small, explicit, and understandable. It should use Django,
SQLite, local persistent Chroma, and Gemini without enterprise infrastructure.

## Must-have final project

- Working Gemini chat.
- Explicit model selection between development and demo models.
- Knowledge upload and local Chroma RAG.
- Grounded answers with citations.
- Abstention when evidence is insufficient.
- Hallucination evaluation.
- Understandable server-driven UI.

## Nice-to-have

- Google Search grounding.
- Audio file input.
- Codex generation backup experiment.
- GraphRAG spike or comparison.

## Non-goals

- Production authentication, deployment, or multi-tenancy.
- Google OAuth or application-user OAuth.
- PostgreSQL, pgvector, Redis, Celery, Docker, or Kubernetes.
- REST/SPA frameworks, WebSockets, MCP, or agent tool calling.
- Multiple production LLM providers.
- Google Drive, YouTube, Maps, camera, or microphone integrations.
- External tracing platforms or elaborate observability.
- Sensitive or confidential data.
