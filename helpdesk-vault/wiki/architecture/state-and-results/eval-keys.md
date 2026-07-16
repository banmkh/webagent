---
type: architecture
tags: [state, eval, internal-only, critic-loop, wire-contract]
updated: 2026-07-16
status: current
sources: ["src/copilot/state.py", "src/copilot/nodes/respond.py"]
---

# The three internal-only eval keys

Three `CopilotState` keys are **internal-only** and never serialized into the client-facing result:

| Field | Type | Written by | Meaning |
|---|---|---|---|
| `eval` | `dict` | evaluate | The critic's verdict. |
| `eval_attempts` | `int` | manager | Regeneration counter, manager-owned. |
| `eval_decision` | `str` | manager | `send` \| `regenerate` \| `abstain`. |

They exist purely to drive the [[wiki/concepts/abstain-and-critic|critic loop]] between the
`evaluate` and `manager` nodes. They are **never** copied into `agent_result_dict` or
`AgentResult`, and `respond_node` deliberately does not read them (`src/copilot/nodes/respond.py`).
This keeps the critic's internal deliberation out of the client wire contract entirely — the client
sees only the final answer or an abstain, never the scores or the number of attempts.

← Back to [[wiki/architecture/state-and-results]]
