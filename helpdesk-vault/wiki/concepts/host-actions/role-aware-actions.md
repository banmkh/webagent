---
type: concept
tags: [actions, rbac, roles, authorization]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/classify.py", "src/copilot/nodes/plan.py", "src/copilot/graph.py"]
---

# Role-aware actions (RBAC-lite)

A manifest may declare `"roles": ["dev"]` per action (the derivation emits these from ai-actions.json's `role` field for auth-required actions). Three layers, shipped 2026-07-15:

- **Routing hint** — classify prepends `[verified user roles: …]` (from the signed JWT, never client-claimed) to the user turn, and each action's description carries "(requires role: …)". This routes a gamer's "my games" to `list_owned` (their library) instead of the dev-only `list_my_games` (uploads) — the live bug was a 403 from exactly that misroute. A hint only.
- **Enforcement** — `plan_node` refuses `role_not_permitted` when a VERIFIED caller's roles don't intersect `Action.allowed_roles`; `run_confirm` re-checks (defense in depth). The LLM never sets or sees the gate.
- **Opt-in** — deployments without a verified caller (no auth key / guest) skip the gate, mirroring the auth model: no verified identity → no role claims to enforce.

↩ Hub: [[wiki/concepts/host-actions]]
