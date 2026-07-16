---
type: architecture
tags: [state, typeddict, fields, action-lane]
updated: 2026-07-16
status: current
sources: ["src/copilot/state.py"]
---

# CopilotState — request & action fields

`CopilotState` is a single `total=False` `TypedDict` (`src/copilot/state.py`): keys are optional;
nodes set only the ones on their path. Request- and action-lane fields:

| Field | Type | Written by | Meaning |
|---|---|---|---|
| `message` | `str` | caller | The user's message this turn. |
| `host_context` | `dict[str,str]` | caller | `session_ref`, `user_ref`, `page_url`. |
| `correlation_id` | `str` | caller | Request-tracing id, in every log line. |
| `category` | `str` | classify | `action` \| `question` \| `outlier`. |
| `action_name` | `str` | classify | Chosen registered action. |
| `action_args` | `dict` | classify | LLM-supplied args — never identifiers. |
| `plan` | `dict \| None` | build_plan | `{action_name, action_args, sensitivity, adapter, consequences}`. |
| `guard_decision` | `dict \| None` | guard | Serialized `GuardDecision`. |
| `result` | `dict \| None` | execute | Serialized `ExecutionResult`. |

← Back to [[wiki/architecture/state-and-results]]
