---
type: knowledge
tags: [rag, abstain]
updated: 2026-07-16
status: current
sources: ["src/copilot/knowledge/__init__.py"]
---

# Retrieval-driven abstention

`knowledge/__init__.py` re-exports the public surface and defines `ABSTAIN_ANSWER`
(`__init__.py:20`):

> "I don't have enough information in the knowledge base to answer that. Please contact support
> for help."

This exact string is returned in two cases: (a) `retrieve_node` gets an empty or
entirely-below-`KB_MIN_SCORE` result set and abstains **before any LLM call**, and (b)
`generate_node` runs but emits the `<ABSTAIN>` sentinel because the retrieved context can't
answer.

Because retrieval abstains deterministically, an **empty corpus produces an *answered* abstain**
— not a `needs_clarification` — a key diagnostic when triaging [[wiki/llm/failure-modes]].

See [[wiki/concepts/abstain-and-critic]] for the two-layer abstain and bounded critic loop.

Back to [[wiki/knowledge/rag-pipeline]].
