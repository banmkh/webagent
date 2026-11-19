---
type: concept
tags: [actions, token-forwarding, roadmap, future, v2]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/execute.py"]
---

# v2 direction — execution-model hardening (staged; helpdesk-vault/plans/roadmap-future.md "v2")

Forwarding the user's token is sound v1 (never logged/persisted, ephemeral), but the co-pilot still briefly holds a **reusable 60-minute credential**. The staged fix (helpdesk-vault/plans/roadmap-future.md decision-log):

- **Stage 0 — short-lived delegation token. ✅ SHIPPED 2026-07-15** (steam-clone `f60a86f`). The host mints a 5-minute, `scope: "copilot"` token at `/api/copilot/api-token` (signed like a login token, so `get_current_user` needed no change); `getApiToken` fetches + caches that instead of the raw 60-minute `access_token`, which now never leaves the host origin. Proven end-to-end (`list_owned` 200, 5-minute token only). ~90% of exposure gone.
- **Stage 1 — client-side execution (`executeRequest`).** The widget executes the *server-vetted* call in the host origin (new `execute_client` status); plan/guard/verify/claim stay server-authoritative; the token never leaves the host. A protocol inversion, sliced (reads → writes → resolve), dual-mode with server-exec for headless callers — deliberately NOT a "one-line swap".
- **Stage 2 — hardening.** A regression test that the bearer never appears in logs.

↩ Hub: [[wiki/concepts/host-actions]]
