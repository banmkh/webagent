---
type: llm
tags: [openrouter, free-tier, failure-modes, critic]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/evaluate.py"]
---

# (g) Verdict Flip-Flop at Temperature 0

Even at temperature 0 the critic's verdict **flip-flops across turns**, because
OpenRouter may route identical requests to different underlying
providers/quantizations of the "same" model — there is no single deterministic
backend to pin.

Part of [[wiki/llm/failure-modes]].
