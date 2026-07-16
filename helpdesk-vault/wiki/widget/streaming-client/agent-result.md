---
type: widget
tags: [widget, streaming, contract]
updated: 2026-07-16
status: current
sources: ["widget/src/types.ts"]
---

# The AgentResult Union

`AgentResult` (`widget/src/types.ts:30`) is a discriminated union on `status`, **byte-for-byte identical** whether it arrives from `/v1/chat` or as the streaming `result` event:

| `status` | Payload |
|----------|---------|
| `answered` | `answer`, `citations?` |
| `needs_clarification` | `question` |
| `needs_confirmation` | `plan` |
| `needs_verification` | `plan` |
| `executed` | `result.steps` |
| `refused` | `refusal_code` |
| `blocked` | `refusal_code` |

Supporting types: `HostContext` (`:1`), `Citation { source?, title?, url? }` (`:7`), `Plan { action_name, action_args, sensitivity, plan_id, consequences?, verification_required? }` (`:13`), `Step { action, status_code, ok, error?, result? }` (`:22`), `ApiError { code, message, correlationId? }` (`:39`), and `class ApiClientError extends Error` (`:45`).

The server side of this union is described in [[wiki/architecture/state-and-results]]. Back to [[wiki/widget/streaming-client]].
