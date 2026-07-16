---
type: widget
tags: [widget, embedding, security]
updated: 2026-07-16
status: current
sources: ["widget/README.md", "widget/src/auto-core.ts"]
---

# Token-handling Caveat (read before production)

`data-service-token` ships the bearer token to **every visitor's browser** — it is embedded in the page source. The `serviceToken` is held in memory only (never logged, stored, or rendered — asserted by tests), but it is still world-readable in the HTML.

The README is explicit: for production, do **not** put a real service token on the page; instead route requests through a **server-side auth proxy** that injects the token from the server. The `data-service-token` path is for trusted internal deployments and demos.

See the backend enforcement of this token in [[wiki/ops/configuration]] (`COPILOT_SERVICE_TOKEN`) and [[wiki/security/guardrails]]. Back to [[wiki/widget/embedding]].
