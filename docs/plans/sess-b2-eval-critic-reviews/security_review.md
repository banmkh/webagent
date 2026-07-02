# Security Review

## Status
PASS

## Findings
None at MEDIUM+. No blockers.

- **LOW** `src/copilot/nodes/generate.py:38-43` — `repair_reason` is a critic-generated (LLM, not corpus/user) string injected as a labeled `system` message into the retry prompt; sanitization (control-char strip + 300-char clamp) is proportional for this action-free, no-tool-schema path, but note this pattern must NOT be reused as-is for any future action-adjacent critic without stricter isolation (already called out in plan decision 3).
- **LOW** `src/copilot/graph.py:75-83` — `_after_generate`/`_after_manager` call `load_config()` at invoke time (env-driven); acceptable for a single-process trusted-env deployment, but if config ever becomes runtime-mutable by an untrusted caller this would need re-validation. No evidence of that today.

## Passing
- **Isolation (req 1):** `git diff --stat -- actions.py guardrails.py sensitivity.py` is empty (unchanged). `evaluate.py`/`manager.py` import only `llm`, `config`, `jsonutil`, `knowledge`, `result`, `state` — nothing from `actions`/`guardrails`/`plan`/`store`. `_after_classify` in `graph.py:60-65` routes `category == "question"` only to `retrieve`, never `build_plan`.
- **Host-context/PII (req 2):** `evaluate_node`/`manager_node`/`generate_node` read only `message`/`rag_results`/`answer`/`eval`; grep confirms no `host_context`/`session_ref`/`user_ref`/`page_url` reference in any of the three files.
- **Fail-open (req 3):** `jsonutil.extract_json` raises `ValueError` on non-dict JSON (`jsonutil.py:35-36`); `evaluate_node`'s `except Exception` (`evaluate.py:72-77`) catches it → `_FAIL_OPEN_VERDICT` + `logger.warning` audit line. `manager_node` also has a belt-and-suspenders `isinstance(ev, dict)` guard (`manager.py:42-46`). Test `test_evaluate_node_non_object_json_fails_open` covers `[1,2,3]`/`true`/`42`/`"a string"`/`null`. Fail-open is a reasonable design given `retrieve_node`'s pre-generation `min_score` floor.
- **Defensive parsing (req 4):** `_clamp_int` (`manager.py:30-36`) rejects bool/non-int/out-of-range → 0 (FAIL); `answerable` defaults `False`; `{"answerable": true}` alone yields `groundedness=relevance=0` → never `send` (test `test_manager_missing_groundedness_does_not_send`).
- **Bounded loop (req 5):** `eval_max_attempts` hard-clamped `[0,3]` at `config.py:32`; counter incremented only in `manager_node` (`manager.py:61`), never derived from critic output; `test_bounded_regenerate_calls_answerer_exactly_once_plus_max_attempts` proves termination under an adversarial always-low critic.
- **No leak (req 6):** `respond.py` and `AgentResult.to_dict()` never reference `eval`/`eval_decision`/`eval_attempts`; `test_no_eval_fields_leak_into_result` asserts absence in the client dict. Critic prompt (`evaluate.py:31-42`) carries no action catalog/tool schema.
- 144/144 tests pass (`. .venv/bin/activate && python -m pytest -q`).

## Out of scope / assumptions
- Did not audit `retrieve.py`/`knowledge.py` internals (pre-existing, unchanged) or OpenRouter transport-layer security.
- Assumed single-process trusted deployment per CLAUDE.md (single uvicorn worker until persistent store lands).
