---
type: architecture
tags: [singleton, run-chat, run-confirm, entrypoints]
updated: 2026-12-10
status: current
sources: ["src/copilot/graph.py"]
---

# Singleton compile, run_chat, run_confirm

`build_graph` (`src/copilot/graph.py:103`) assembles the nine-node graph and calls `g.compile()`
once. `get_graph` (`graph.py:155`) lazily caches it in a module global `_GRAPH`, so the whole
process shares a single compiled instance.

**`run_chat`** (`graph.py:163`) is the async entry for a chat turn. It `ainvoke`s the graph, reads
`agent_result_dict` from the final state, converts it back to an `AgentResult` via
`_dict_to_agent_result` (`graph.py:176`, defaulting `status` to `REFUSED` if missing), and returns
`(result, final_state)` so the caller can persist a plan on
`needs_confirmation`/`needs_verification`. See [[wiki/architecture/http-api]].

**`run_confirm`** (`graph.py:202`) is a deliberately **separate, non-graph** async entry for the
second half of a two-step action: executing a plan the user has since confirmed. It does not
re-enter the StateGraph. Its five invariants — L3 verify-before-claim, atomic single-use claim,
HTTPCall re-derivation, non-downgradable registry sensitivity, and a hard refuse of L3 outside dev
(except an L3 **page** step, `adapter="ui"`, which needs the fixed code `000000` in every mode since
2026-11-29, [[wiki/security/guardrails/verification]]) — are detailed in [[wiki/security/guardrails]].

← Back to [[wiki/architecture/agent-graph]]
