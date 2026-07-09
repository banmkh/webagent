# Code Review

## Status
FAIL

## Findings
- **CRITICAL** `src/copilot/nodes/evaluate.py:69` (manifests at `src/copilot/nodes/manager.py:42`) — `_extract_json(raw)` returns whatever `json.loads` parses without validating it's a `dict`. If the critic model returns valid-but-non-object JSON (e.g. a bare array/string/number), `verdict` is stored as-is on `state["eval"]` and `evaluate_node` returns normally (no exception, so no fail-open). `manager_node` then does `ev.get(...)` on a non-dict and raises `AttributeError`, crashing the whole graph invocation — violating the plan's decision 3 ("Fail-open critic... ANY parse/infra exception") and decision 4 (malformed verdict must default to FAIL, not crash). Repro confirmed live: `evaluate_node` with `mock_llm.return_value = json.dumps([1,2,3])` returns `{"eval": [1,2,3]}`, then `manager_node(result)` raises `AttributeError: 'list' object has no attribute 'get'`. Fix: in `evaluate.py`, add `if not isinstance(verdict, dict): raise ValueError(...)` inside the `try` block (before returning), so the existing `except Exception` fail-open path catches it — or defensively coerce in `manager.py` with `ev = state.get("eval", {}); ev = ev if isinstance(ev, dict) else {}`.

## Passing
- Bounded cycle is provably correct: `manager_node` increments `eval_attempts` only on the regenerate branch and gates `regenerate` on `attempts < cfg.eval_max_attempts`; traced generate→evaluate→manager→generate confirms exactly `1 + EVAL_MAX_ATTEMPTS` answerer calls, verified by `test_bounded_regenerate_calls_answerer_exactly_once_plus_max_attempts` (passes).
- Defensive score parsing (`_clamp_int`, `bool` explicitly excluded, out-of-range → 0, missing `answerable` → `False`) correctly never lets a malformed-but-dict verdict pass; matches plan decision 4 exactly.
- `_after_generate` reads `load_config()` at invoke time (not build time), `max(..., default=0)` correctly handles empty `rag_results`.
- `evaluate.py`'s try/except correctly fail-opens on LLM/infra errors and on JSON-decode failures (`_extract_json` raising `ValueError`/`JSONDecodeError`), with an audit `logger.warning` line.
- `generate.py` repair-guidance injection is sanitized (`re.sub` control-char strip + 300-char clamp), appended as a separate system message (never concatenated into user text), only when `eval_attempts > 0` and `reason` is a `str`.
- All new/edited nodes return `{**state, ...}`; `eval`/`eval_attempts`/`eval_decision` confirmed unreachable from `AgentResult.to_dict()` (respond.py never reads them; `AgentResult` dataclass has no such fields) — verified by `test_no_eval_fields_leak_into_result`.
- `EVAL_MAX_ATTEMPTS` hard-clamped to `[0,3]`; `graph.py` docstring updated with the new node names and the eval/eval_attempts/eval_decision collision note.
- Tests are deterministic, non-tautological, and the `await_count` 2→3 change is justified with an inline comment (FakeEmbedder top score ~0.52 < default `EVAL_STRONG_SCORE`=0.75).
- No unused imports/dead code found in `evaluate.py`, `manager.py`, `generate.py`, `graph.py`.
- `pytest -q` → 138 passed, confirmed locally.

## Notes for follow-up
- Once the CRITICAL is fixed, consider a matching unit test (`evaluate_node` with `mock_llm.return_value = "[1,2,3]"` or `"true"`) asserting fail-open, to lock the regression in.
