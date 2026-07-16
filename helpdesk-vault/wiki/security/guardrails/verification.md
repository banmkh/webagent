---
type: security
tags: [verification, l3, single-use, retryable]
updated: 2026-07-16
status: current
sources: ["src/copilot/graph.py"]
---

# L3: verify before claim (failed verify is retryable)

In `run_confirm`, L3 verification runs **before** the plan is claimed. A failed verification returns `blocked` **without** consuming the plan, so the user can retry with the right code. This is the whole reason verification and claiming are separate steps.

See [[wiki/security/sensitivity-model]] for the L3 tier, `enforce_verification`, and the production hard-refuse.

Hub: [[wiki/security/guardrails]]
