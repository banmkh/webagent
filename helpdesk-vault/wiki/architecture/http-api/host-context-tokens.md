---
type: architecture
tags: [http, auth-token, api-token, session, host-actions]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# `host_context.api_token` — forwarding the user's session token

`HostContextModel` carries two tokens with different jobs. `auth_token` is the **`aud=copilot`
JWT**, verified locally (`auth.py`) to establish identity — see [[wiki/security/guardrails]] (user
auth). `api_token` is the user's **real host-session token**: the host's own API rejects the
copilot JWT, so this is the bearer forwarded on action calls so the host authenticates them *as the
user*.

`_run_chat_and_persist` sets the ephemeral `auth_bearer` state key to `api_token` (preferred) or
`auth_token`, **only when the caller is verified**; `confirm` does the same for `run_confirm`. Both
tokens are `pop`-ped out of the `host_context` that reaches the nodes, and never logged or
persisted. The mechanism and its trust model are in [[wiki/concepts/host-actions]].

← Back to [[wiki/architecture/http-api]]
