---
type: architecture
tags: [http, cors, import-time, middleware]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# CORS — import-time caveat

CORS middleware is configured at `src/copilot/app.py:139`. Unlike the per-request service token,
the allowed origins are read **at import time**, so changing `COPILOT_CORS_ORIGINS` requires a
**process restart** to take effect. An empty origin list installs **no** middleware at all.

Allowed methods are `GET, POST`; allowed headers are `Authorization`, `Content-Type`,
`X-Correlation-ID`; `max_age` is 600 seconds.

← Back to [[wiki/architecture/http-api]]
