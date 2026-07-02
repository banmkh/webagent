# Evaluation

## Verdict
PASS

## Acceptance criteria
- ✅ Grounded answer → answered+citations — `test_strong_score_short_circuits_critic` (tests/test_eval_critic.py:276-298); `test_manager_sends_when_above_threshold`.
- ✅ Low-groundedness → regenerate once then abstain (status `answered`, `ABSTAIN_ANSWER`, `citations=[]`) — `manager.py:62-70`, `test_manager_abstains_when_attempts_exhausted` (tests/test_eval_critic.py:141-149), `test_bounded_regenerate_calls_answerer_exactly_once_plus_max_attempts` (asserts `result.status==STATUS_ANSWERED`, `result.answer==ABSTAIN_ANSWER`).
- ✅ Strong retrieval short-circuits critic — `graph.py:75-82` `_after_generate`; test asserts `critic_called["count"]==0`, `await_count==2` (classify+generate only).
- ✅ Non-dict/malformed critic JSON → fail-open, never crashes — `jsonutil.py:35-36` isinstance(dict) enforcement + `evaluate.py:65-77` catch-all + `manager.py:42-46` belt-and-suspenders guard. Verified live via `test_evaluate_node_non_object_json_fails_open` (parametrized array/bool/int/str/null) and `test_manager_tolerates_non_dict_eval`. code_review_recheck.md confirms the original CRITICAL is closed; independently traced the code path myself and confirms.
- ✅ EVAL_ENABLED=false unchanged path — `graph.py:76-77`; `test_eval_disabled_path_unchanged` asserts critic never called, `await_count==2`, `final_state["eval"] is None`.
- ✅ Deterministic offline tests, 107→144 — ran `. .venv/bin/activate && python -m pytest -q` myself: **144 passed in 2.17s**.
- ✅ No regressions; bounded cycle; defensive parsing; internal fields never leak; EVAL_MAX_ATTEMPTS clamped [0,3] — `manager.py:30-36` `_clamp_int`, `config.py` clamp tests (tests/test_eval_critic.py:225-232), `test_no_eval_fields_leak_into_result`.
- ✅ Scope boundary — `git diff --stat -- actions.py guardrails.py sensitivity.py retrieve.py respond.py result.py widget/` returned empty (verified directly). Touched: config.py, graph.py, state.py, nodes/classify.py (hoist), nodes/generate.py, jsonutil.py(new), nodes/evaluate.py(new), nodes/manager.py(new), tests/**. classify.py/jsonutil.py touched only for the documented CRITICAL-fix hoist — matches allowed exception.

## Reviewer / QA roll-up
- Design pattern: PASS — no CRITICALs (only LOW/MEDIUM, MEDIUM resolved by hoist per recheck).
- Code review: PASS (recheck) — original CRITICAL (non-dict JSON → AttributeError crash) resolved and independently confirmed.
- Security: PASS — no MEDIUM+ open.
- QA: PASS — 144/144, two independent runs, offline invariant held, scope confirmed.

## Scope
- In-scope: ✅ — matches Task Template boundary (`src/copilot/{config,state,graph,jsonutil,nodes/evaluate,nodes/manager,nodes/generate,nodes/classify}.py` + `tests/**`).
- Out-of-scope edits: none found.

## Notes
- Loop cycle: 1 of 3.
