---
type: architecture
tags: [dataclass, result, execution-result]
updated: 2026-07-16
status: current
sources: ["src/copilot/result.py"]
---

# The result dataclasses

Three plain dataclasses model an execution result (`src/copilot/result.py`):

- **`StepResult`** (`src/copilot/result.py:25`): `action`, `status_code`, `ok`, `result=None`,
  `error=""` — one dispatched HTTP step.
- **`ExecutionResult`** (`src/copilot/result.py:34`): `steps: list[StepResult]`.
- **`AgentResult`** (`src/copilot/result.py:39`): the uniform output of every graph path —
  `status`, `answer=""`, `question=""`, `plan=None`, `result=None`, `refusal_code=""`,
  `citations=None`.

The wire contract is emitted from `AgentResult` by
[[wiki/architecture/state-and-results/sparse-emission|`to_dict`]].

← Back to [[wiki/architecture/state-and-results]]
