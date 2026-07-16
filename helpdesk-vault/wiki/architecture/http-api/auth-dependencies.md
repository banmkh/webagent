---
type: architecture
tags: [http, auth, service-token, admin-token, fail-closed]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# Two auth dependencies

Both read config **freshly per request** (tests can flip env vars without a restart), but they
differ deliberately:

- **`verify_service_token`** (`src/copilot/app.py:50`) guards `/v1/chat`, `/v1/chat/stream`, and
  `/v1/confirm`. If **no** service token is configured it **allows the request through** (dev
  convenience; a startup WARNING is emitted). Otherwise it requires `Authorization: Bearer
  <token>`: a missing/mal-prefixed header raises `_AuthError("missing_token")`, a wrong token
  raises `_AuthError("invalid_token")`.

- **`verify_admin_token`** (`src/copilot/app.py:69`) guards all `/v1/admin/*`. A valid Bearer token
  is **required even in dev**: no header → 401 `missing_token`; and if **no** token is configured
  the endpoint is **fail-closed** (401). It compares against the configured service token.

The comparison methods differ — see
[[wiki/architecture/http-api/auth-constant-time-drift]].

← Back to [[wiki/architecture/http-api]]
