---
type: security
tags: [sensitivity, tiers, intenum]
updated: 2026-12-10
status: current
sources: ["src/copilot/sensitivity.py", "src/copilot/guardrails.py"]
---

# The three sensitivity tiers

`SensitivityLevel` is an `IntEnum` (`src/copilot/sensitivity.py:10`) with three tiers:

| Level | Name | Meaning | Guard route |
|---|---|---|---|
| 1 | `L1_AUTONOMOUS` | Safe, reversible reads / low-risk actions; run immediately. | `execute` |
| 2 | `L2_CONFIRM` | Mutating but recoverable; require an explicit user confirm. | `needs_confirmation` |
| 3 | `L3_CRITICAL` | Irreversible / high-impact; require a second factor. | `needs_verification` |

**Two ways to clear L3 (since 2026-11-29).** On the **API path** L3 needs the real second factor: a one-time code the host delivers ([[wiki/security/guardrails/verification]]). On the **page (UI) path** (`adapter="ui"`: payment, password change, account deletion found on the page, or a guide `L3` entry) the user types the **fixed code `000000`** (`guardrails.UI_L3_CODE`, `src/copilot/guardrails.py:80`) in every environment. That is a typed confirmation anyone can know, **not** a second factor; it is an owner-approved exception. Before 2026-11-29 such page steps were refused. Rules: [[wiki/concepts/dom-agent/level-rules]].

The level is attached to each action at registration time — `search_products` and `get_faq_answer` are L1, `update_profile` is L2, and `checkout` and `delete_account` are L3. Full catalog: [[wiki/concepts/actions-and-adapters]].

Hub: [[wiki/security/sensitivity-model]]
