---
type: llm
tags: [openrouter, secrets]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py"]
---

# Output Cap and Temperature

`_get_max_tokens` (`llm.py:37`) reads `COPILOT_MAX_TOKENS` (default **768**,
non-int → 768). This is env-tunable on purpose: OpenRouter rejects a request
whose `max_tokens` exceeds what an unfunded/free-tier key can afford, so lowering
this ceiling keeps such keys working — see the 402 "affordability ceiling" in
[[wiki/llm/failure-modes/affordability-ceiling]].

Deterministic calls — classify, plan, evaluate — run at **temperature 0** for
stability.

Part of [[wiki/llm/provider-and-models]].
