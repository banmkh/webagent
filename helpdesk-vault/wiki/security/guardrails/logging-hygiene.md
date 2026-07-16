---
type: security
tags: [secrets, logging, redaction, invariants]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/classify.py", "src/copilot/store.py", "src/copilot/config.py", "src/copilot/llm.py"]
---

# Never log secrets

Logging discipline is explicit across the codebase: log the exception **TYPE only**, never the message, when a message could carry sensitive data.

- `classify_node` logs only the exception type on failure — "a silent swallow here once hid a hard 402" from the LLM provider, so the type is preserved even though the body is not.
- The `PgPlanStore` schema bootstrap logs only the exception **type**, because psycopg errors can embed the full DSN and its credentials ([[wiki/architecture/http-api]]).
- `config.py` and `llm.py` both carry standing instructions never to log the API key, the service token, or the messages array. See [[wiki/llm/failure-modes]].

Hub: [[wiki/security/guardrails]]
