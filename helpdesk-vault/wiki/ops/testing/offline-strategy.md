---
type: ops
tags: [ops, testing, pytest]
updated: 2026-07-16
status: current
sources: ["tests/conftest.py", "tests/test_pg_integration.py"]
---

# Offline Strategy

The whole backend suite runs without network or API keys:

- **`FakeEmbedder`** (`tests/conftest.py`) — an offline bag-of-words hashing
  embedder. Chunks that share keywords with the query score highest, and results
  are reproducible, so top-K assertions are deterministic. It replaces the real
  fastembed model and also provides temp KB fixtures. See
  [[wiki/knowledge/rag-pipeline]].
- **Prompt-dispatching LLM mocks** — the critic and graph tests inject a mock LLM
  that returns canned responses keyed on the prompt, so classify → generate →
  evaluate flows run without a real model.
- **Postgres integration tests skip** without a reachable `DATABASE_URL`
  (`tests/test_pg_integration.py`) — the suite is green on a bare
  `pip install -e ".[dev]"`, and the pg path is exercised under compose.

Part of [[wiki/ops/testing]].
