---
type: llm
tags: [failure-modes, retries, classify, ops]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py", "src/copilot/nodes/classify.py"]
---

# Defenses — Shipped

- **Retry policy** — 3 attempts, linear backoff, retries 429/5xx/connection/
  malformed only; 402/401 never retried. Full detail in
  [[wiki/llm/provider-and-models/retry-policy]].
- **`MalformedCompletionError` guard** — turns a `choices=None` `TypeError` into a
  typed, retryable error.
- **Exception-type-only logging** — after a swallowed 402 hid an outage for hours,
  error logs carry the exception *type*, never message bodies or keys.
- **`COPILOT_MAX_TOKENS`** — lets an operator sit under a low affordability ceiling.
- **Dedicated classify token budget** — `COPILOT_CLASSIFY_MAX_TOKENS` (default 64)
  caps the classify call *separately* from the answer budget, so routing keeps
  working after answers start hitting 402. Deliberately **64, not ~10**: it must
  fit `category` + `action_name` + `action_args` — a too-small cap on a
  JSON-producing call is a silent correctness bug (lesson (e)).
- **Greeting short-circuit** — see
  [[wiki/llm/failure-modes/greeting-short-circuit]].

Part of [[wiki/llm/failure-modes]].
