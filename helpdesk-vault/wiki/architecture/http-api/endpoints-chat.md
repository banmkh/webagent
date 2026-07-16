---
type: architecture
tags: [http, fastapi, endpoints, chat, service-token]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py"]
---

# Chat & health endpoints

Public health plus three service-token chat endpoints (`src/copilot/app.py`):

| Method | Path | Auth | Behavior |
|---|---|---|---|
| GET | `/healthz` | none | `{"status": "ok"}` (`app.py:169`). |
| POST | `/v1/chat` | service | Runs a chat turn; returns `result.to_dict()` as HTTP 200 (status lives in the body) (`app.py:301`). |
| POST | `/v1/chat/stream` | service | Server-Sent Events version of `/v1/chat` (`app.py:316`). |
| POST | `/v1/confirm/{plan_id}` | service | Executes a previously staged plan via `run_confirm` (`app.py:353`). |

Both chat endpoints go through
[[wiki/architecture/http-api/shared-chat-path|`_run_chat_and_persist`]], so their bodies are
byte-identical. Auth is described in
[[wiki/architecture/http-api/auth-dependencies]].

← Back to [[wiki/architecture/http-api]]
