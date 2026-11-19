---
type: security
tags: [sensitivity, downgrade, future-seam, dynamic-catalog]
updated: 2026-07-16
status: current
sources: ["src/copilot/sensitivity.py"]
---

# The parse_level / is_downgrade future seam

Two helpers exist for a **future** dynamic-catalog feature (runtime per-site action registration, helpdesk-vault/plans/roadmap-future.md round 5) and are **not** on the live enforcement path today:

- `parse_level(value)` (`src/copilot/sensitivity.py:27`) parses either an enum name (`"L1_AUTONOMOUS"`) or an integer string (`"1"`) into a `SensitivityLevel`, raising `ValueError` on anything unknown.
- `is_downgrade(requested, registered)` (`src/copilot/sensitivity.py:42`) returns `True` when `requested < registered` — i.e. when a caller is trying to assign a **less** restrictive level than the registry requires. Live code reads the registry directly; this helper is the seam where a dynamically registered action's requested level would be validated against a trusted baseline.

Hub: [[wiki/security/sensitivity-model]]
