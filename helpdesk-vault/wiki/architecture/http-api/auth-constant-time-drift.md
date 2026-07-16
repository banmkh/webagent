---
type: architecture
tags: [security, timing, constant-time, drift, auth]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# ⚠️ Security drift — constant-time comparison

> ⚠️ Security drift — constant-time comparison. `verify_service_token` compares the token with a
> plain `!=` (**not** constant-time), while `verify_admin_token` uses `hmac.compare_digest`
> (constant-time). The admin path is the hardened one; the service path's `!=` is a
> timing-comparison gap worth closing. (An empty configured token can never match under
> `compare_digest`, which is what makes the admin path fail closed.)

See [[wiki/architecture/http-api/auth-dependencies]] for the two dependencies.

← Back to [[wiki/architecture/http-api]]
