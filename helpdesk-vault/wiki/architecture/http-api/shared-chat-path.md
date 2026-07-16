---
type: architecture
tags: [http, chat, persist, plan-store, byte-identical]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# Shared chat path — `_run_chat_and_persist`

Both `/v1/chat` and `/v1/chat/stream` call `_run_chat_and_persist` (`src/copilot/app.py`) so their
result is identical. It builds `{message, host_context, correlation_id}`, awaits `run_chat`, and
wraps any exception as `_ChatError("internal_error")`.

When the returned status is `needs_confirmation` or `needs_verification`, it persists the plan via
`store.create_plan(action_name, action_args, sensitivity_level (default 1), session_ref,
correlation_id, ttl_seconds=cfg.plan_ttl_seconds)` and stamps the returned `plan_id` into
`result.plan["plan_id"]`. A persistence failure surfaces as "Failed to persist plan". Because both
endpoints share this function, the plain and streaming responses are **byte-identical**.

← Back to [[wiki/architecture/http-api]]
