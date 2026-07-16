---
type: architecture
tags: [wire-contract, to-dict, sparse, json]
updated: 2026-07-16
status: current
sources: ["src/copilot/result.py"]
---

# Sparse emission — `to_dict`

`AgentResult.to_dict` (`src/copilot/result.py:51`) is the wire contract. It **always** emits
`status`, then conditionally adds each other field only when it is truthy/non-`None`: `answer`,
`question`, `citations`, `plan`, `result`, `refusal_code`. Empty strings, empty lists, and `None`
are omitted entirely. Within `result`, each step's `error` and `result` are likewise only included
when present.

The effect is a compact, sparse JSON payload where a field's **absence** is meaningful (e.g. no
`citations` key means no sources were surfaced). This same sparse dict is what both the plain and
streaming chat endpoints return byte-for-byte — see [[wiki/architecture/http-api]].

← Back to [[wiki/architecture/state-and-results]]
