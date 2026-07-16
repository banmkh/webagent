---
type: architecture
tags: [http, error, envelope, correlation-id]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# Error envelope

Every error response uses one shape, built by `_error` (`src/copilot/app.py:150`):

```json
{
  "error": { "code": "<snake_case>", "message": "<human>" },
  "correlation_id": "<uuid>"
}
```

`RequestValidationError` is caught and returned as **422** `invalid_request` (`app.py:163`).
`_AuthError` is caught by `auth_error_handler` (`app.py:157`) and returned as **401** with `code`
set to the exception's string and a correlation id taken from the `X-Correlation-ID` header (or a
fresh uuid).

← Back to [[wiki/architecture/http-api]]
