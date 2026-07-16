---
type: concept
tags: [actions, idor, validation, security]
updated: 2026-07-16
status: current
sources: ["src/copilot/actions.py"]
---

# Argument validation

`build` runs `_validate_args` (`src/copilot/actions.py`) before assembling the call: it rejects any key not in the action's allow-list, and separately rejects any identifier-shaped (IDOR) key. The exact rules — `_IDOR_EXACT`, the `_id` suffix, the two-step check — are documented in [[wiki/security/guardrails]]. Manifest-declared actions apply the same rules generically, plus an explicit `resource: true` opt-in for user-selectable `*_id` args — see [[wiki/concepts/host-actions/idor-guard]].

↩ Hub: [[wiki/concepts/actions-and-adapters]]
