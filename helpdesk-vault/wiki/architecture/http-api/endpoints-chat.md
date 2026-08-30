---
type: architecture
tags: [http, fastapi, endpoints, chat, service-token]
updated: 2026-08-30
status: current
sources: ["src/copilot/app.py"]
---

# Chat & health endpoints

Public health plus three service-token chat endpoints (`src/copilot/app.py`):

| Method | Path | Auth | Behavior |
|---|---|---|---|
| GET | `/healthz` | none | `{"status": "ok"}` (`app.py:169`). |
| POST | `/v1/chat` | service | Runs a chat turn; returns `result.to_dict()` as HTTP 200 (status lives in the body) (`app.py:301`). Slice B (2026-08-26): optional `tool_results` (≤5 host-executed tool outputs for this same message) enables [[wiki/concepts/tool-chaining]] — the `execute` descriptor carries `chain: bool`, and a callback may return the new terminal `{"status":"done","answer"}`; `needs_confirmation`/`needs_verification` also carry top-level `chain: bool` (resume-after-confirm, host-owned); optional `tools` (per-request catalog, 2026-08-30 — see [[wiki/concepts/host-actions/per-request-catalog]]; also accepted on confirm/revise); an L3 `needs_verification` (host_delegated) also sets the **`X-Copilot-Challenge` response header** with the one-time code for the host to deliver, and `plan.verification_channel`; `"$result:<i>.<field>"` arg values are copied verbatim from an output before validation. |
| POST | `/v1/chat/stream` | service | Server-Sent Events version of `/v1/chat` (`app.py:316`). |
| POST | `/v1/confirm/{plan_id}` | service | Executes a previously staged plan via `run_confirm` (`app.py:353`). L3 `code` is checked against the plan's challenge digest (2026-08-26): wrong → `blocked verification_failed` (retryable), at the cap → `blocked verification_locked` (plan burned). |
| POST | `/v1/revise/{plan_id}` | service | Slice D (2026-08-25): user-edited confirm-card args via `run_revise` — validates the edit through the same required/build/IDOR path as LLM args, atomically consumes the old plan, creates a NEW pending plan (fresh TTL, registry-read sensitivity) and returns a fresh needs_confirmation/needs_verification with `plan.revised_from`. A refused edit (`invalid_args`, `plan_not_pending`, …) leaves the original plan untouched. L3 revises need no code; the replacement still demands it at confirm. `needs_confirmation`/`needs_verification` payloads now also carry `plan.editable_args` (the declared arg allow-list) for the widget's edit form. Tests: `tests/test_revise.py`. |

Both chat endpoints go through
[[wiki/architecture/http-api/shared-chat-path|`_run_chat_and_persist`]], so their bodies are
byte-identical. Auth is described in
[[wiki/architecture/http-api/auth-dependencies]].

← Back to [[wiki/architecture/http-api]]
