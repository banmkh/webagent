---
type: security
tags: [sensitivity, guard-decision, routing]
updated: 2026-07-16
status: current
sources: ["src/copilot/guardrails.py"]
---

# From level to route — guardrails.evaluate

`guardrails.evaluate(action)` (`src/copilot/guardrails.py:51`) maps the action's registry level to a `GuardDecision`:

- L1 → `execute`.
- L2 → `needs_confirmation` with a generic prompt.
- L3 → `needs_verification` with `verification_required=True` (the human-readable consequences are filled in later, in `respond`, from the plan).

Full behavior: [[wiki/security/guardrails]].

Hub: [[wiki/security/sensitivity-model]]
