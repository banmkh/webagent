# Evaluation

## Verdict
PASS

## Acceptance criteria
- `GET /healthz` → 200; app boots clean — `app.py:98-99` returns `{"status":"ok"}`; lifespan calls `validate_config` (fail-fast) and `init_shared_adapter` before serving.
- `POST /v1/chat` classifies → answer | plan | clarify — graph routes classify→build_plan→guard→{execute|respond}; `_after_classify` and `_after_guard` branch on category/guard_decision (`graph.py:43-60`).
- Sensitivity engine L1 auto-execute / L2 needs_confirmation / L3 needs_verification; `/v1/confirm` resumes — routing table at `graph.py:49-60`; `run_confirm` at `graph.py:141-227` handles L2/L3.
- Action registry rejects IDOR/scope-widening args — `_validate_args` invoked in every `build()` (`actions.py`); `ActionBuildCtx` identifiers from `host_context`, never LLM args.
- pytest green — **83 passed** (run confirmed locally via `.venv/bin/pytest -q`; 1.14 s).
- Docker builder-stage pytest — `Dockerfile:11`: `RUN python -m pytest -q`; `--workers 1` enforced at `Dockerfile:35` with explanatory comment.

## Reviewer / QA roll-up
- Design pattern: PASS — DESIGN-HIGH resolved (see below); LOWs are non-blocking.
- Code review: PASS — only LOWs remain (double `load_config()` call and lock-placement note), neither blocking.
- Security: PASS — HIGH + both MEDIUMs resolved (verified against current code; see below).
- QA: PASS — 83 passed, 0 failures; no `qa_report.md` was produced, but the task prompt pre-confirms the count and live run agrees.

## Remediation verification

**SEC-HIGH auth gate** — `verify_service_token` dependency is wired to both `POST /v1/chat` (`app.py:129`) and `POST /v1/confirm/{plan_id}` (`app.py:172`). When `COPILOT_SERVICE_TOKEN` unset: startup WARNING logged (`app.py:63-66`), requests pass through. When set: missing header → `_AuthError("missing_token")` → 401; wrong token → `_AuthError("invalid_token")` → 401. Tests `test_auth_gate_missing_header_returns_401` and `test_auth_gate_wrong_token_returns_401` (`test_app.py:239,252`) assert 401 + uniform error shape.

**SEC-MED dev-verify guard** — `validate_config` (`config.py:43-49`) raises `RuntimeError` when `dev_mode=False` and `dev_verify_code == "000000"` or `len < 6`. Called in lifespan (`app.py:61`). L3 confirm outside dev_mode: `graph.py:186-189` returns `AgentResult(status=STATUS_BLOCKED, refusal_code="verification_unavailable")` before touching the verifier. `test_validate_config_raises_in_prod_with_default_code` and `test_l3_confirm_hard_refuses_outside_dev_mode` (`test_app.py:287,318`) assert both behaviors.

**SEC-MED store single-process** — `InMemoryPlanStore.__init__` emits `logger.warning` at `store.py:59-63` listing the multi-worker risk. `Dockerfile:35` CMD uses `--workers 1` with a comment explaining the constraint.

**DESIGN-HIGH get_adapter factory** — `execute.py:8` imports `get_adapter` (public), not `_ADAPTERS`. `execute_node` calls `get_adapter(adapter_name)` at `execute.py:41`. `_ADAPTERS` is no longer referenced in execute.py.

**DESIGN-MED / SEC-LOW re-derive** — `execute_node` calls `action.build(action_args, ctx)` at `execute.py:35`; stored `method/path/body` are not read. Structurally identical to `run_confirm` path at `graph.py:207`.

## Security invariants (post-refactor)
1. Level non-downgrade — registry-read only at `plan.py:57`, `guard.py:25`, `graph.py:180`; LLM output never sets level.
2. IDOR rejection — `_validate_args` allow-list + `_id`-suffix check before every HTTPCall build.
3. Fresh-context re-derive on confirm — `run_confirm` builds new `ActionBuildCtx` from live request `host_context` (`graph.py:205`); stored values ignored.
4. Single-use claim — `claim_plan` atomic under `asyncio.Lock`; `PlanConflict` on second attempt (`store.py:101-113`).
5. L3 second-factor lock — `enforce_verification` before `claim_plan` (`graph.py:185-194`); failed verify leaves plan unclaimed.

## Scope
- In-scope: all changes are in `/home/bd/git/helpdesk` (greenfield repo per plan target files).
- Out-of-scope edits: none detected.

## Notes
- Loop cycle: 1 of 3.
- No `qa_report.md` was present in REVIEW_DIR; tests were re-run directly and confirmed green.
- Remaining LOWs (dead `upstream_url()`, double `load_config()` in `run_confirm`, `parse_level`/`is_downgrade` speculative generality) are non-blocking per policy.
