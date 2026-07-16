---
type: concept
tags: [actions, token-forwarding, auth, session]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/execute.py", "src/copilot/app.py"]
---

# Forwarding the user's session token

To actually execute as the user, the co-pilot forwards a bearer to the host API ([[wiki/architecture/http-api]]):

- The **`aud=copilot` JWT** ([[wiki/security/guardrails]] user auth) authenticates the user *to the co-pilot* — but the host's own API verifies *its own* tokens (e.g. steam-clone signs HS256 with its `SECRET_KEY`, `sub`=user id) and **rejects** the copilot JWT.
- So `host_context.api_token` carries the user's **real host-session token**, and the execute adapter forwards **that** as `Authorization: Bearer` (`api_token` preferred over the copilot JWT; the JWT is the fallback for hosts not yet supplying one).
- The **widget supplies it** via a `getApiToken` hook (parallel to `getAuthToken`), merged into `host_context` per request by the API client. The host wires `getApiToken: () => localStorage.getItem('access_token')`. Without this, only the aud=copilot JWT is forwarded, which the host API rejects — the concrete symptom is action calls failing **401** (e.g. `list_owned failed (401)`).

↩ Hub: [[wiki/concepts/host-actions]] · safety properties: [[wiki/concepts/host-actions/token-safety]]
