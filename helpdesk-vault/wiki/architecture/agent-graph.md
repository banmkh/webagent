---
type: architecture
tags: [langgraph, graph, routing, orchestration, critic-loop]
updated: 2026-07-16
status: current
sources: ["src/copilot/graph.py", "src/copilot/state.py"]
---

# Agent Graph — the LangGraph StateGraph

**TL;DR:** Every chat turn runs through one process-wide compiled LangGraph `StateGraph` of nine
nodes; a turn is classified into action / question / outlier, and questions may loop through a
**manager-bounded** generate→evaluate→manager critic cycle. `run_confirm` is a deliberately
separate, non-graph entry for executing a stored plan.

Assembled in `build_graph` (`src/copilot/graph.py:103`); each node reads/writes
[[wiki/architecture/state-and-results|CopilotState]].

- [[wiki/architecture/agent-graph/classify-node]] — the single LLM routing call + greeting/credit resilience
- [[wiki/architecture/agent-graph/action-lane-nodes]] — build_plan, guard, execute, respond
- [[wiki/architecture/agent-graph/question-lane-nodes]] — retrieve, generate, evaluate, manager
- [[wiki/architecture/agent-graph/routing]] — the five pure-Python conditional-edge routers
- [[wiki/architecture/agent-graph/critic-loop]] — why the critic loop is provably bounded
- [[wiki/architecture/agent-graph/edges-and-diagram]] — edge list + mermaid flowchart
- [[wiki/architecture/agent-graph/entrypoints]] — singleton compile, run_chat, run_confirm

## See also

- [[wiki/architecture/state-and-results]] — the `CopilotState` fields these nodes exchange
- [[wiki/architecture/http-api]] — how `run_chat` / `run_confirm` are invoked over HTTP
- [[wiki/concepts/abstain-and-critic]] — two-layer abstain and the bounded critic loop
- [[wiki/security/guardrails]] — guard routing and `run_confirm`'s invariants
- [[wiki/concepts/actions-and-adapters]] — the action registry `build_plan` and `execute` use
- [[overview]]
