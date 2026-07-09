---
type: architecture
tags: [state, result, typeddict, dataclass, wire-contract, doc-drift]
updated: 2026-07-09
status: current
sources: ["src/copilot/state.py", "src/copilot/result.py", "src/copilot/nodes/plan.py"]
---

# State and Results

**TL;DR:** `CopilotState` is a single `total=False` `TypedDict` that every graph node reads from
and writes to; three of its keys (`eval`, `eval_attempts`, `eval_decision`) are **internal-only**
and are never serialized into the client-facing result. The wire contract is `AgentResult`, one of
seven statuses, emitted sparsely by `to_dict` — falsy fields are omitted.

## CopilotState (TypedDict, total=False)

Because the dict is `total=False`, every key is optional and nodes only set the ones on their path.
Defined in `src/copilot/state.py`.

| Field | Type | Written by | Meaning |
|---|---|---|---|
| `message` | `str` | caller | The user's message for this turn. |
| `host_context` | `dict[str,str]` | caller | Host app context: `session_ref`, `user_ref`, `page_url`. |
| `correlation_id` | `str` | caller | Request-tracing id, threaded into every log line. |
| `category` | `str` | classify | `"action"` \| `"question"` \| `"outlier"`. |
| `action_name` | `str` | classify | Name of the chosen registered action (action lane). |
| `action_args` | `dict` | classify | LLM-supplied args — never identifiers (see below). |
| `plan` | `dict \| None` | build_plan | `{action_name, action_args, sensitivity, adapter, consequences}`. |
| `guard_decision` | `dict \| None` | guard | Serialized `GuardDecision` (`route`, `prompt`, `consequences`, `verification_required`). |
| `result` | `dict \| None` | execute | Serialized `ExecutionResult`. |
| `status` | `str` | many | One of the seven statuses (see below). |
| `question` | `str` | classify/plan | Clarifying question for the `needs_clarification` path. |
| `answer` | `str` | generate/retrieve | Answer text for the `answered` path. |
| `rag_results` | `list[dict]` | retrieve | `[{source, title, score, text}, ...]`. |
| `citations` | `list[dict]` | retrieve/generate | `[{source, title}, ...]` surfaced to the client. |
| `refusal_code` | `str` | many | Machine code for the `refused` / `blocked` paths. |
| `agent_result_dict` | `dict` | respond | The final assembled result (dict form for LangGraph). |
| `eval` | `dict` | evaluate | **INTERNAL ONLY** — the critic's verdict. |
| `eval_attempts` | `int` | manager | **INTERNAL ONLY** — regeneration counter, manager-owned. |
| `eval_decision` | `str` | manager | **INTERNAL ONLY** — `send` \| `regenerate` \| `abstain`. |

### The three internal-only eval keys

`eval`, `eval_attempts`, and `eval_decision` exist purely to drive the
[[wiki/concepts/abstain-and-critic|critic loop]] between the `evaluate` and `manager` nodes. They
are **never** copied into `agent_result_dict` or `AgentResult`, and `respond_node` deliberately
does not read them (`src/copilot/nodes/respond.py`). This keeps the critic's internal deliberation
out of the client wire contract entirely — the client sees only the final answer or an abstain,
never the scores or the number of attempts.

> ⚠️ Doc/code drift — `state.py`. The comment above the `plan` field still reads
> "Contains: action_name, action_args, sensitivity, method, path, body, consequences, adapter".
> The actual `plan_node` (`src/copilot/nodes/plan.py`) **no longer stores** `method` / `path` /
> `body`: it deliberately discards the built `HTTPCall` because "storing method/path/body creates
> a stale second source of truth", and the call is re-derived at dispatch. The real plan dict is
> `{action_name, action_args, sensitivity, adapter, consequences}`. Trust the code, not the
> comment. See [[wiki/security/guardrails]] on HTTPCall re-derivation.

## The seven AgentResult statuses

Defined as constants and gathered into `_VALID_STATUSES` (`src/copilot/result.py:6`):

- `answered` — a KB answer (or an answered abstain) is in `answer`.
- `needs_clarification` — the agent could not map the request; a rephrase prompt is in `question`.
- `needs_confirmation` — an L2 action is staged and awaiting a plain confirm.
- `needs_verification` — an L3 action is staged and awaiting a second factor.
- `executed` — an action ran; the outcome is in `result`.
- `refused` — the agent declined (with a `refusal_code`).
- `blocked` — a policy hard-stop (e.g. L3 verification unavailable), also with a `refusal_code`.

Note the distinction, elaborated in [[wiki/concepts/abstain-and-critic]]: `needs_clarification`
comes **only** from the classify→outlier lane, whereas empty or below-bar retrieval produces an
**answered** abstain. They are different signals with the same superficial "I can't help" feel.

## The dataclasses

Three plain dataclasses model an execution result (`src/copilot/result.py`):

- **`StepResult`** (`src/copilot/result.py:25`): `action`, `status_code`, `ok`, `result=None`,
  `error=""` — one dispatched HTTP step.
- **`ExecutionResult`** (`src/copilot/result.py:34`): `steps: list[StepResult]`.
- **`AgentResult`** (`src/copilot/result.py:39`): the uniform output of every graph path —
  `status`, `answer=""`, `question=""`, `plan=None`, `result=None`, `refusal_code=""`,
  `citations=None`.

## Sparse emission — `to_dict`

`AgentResult.to_dict` (`src/copilot/result.py:51`) is the wire contract. It **always** emits
`status`, then conditionally adds each other field only when it is truthy/non-`None`: `answer`,
`question`, `citations`, `plan`, `result`, `refusal_code`. Empty strings, empty lists, and `None`
are omitted entirely. Within `result`, each step's `error` and `result` are likewise only included
when present. The effect is a compact, sparse JSON payload where a field's **absence** is
meaningful (e.g. no `citations` key means no sources were surfaced). This same sparse dict is what
both the plain and streaming chat endpoints return byte-for-byte — see
[[wiki/architecture/http-api]].

## See also

- [[wiki/architecture/agent-graph]] — which node writes which state field
- [[wiki/architecture/http-api]] — how `to_dict` becomes the HTTP response body
- [[wiki/concepts/abstain-and-critic]] — the internal eval keys and the answered-abstain signal
- [[wiki/security/guardrails]] — why the plan discards method/path/body
- [[overview]]
