---
type: concept
tags: [actions, idor, security, validation]
updated: 2026-07-16
status: current
sources: ["src/copilot/action_manifest.py"]
---

# The generic IDOR guard

The same [[wiki/security/guardrails|invariants]] the demo catalog enforces, generalized to declared actions (`_validate_manifest_args`):

1. **Unknown keys rejected** — any arg not in the action's declared list.
2. **Identity ids hard-rejected, always** — `id`, `user_id`, `org_id`, `session_id`, `account_id`, `tenant_id` can never be an argument, even if a manifest tries to declare one (parse-time `ManifestError`) — they are injected server-side via `{ctx.*}` only.
3. **Other `*_id` args rejected unless opted in** — a manifest must explicitly mark an arg `"resource": true` to allow a user-selectable resource id (e.g. `game_id` for "buy this game"). The host takes responsibility for the resource ids it marks selectable.

So the co-pilot can only ever act on the *current* user's scope, and the LLM can never widen it.

↩ Hub: [[wiki/concepts/host-actions]]
