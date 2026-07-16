---
type: llm
tags: [openrouter, free-tier, failure-modes]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py"]
---

# (b) The 50/day Free-Model Cap

`:free`-suffix models enforce a hard **50 requests/day** cap
(`X-RateLimit-Limit: 50`, resets midnight UTC). Buying $10 of credit raises it to
1000/day.

Note both paths — unfunded paid models
([[wiki/llm/failure-modes/affordability-ceiling|(a)]]) and `:free` models (b) —
can exhaust the **same key on the same day** by different mechanisms.

Part of [[wiki/llm/failure-modes]].
