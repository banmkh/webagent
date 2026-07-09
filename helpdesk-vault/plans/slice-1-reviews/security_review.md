# Security Review

## Status
FAIL — two MEDIUM+ findings must be resolved before EVALUATE.

---

## Findings

### Invariant verification

**Invariant 1 — Level non-downgrade: ENFORCED.**
`plan_node` reads `action.sensitivity` directly at `nodes/plan.py:57`; `guard_node` re-reads via `get_action()` at `nodes/guard.py:25`; `run_confirm` reads `registered_sensitivity = action.sensitivity` at `graph.py:177`. No LLM output touches the level at any point.

**Invariant 2 — IDOR / scope-widening arg rejection: ENFORCED.**
`_validate_args` is called first in every build function (`actions.py:91, 109, 127, 154, 179`). `ActionBuildCtx` is built from `host_context` at `nodes/plan.py:42-45` and `graph.py:199`; never from LLM args.

**Invariant 3 — Fresh-context re-verify on confirm: ENFORCED.**
`run_confirm` takes `host_context` from the live confirm request (`graph.py:160-161`), builds a new `ActionBuildCtx` (`graph.py:199`), and calls `action.build(action_args, ctx)` (`graph.py:201`). The stored `method/path/body` fields in the plan dict are never consulted on the confirm path.

**Invariant 4 — Single-use plan claim: ENFORCED within a single process.**
`claim_plan` sets `status="executed"` inside `asyncio.Lock` (`store.py:88-100`); a second attempt raises `PlanConflict` → `STATUS_REFUSED`. See MEDIUM finding below for the multi-replica gap.

**Invariant 5 — L3 second-factor lock: ENFORCED.**
`enforce_verification` is called before `claim_plan` at `graph.py:185-188`. Missing or wrong code raises `VerificationError` → `STATUS_BLOCKED`; no claim is issued and no side effect occurs.

---

### Security findings

- **HIGH** `app.py:49-58, 101-103` — The `/v1/chat` and `/v1/confirm/{plan_id}` endpoints carry no authentication at the service layer. `session_ref` and `user_ref` in `HostContextModel` are entirely caller-supplied with no server-side verification. An attacker who can reach the agent port can (a) trigger L2/L3 plans scoped to any `user_ref` they name, and (b) claim another user's plan by supplying a known or guessed `session_ref`. The design relies on an upstream auth proxy enforcing caller identity; that proxy must be a hard deployment gate, not optional. Hardening: add a signed-session token (e.g., HMAC of `session_ref` using a shared secret) that the service verifies before accepting `host_context`, or enforce network-level isolation so the port is unreachable without the proxy.

- **MEDIUM** `config.py:29` — `DEV_VERIFY_CODE` defaults to `"000000"` in `load_config()` and is the same default shown in `.env.example`. If deployed to production without overriding this variable, the L3 second-factor gate is bypassed with a publicly-known code. No startup guard rejects a trivially-weak or default code. Remediation: add a startup assertion that rejects `dev_verify_code` matching `"000000"` or being fewer than 6 characters when running outside a `DEV` flag, and/or add a `DevStubVerifier`-is-active check that fails hard in non-dev environments.

- **MEDIUM** `store.py:88-100` — `InMemoryPlanStore.claim_plan` uses `asyncio.Lock`, which scopes atomicity to a single process. With multiple uvicorn workers (`--workers N`) or multiple container replicas, two concurrent confirm requests for the same `plan_id` can each pass `claim_plan` in their respective processes, executing the plan twice. The asyncpg seam is documented but not yet enforced at deploy time. Remediation: require the asyncpg-backed store (atomic `UPDATE … SET status='executed' WHERE status='pending'`) for any multi-process or multi-replica deployment; add a startup assertion or compose-level guard that errors when worker count > 1 and InMemoryPlanStore is active.

- **LOW** `nodes/execute.py:30-34` — The L1 autonomous execution path reconstructs `HTTPCall` from stored `method/path/body` in plan state rather than re-calling `action.build()`. Safe within the current single-request flow (plan state is never externalized for L1), but diverges from the re-derive pattern used correctly in `run_confirm`. If L1 plan state is ever persisted for audit or retry, this path could trust a stale or tampered call shape. Remediation: align with `run_confirm` and re-derive via `get_action(action_name).build(action_args, ctx)`.

---

## Passing

- Level non-downgrade enforced at `plan.py:57`, `guard.py:25`, `graph.py:177`; LLM output never sets or lowers sensitivity.
- `_validate_args` allow-list + `_id`-suffix check enforced before every HTTP call; `ActionBuildCtx` identifiers are registry-injected, not LLM-supplied.
- `run_confirm` re-derives `HTTPCall` via `action.build()`; stored method/path/body are not used on the confirm path.
- L3 second-factor gate fires before `claim_plan`; a failed verify leaves the plan unclaimed and returnable.
- OpenRouter API key is never logged (`llm.py:24`; config comment at `config.py:6`); all exceptions are caught and produce a uniform error shape without internals (`app.py:31-35, 77, 126`).
- `ui_automation` stub raises `NotImplementedError` at execute time; all catalog actions register `adapter="api"` (the default), so no current LLM-reachable path touches the stub.
- User message enters the LLM only as `{"role": "user", ...}`; the system prompt is built server-side from the registry with no user-controlled interpolation (`nodes/classify.py:16-51`). Successful prompt injection can only affect `action_name`/`action_args`, both of which are validated server-side before any dispatch.
- `plan_id` is a UUID4 (`store.py:64`); `session_ref` scoping in `get_plan`/`claim_plan` provides per-session isolation within the in-memory store.
- Dependencies are version-pinned in `pyproject.toml`; no unpinned or untrusted sources.

---

## Out of scope / assumptions

- Tests (`tests/`) not audited — focused on implementation contracts only.
- Widget stub (`widget/`) not audited — it is a minimal front-end POST shim with no auth or secrets.
- Host API at `HOST_API_BASE_URL` is treated as a trusted internal endpoint (the co-pilot issues requests against it but cannot control its base URL from user input).
- SSRF via query parameters is out of scope: `quote(query.strip(), safe='')` URL-encodes all special characters, and the base URL is config-only.
