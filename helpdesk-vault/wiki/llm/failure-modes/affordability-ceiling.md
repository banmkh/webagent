---
type: llm
tags: [openrouter, free-tier, failure-modes]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py"]
---

# (a) The 402 Affordability Ceiling — and it shrinks

Paid models on an **unfunded** key hit a 402 whose message is
`"requested up to X tokens, but can only afford Y"`. The affordable ceiling
**collapses with use**: across one day it was observed dropping
`1014 → 688 → 348 → 230 → 167` tokens.

Mitigation is `COPILOT_MAX_TOKENS` (see
[[wiki/llm/provider-and-models/output-cap-and-temperature]]), but chasing a
ceiling that keeps falling is a losing game — the real fix is funding the key.

Part of [[wiki/llm/failure-modes]].
