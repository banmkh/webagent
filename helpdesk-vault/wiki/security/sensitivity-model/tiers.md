---
type: security
tags: [sensitivity, tiers, intenum]
updated: 2026-07-16
status: current
sources: ["src/copilot/sensitivity.py"]
---

# The three sensitivity tiers

`SensitivityLevel` is an `IntEnum` (`src/copilot/sensitivity.py:10`) with three tiers:

| Level | Name | Meaning | Guard route |
|---|---|---|---|
| 1 | `L1_AUTONOMOUS` | Safe, reversible reads / low-risk actions; run immediately. | `execute` |
| 2 | `L2_CONFIRM` | Mutating but recoverable; require an explicit user confirm. | `needs_confirmation` |
| 3 | `L3_CRITICAL` | Irreversible / high-impact; require a second factor. | `needs_verification` |

The level is attached to each action at registration time — `search_products` and `get_faq_answer` are L1, `update_profile` is L2, and `checkout` and `delete_account` are L3. Full catalog: [[wiki/concepts/actions-and-adapters]].

Hub: [[wiki/security/sensitivity-model]]
