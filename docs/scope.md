# Scope

## Objective

Build a small chat/RAG application demonstrating:

- normal LLM chat;
- document-based retrieval;
- sources and citations;
- explicit hallucination reduction;
- evaluation;
- GraphRAG understanding as bonus work.

## Four-day limit

Keep the project intentionally small, explicit, and explainable. The baseline
must work with Django, SQLite, and local persistent Chroma without depending on
enterprise infrastructure.

## Must-have end state

By completion, the project should have:

- working chat;
- knowledge upload;
- local Chroma RAG;
- grounded answers;
- citations;
- refusal when evidence is insufficient;
- measurable hallucination comparison;
- an understandable UI.

## Bonus

- GraphRAG spike or comparison explaining how graph retrieval differs from
  vector retrieval.

## Non-goals

- production authentication or deployment;
- multi-tenancy;
- a full agent platform;
- multi-provider support;
- enterprise observability;
- complex background processing;
- a SPA frontend;
- real sensitive or confidential data.
