---
type: architecture
tags: [state, result, typeddict, dataclass, wire-contract, doc-drift]
updated: 2026-07-16
status: current
sources: ["src/copilot/state.py", "src/copilot/result.py", "src/copilot/nodes/plan.py"]
---

# State and Results

**TL;DR:** `CopilotState` is a single `total=False` `TypedDict` every graph node reads and writes;
three keys (`eval`, `eval_attempts`, `eval_decision`) are **internal-only** and never reach the
client. The wire contract is `AgentResult`, one of seven statuses, emitted sparsely by `to_dict`
(falsy fields omitted).

- [[wiki/architecture/state-and-results/state-fields-request-and-action]] — message, host_context, category, action, plan, guard, result
- [[wiki/architecture/state-and-results/state-fields-answer-and-status]] — status, question, answer, rag_results, citations, agent_result_dict
- [[wiki/architecture/state-and-results/eval-keys]] — the three internal-only critic keys, never wire-serialized
- [[wiki/architecture/state-and-results/plan-drift-callout]] — ⚠️ the plan field no longer stores method/path/body
- [[wiki/architecture/state-and-results/agent-result-statuses]] — the seven statuses + needs_clarification vs answered-abstain
- [[wiki/architecture/state-and-results/dataclasses]] — StepResult, ExecutionResult, AgentResult
- [[wiki/architecture/state-and-results/sparse-emission]] — how `to_dict` builds the sparse JSON body

## See also

- [[wiki/architecture/agent-graph]] — which node writes which state field
- [[wiki/architecture/http-api]] — how `to_dict` becomes the HTTP response body
- [[wiki/concepts/abstain-and-critic]] — the internal eval keys and the answered-abstain signal
- [[wiki/security/guardrails]] — why the plan discards method/path/body
- [[overview]]
