---
type: llm
tags: [retries, openrouter]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py"]
---

# Retry Policy

> **Note:** this retry policy ships with **round 5** and is currently on disk
> **uncommitted** (`git status` shows `src/copilot/llm.py` modified).

`chat_completion` retries up to `_MAX_ATTEMPTS = 3` (1 call + 2 retries,
`llm.py:17`) with **linear backoff** `_BACKOFF_SECONDS * attempt` (0.5 s, then
1.0 s; `llm.py:18`). `_is_retryable` (`llm.py:47`) retries only:

- `MalformedCompletionError` — raised (`llm.py:21`) when a response has no
  `choices` (a flaky free provider route returns `choices=None`, which would
  otherwise `TypeError` on indexing);
- `openai.APIConnectionError` / `openai.APITimeoutError`;
- an exception whose `status_code` is in
  `_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504, 524}`.

**Deterministic failures are never retried** — a `402` (credit/affordability
ceiling) or `401` (auth) raises immediately, because retrying a spent or unfunded
key just burns latency. If all attempts are exhausted the last exception
propagates.

Part of [[wiki/llm/provider-and-models]].
