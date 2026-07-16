---
type: llm
tags: [openrouter, openai-sdk, model-routing, retries, secrets, critic]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py", "src/copilot/config.py", "src/copilot/nodes/classify.py", "src/copilot/nodes/evaluate.py"]
---

# LLM Provider & Models — the OpenRouter seam

**TL;DR:** All model calls go through one thin module (`src/copilot/llm.py`) — the
OpenAI `AsyncOpenAI` SDK pointed at OpenRouter's `base_url`. Each role can be
routed to a different model, output is capped for unfunded keys, deterministic
calls run at temperature 0, and transient faults get a bounded retry. Two hard
rules: never log the messages array or the key, and never retry a 402/401.

## Contents

- [[wiki/llm/provider-and-models/the-seam]] — the single `chat_completion` entry over the OpenAI SDK.
- [[wiki/llm/provider-and-models/model-routing]] — per-role env vars, fallbacks, and resolution.
- [[wiki/llm/provider-and-models/output-cap-and-temperature]] — `COPILOT_MAX_TOKENS` and temperature 0.
- [[wiki/llm/provider-and-models/retry-policy]] — 3 attempts, linear backoff, what's retryable.
- [[wiki/llm/provider-and-models/secrets-discipline]] — never log messages or the key.
- [[wiki/llm/provider-and-models/future-per-role-base-url]] — planned per-role provider split.

## See also

- [[wiki/llm/failure-modes]] — the observed OpenRouter free-tier failure catalog + defenses
- [[wiki/concepts/abstain-and-critic]] — how the critic (evaluate) consumes this seam
- [[wiki/architecture/agent-graph]] · [[wiki/ops/configuration]] · [[overview]]
