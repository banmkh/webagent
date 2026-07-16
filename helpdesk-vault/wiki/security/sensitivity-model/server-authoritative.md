---
type: security
tags: [server-authoritative, sensitivity, non-downgrade, invariants]
updated: 2026-07-16
status: current
sources: ["src/copilot/sensitivity.py", "src/copilot/nodes/classify.py"]
---

# Server-authoritative principle

The single most important property of this model: **the LLM output never sets or changes the level.** The level is a static property of the registered `Action` and is always read from the registry, never from anything the model produced.

- `SensitivityLevel` being an `IntEnum` means "more sensitive" is literally "numerically greater", which makes downgrade detection a simple comparison.
- The classify prompt (`src/copilot/nodes/classify.py`) explicitly forbids the model from emitting any `sensitivity` or `risk` field at all — see [[wiki/security/guardrails]] for the full prompt invariant set.
- `plan_node` and `run_confirm` both look the level up from the registry (`get_action(...)`), never from stored or model-supplied integers.

Hub: [[wiki/security/sensitivity-model]]
