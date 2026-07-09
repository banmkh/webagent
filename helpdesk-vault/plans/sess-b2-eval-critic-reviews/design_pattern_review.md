# Design Pattern Review

## Status
PASS

## Findings
- **MEDIUM** `src/copilot/nodes/evaluate.py:19` — `from copilot.nodes.classify import _extract_json` is the only cross-node import in the whole `nodes/` package (verified via grep: no other node imports another node module). It also imports a private, underscore-prefixed symbol, breaking `classify.py`'s own privacy convention and creating a hidden coupling between two nodes that are otherwise architecturally independent (each node contract is `async(state)->state` with siblings unaware of each other). Suggest hoisting `_extract_json` to a small shared helper (e.g. `copilot/jsonutil.py`, promoted to a public name) that both `classify.py` and `evaluate.py` import, rather than one node reaching into another's internals.
- **LOW** `src/copilot/graph.py:75-82` — `_after_generate` calls `load_config()` directly inside a conditional-edge function; every other edge predicate (`_after_classify`, `_after_retrieve`, `_after_guard`) is a pure function of `state` only. This is a deliberate, well-documented tradeoff (singleton graph + per-test env flips, per the plan and module docstring) rather than an oversight, but it establishes a new "edges may read process config" precedent that isn't yet mirrored by the older edges — worth a one-line convention note so it doesn't drift into ad-hoc config reads scattered across future edges.
- **LOW** `src/copilot/graph.py:79` — the "top rag score" computation (`max(r.get("score", 0) ...)`) is inlined in the edge function; it's a one-liner today but if a third call site needs the same "best score" notion it should move next to `retrieve_node` rather than be re-derived at the routing layer.

## Passing
- Pure-vs-LLM separation is clean and consistent with the existing pattern: `retrieve_node`/`manager_node` are sync and deterministic, `classify_node`/`generate_node`/`evaluate_node` are async and hit the LLM — `manager_node` correctly has zero LLM/network calls.
- The critic loop is fully isolated from the action/guard/execute path — no new imports into `actions.py`, `guardrails.py`, or `plan.py`; question-path/action-path separation (a core architectural invariant) is preserved.
- `eval`/`eval_attempts`/`eval_decision` are clearly marked INTERNAL-ONLY in `state.py:51-55`, `respond_node` never reads them, and a dedicated test (`tests/test_eval_critic.py:301-321`) asserts no leak into `AgentResult.to_dict()`.
- Cycle boundedness is enforced by a state counter incremented inside `manager_node` (not by LangGraph `recursion_limit`, not recomputed from critic output), matching the locked plan decision and closing an obvious cost-DoS/adversarial-critic vector at the right layer.
- Repair guidance in `generate.py` is injected as a labeled, sanitized system note rather than concatenated into user text — consistent with the file's existing "no action catalog, no tool schema, untrusted corpus can't inject instructions" posture.
- Node signature contract (`{**state, ...}` merge, no partial-state drops) is followed uniformly across `evaluate.py`/`manager.py`, matching every existing node.
- Shape closely mirrors the Mavera reference with justified, documented divergences (no separate `decode_json`/`audit` module; abstain path uses this project's `STATUS_ANSWERED` + `ABSTAIN_ANSWER` instead of Mavera's `needs_clarification`, per this repo's TASK.md).

## Notes for follow-up
- If a second LLM-scored critic is added later (e.g. for actions), the fail-open posture here is explicitly scoped to the action-free RAG path (plan decision 3) — don't copy it forward without re-deriving fail-closed semantics.
