# Code Review

## Status
PASS

## Findings

- **[MEDIUM]** `src/copilot/actions.py:278` — `ApiExecutionAdapter.execute` opens a fresh `httpx.AsyncClient` (and therefore a fresh connection pool) on every call. The `async with` prevents a resource leak, but there is zero connection reuse across requests. On any moderately hot L1 path this becomes an O(n) connection-setup cost. Fix: lift the client into a class-level attribute initialised in `__init__` with an explicit `aclose()` call in a lifespan hook, or accept an injected `AsyncClient`.

- **[LOW]** `src/copilot/graph.py:183,206` — `load_config()` is called twice in `run_confirm`: once to obtain `dev_verify_code` (line 183) and again to obtain `host_api_base_url` (line 206). Each call reads `os.environ` and allocates a new frozen dataclass. Call once at function entry and reuse.

- **[LOW]** `src/copilot/store.py:81-86` — `get_plan` reads `plan["session_ref"]` outside the asyncio lock (lock is released after `_plans.get()`). Correct today because asyncio yields only at `await` points (none exist between lock exit and the `if` check), but the check conceptually belongs inside the lock alongside `claim_plan`'s equivalent check. Move the `if plan is None or plan["session_ref"] != session_ref` guard into the `async with` block to make the invariant explicit and safe against any future threadpool executor introduction.

- **[LOW]** `src/copilot/sensitivity.py:32` — `parse_level` uses `or` to chain two dict lookups: `_PARSE_MAP.get(value.upper()) or _PARSE_MAP.get(value)`. This works because all `SensitivityLevel` values are nonzero, but the intent is "fall back only when `None`". Replace with `result = _PARSE_MAP.get(value.upper()) if value.upper() in _PARSE_MAP else _PARSE_MAP.get(value)` or an explicit `if result is None` guard to make the intent unambiguous.

## Passing

- **Confirm-flow correctness**: `run_confirm` re-derives `HTTPCall` from stored `(action_name, args)` via `get_action().build()` (graph.py:199-201); stored `method/path/body` in the plan dict are never used in the confirm path.
- **Single-use claim**: `claim_plan` performs the existence, session, expiry, and status checks atomically under the asyncio lock before mutating `status` (store.py:88-100). `PlanConflict` is correctly raised on a second attempt.
- **L3 verify-before-claim ordering**: `enforce_verification` runs before `claim_plan` (graph.py:182-196); a bad code returns `blocked/verification_failed` without consuming the plan, allowing the user to retry on the same `plan_id`.
- **IDOR / scope-widening rejection**: `_validate_args` applies a two-step check — unknown key OR IDOR key — where `_is_idor_key` catches the four exact names plus any `*_id`-suffixed key (actions.py:21-82).
- **Plan sanitisation in `respond_node`**: `client_plan` for both `needs_confirmation` and `needs_verification` paths includes only `action_name`, `action_args`, `sensitivity` (plus `consequences`/`verification_required` for L3); `method`, `path`, `body`, and `adapter` are never exposed to the client (nodes/respond.py:47-65).
- **Uniform error shape**: all FastAPI error paths return `{"error": {"code": ..., "message": ...}, "correlation_id": ...}` via the `_error` helper and the `RequestValidationError` handler (app.py:31-41).
- **asyncio.Lock usage**: all mutations of `_plans` occur inside `async with self._lock` in `create_plan` and `claim_plan`; reads in `get_plan` are also covered.
- **Level non-downgrade**: `plan_node` and `run_confirm` both derive sensitivity exclusively from `action.sensitivity` (registry); LLM output and the stored `sensitivity_level` integer are never used for enforcement.
