---
type: architecture
tags: [state, typeddict, fields, answer, status]
updated: 2026-07-16
status: current
sources: ["src/copilot/state.py"]
---

# CopilotState — answer & status fields

The answer-lane and terminal-output fields of the `total=False` `CopilotState`
(`src/copilot/state.py`):

| Field | Type | Written by | Meaning |
|---|---|---|---|
| `status` | `str` | many | One of the seven statuses. |
| `question` | `str` | classify/plan | Clarifying question for the `needs_clarification` path. |
| `answer` | `str` | generate/retrieve | Answer text for the `answered` path. |
| `rag_results` | `list[dict]` | retrieve | `[{source, title, score, text}, ...]`. |
| `citations` | `list[dict]` | retrieve/generate | `[{source, title}, ...]` surfaced to the client. |
| `refusal_code` | `str` | many | Machine code for the `refused` / `blocked` paths. |
| `agent_result_dict` | `dict` | respond | The final assembled result (dict form for LangGraph). |

See [[wiki/architecture/state-and-results/agent-result-statuses]] for the seven statuses.

← Back to [[wiki/architecture/state-and-results]]
