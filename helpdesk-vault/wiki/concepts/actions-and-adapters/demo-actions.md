---
type: concept
tags: [actions, demo-catalog, idor, fallback]
updated: 2026-07-16
status: current
sources: ["src/copilot/actions.py"]
---

# The five demo actions

The built-in fallback catalog, used when no host manifest is configured:

| Action | Level | Allowed args | Built call | Consequences |
|---|---|---|---|---|
| `search_products` | L1 | `query` | `GET /products?q=<query>` | — (autonomous) |
| `get_faq_answer` | L1 | `query` | `GET /faq?q=<query>` | — (autonomous) |
| `update_profile` | L2 | `display_name`, `email` (≥1 required) | `PATCH /profile` | "Update your profile information" |
| `checkout` | L3 | `quantity` | `POST /orders`, body `{user_ref: ctx.user_ref, quantity}` | "Place an order for {qty} item(s)", "Charge your saved payment method" |
| `delete_account` | L3 | `reason` | `DELETE /account`, body `{user_ref: ctx.user_ref, (reason)}` | "Permanently delete your account", "Remove all your data and preferences" |

`checkout` and `delete_account` inject `user_ref` **from the ctx**, not from the model's args — the identifier can never be user-supplied, so the co-pilot can only ever act on the *current* user's account (invariants 1–2 in [[wiki/security/guardrails]]). `catalog()` (`src/copilot/actions.py:253`) lists all registered actions and `get_action(name)` looks one up. Both read a **lazily-built catalog** (`_get_catalog`): a host manifest when `COPILOT_ACTIONS_MANIFEST_PATH` / `_MANIFEST` is configured, else the demo dict; `reset_catalog()` drops the cache for a reload. See [[wiki/concepts/host-actions]].

↩ Hub: [[wiki/concepts/actions-and-adapters]]
