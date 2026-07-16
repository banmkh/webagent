---
type: architecture
tags: [langgraph, nodes, retrieve, generate, evaluate, manager]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/retrieve.py", "src/copilot/nodes/generate.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/manager.py"]
---

# Question-lane nodes

- **retrieve** (`retrieve_node`, `src/copilot/nodes/retrieve.py:14`) — synchronous, deterministic
  top-K retrieval. Reads **only** `message` (never `host_context`). On empty/below-floor results
  it abstains **in code, before any LLM call** — see [[wiki/concepts/abstain-and-critic]].
- **generate** (`generate_node`, `src/copilot/nodes/generate.py:59`) — asynchronous, strict
  extractive QA over the retrieved context. Its prompt carries **no action catalog or tool
  schema**, so even a malicious corpus chunk has nothing to invoke. Emits `<ABSTAIN>` when the
  context cannot answer.
- **evaluate** (`evaluate_node`, `src/copilot/nodes/evaluate.py:56`) — asynchronous critic; a
  second LLM call that scores the drafted answer as strict JSON and **fails open** on any error.
- **manager** (`manager_node`, `src/copilot/nodes/manager.py:39`) — synchronous, deterministic, no
  LLM. Clamps the critic's verdict, decides send / regenerate / abstain, and **increments its own
  `eval_attempts`**, which is what makes the critic loop provably bounded.

← Back to [[wiki/architecture/agent-graph]]
