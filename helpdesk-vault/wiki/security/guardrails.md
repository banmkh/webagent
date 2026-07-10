---
type: security
tags: [guardrails, idor, prompt-injection, plan-store, single-use, invariants, secrets]
updated: 2026-07-09
status: current
sources: ["src/copilot/actions.py", "src/copilot/guardrails.py", "src/copilot/store.py", "src/copilot/graph.py", "src/copilot/nodes/plan.py", "src/copilot/nodes/execute.py", "src/copilot/nodes/generate.py", "src/copilot/nodes/evaluate.py", "src/copilot/nodes/classify.py"]
---

# Guardrails — the invariant set

**TL;DR:** This page is the consolidated "never do X" set that keeps the co-pilot safe: identifiers
never come from the LLM, the `HTTPCall` is always re-derived at dispatch, plans are single-use via
an atomic claim, L3 verification happens before the claim so failures are retryable, the QA/critic
prompts carry no tool schema, and secrets never reach the logs. Each invariant below names the
exact code that enforces it.

## 1. IDOR-argument rejection

Actions accept only a declared allow-list of argument keys, and identifier-shaped keys are
rejected outright so a user (or an injected prompt) can never target **another** user's records.
`_validate_args` (`src/copilot/actions.py:68`) runs two checks per argument:

1. **Not in the action's allow-list** → `ActionError("unexpected argument key")`.
2. **IDOR-shaped** → `ActionError` "IDOR-rejected key".

An IDOR key is detected by `_is_idor_key` (`src/copilot/actions.py:25`): the key is in the exact
set `_IDOR_EXACT = {"id", "org_id", "user_id", "session_id"}` (`src/copilot/actions.py:22`) **or**
it ends with `_id`.

## 2. Identifiers come only from `ActionBuildCtx`

The identifiers an action needs (like the acting user) are injected server-side from the frozen
`ActionBuildCtx(session_ref, user_ref)` — "never from LLM args". For example `checkout` and
`delete_account` build their request body with `user_ref = ctx.user_ref`, taken from the trusted
host context, not from anything the model produced. Full mechanics:
[[wiki/concepts/actions-and-adapters]].

## 3. The HTTPCall is always re-derived at dispatch

`plan_node` builds the `HTTPCall` to validate the args, then **deliberately discards** it, because
"storing method/path/body creates a stale second source of truth" (`src/copilot/nodes/plan.py`).
The stored plan holds only `{action_name, action_args, sensitivity, adapter, consequences}` — see
the doc-drift note in [[wiki/architecture/state-and-results]]. Both dispatch sites then rebuild the
call from the stored `(action_name, action_args)` via `get_action(...).build`:

- `execute_node` (`src/copilot/nodes/execute.py:13`) re-derives for the L1 in-graph path.
- `run_confirm` (`src/copilot/graph.py:202`) re-derives for the confirmed L2/L3 path.

So even if a stored plan were tampered with, the actual HTTP request is always regenerated from the
registry's `build` function, never from stored request fields.

## 4. Atomic single-use plan claim

A staged plan must be executable **exactly once**. The `PlanStore` Protocol
(`src/copilot/store.py:29`) defines `create_plan`, `get_plan(plan_id, session_ref)` (an ownership
check), and `claim_plan(plan_id, session_ref)` (the atomic single-use gate). Two errors distinguish
the failure modes (`src/copilot/store.py:21`): `PlanNotFound`, and `PlanConflict` ("no longer
pending: executed, expired, or wrong session").

- **`PgPlanStore`** (`src/copilot/store.py:138`) survives restarts and is atomic across workers. Its
  `claim_plan` (`src/copilot/store.py:187`) issues a single conditional UPDATE:
  `UPDATE plan SET claimed = true WHERE id = %s AND session_ref = %s AND claimed = false AND
  expires_at > now() RETURNING …`. Concurrent claims serialize on the row lock and exactly one
  wins; if nothing was updated, a follow-up `_fetch` distinguishes `PlanNotFound` from
  `PlanConflict`.
- **`InMemoryPlanStore`** (`src/copilot/store.py:51`) is **single-process only** — multi-worker
  deployment would break single-use. It guards state with an `asyncio.Lock`, does its ownership
  check inside the lock (closing the TOCTOU window), and on claim verifies the plan is pending and
  not expired (tz-normalizing naive datetimes) before flipping it to "executed", else raises
  `PlanConflict`.

`_row_to_plan` (`src/copilot/store.py:120`) projects the Postgres `claimed` boolean into the same
`status` string the in-memory store uses, so both implementations return an **identical** plan
shape to callers.

## 5. L3: verify before claim (failed verify is retryable)

In `run_confirm`, L3 verification runs **before** the plan is claimed. A failed verification returns
`blocked` **without** consuming the plan, so the user can retry with the right code. This is the
whole reason verification and claiming are separate steps.

## 6. `run_confirm`'s five documented invariants

`run_confirm` (`src/copilot/graph.py:202`, docstring at `graph.py:214-221`) is the standalone,
non-graph entry for executing a confirmed plan. Its steps, in order:

1. **Ownership check** — `get_plan(plan_id, session_ref)`; a `PlanNotFound` returns
   `refused` / `plan_not_found`.
2. **Action lookup** — `get_action(name)`; `None` returns `refused` / `unknown_action`.
3. **L3 verify before claim** — if the action is L3 and **not** `dev_mode`, hard-refuse:
   `blocked` / `verification_unavailable`. In `dev_mode`, construct a `DevStubVerifier` and call
   `enforce_verification`; a `VerificationError` returns `blocked` / `verification_failed`
   **without claiming** the plan (retryable). See [[wiki/security/sensitivity-model]].
4. **Atomic claim** — `claim_plan`; `PlanNotFound` → `plan_not_found`, `PlanConflict` →
   `plan_not_pending`.
5. **Re-derive and dispatch** — build `ActionBuildCtx(session_ref, user_ref)`; `action.build` (an
   `ActionError` → `refused` / `action_build_error`); `get_adapter("api").execute` (an exception →
   `refused` / `execution_failed`); wrap the `StepResult` into an `AgentResult(EXECUTED)`.

The docstring frames these as five invariants: (1) L3 enforce-verification before claiming, failed
verify does not consume the plan; (2) atomic single-use claim (`PlanConflict` on the second
attempt); (3) HTTPCall re-derived from the stored `(action_name, args)` via `get_action().build`,
never stored method/path/body; (4) level non-downgrade — sensitivity read from the registry, not a
stored int; (5) outside `dev_mode`, L3 hard-refuses instead of using the stub verifier.

## 7. Prompt-injection containment

The knowledge-QA path treats retrieved corpus text as **untrusted**:

- The `generate` and `evaluate` nodes carry **no action catalog and no tool schema** in their
  prompts — "even a malicious corpus chunk has nothing to invoke"
  (`src/copilot/nodes/generate.py`, `src/copilot/nodes/evaluate.py`).
- On a regenerate pass, the critic's `reason` is `_sanitize_reason`'d (control characters stripped,
  clamped to 300 chars) and appended as a **labeled system note** — it is never concatenated into
  the user text (`src/copilot/nodes/generate.py`). See [[wiki/concepts/abstain-and-critic]].
- The `classify` prompt forbids the model from emitting any `*_id`, `sensitivity`, or `risk` field
  and only permits choosing an action when the request clearly maps to exactly one listed action
  (`src/copilot/nodes/classify.py`).

## 8. Never log secrets

Logging discipline is explicit across the codebase: log the exception **TYPE only**, never the
message, when a message could carry sensitive data.

- `classify_node` logs only the exception type on failure — "a silent swallow here once hid a hard
  402" from the LLM provider, so the type is preserved even though the body is not.
- The `PgPlanStore` schema bootstrap logs only the exception **type**, because psycopg errors can
  embed the full DSN and its credentials ([[wiki/architecture/http-api]]).
- `config.py` and `llm.py` both carry standing instructions never to log the API key, the service
  token, or the messages array. See [[wiki/llm/failure-modes]].

## The plan store Protocol and its two implementations

Summarized under invariant 4 above: one `PlanStore` Protocol (`src/copilot/store.py:29`), two
implementations — `PgPlanStore` for durable, multi-worker-safe, atomic claims, and
`InMemoryPlanStore` for single-process dev. The app picks `PgPlanStore` when `DATABASE_URL` is set,
else `InMemoryPlanStore` ([[wiki/architecture/http-api]], [[wiki/knowledge/database]]).

## User authentication — guest vs authenticated (CDP-style)

Distinct from the shared `COPILOT_SERVICE_TOKEN` service-to-service gate, the co-pilot gates its
**action features** behind a verified per-user identity, modeled on the [Coinbase CDP JWT
flow](https://docs.cdp.coinbase.com/get-started/authentication/jwt-authentication):

- The host mints a **short-lived signed JWT** (`EdDSA`/`ES256`, `exp`/`nbf`/`iss`/`aud`, `sub`=user,
  `roles`), the widget forwards it per request (a `getAuthToken` callback merged into
  `host_context.auth_token`), and `src/copilot/auth.py` `verify_user_token` checks the **signature**
  against the configured public key. The signature is the only trust anchor — identity and roles
  come **only from verified claims**, never from the untrusted `host_context.user_ref`, which is
  overridden with the verified `sub` so action identifiers can't be spoofed.
- **Capability split:** a guest (no/invalid/expired token) may use the question/RAG (docs) path
  only; `plan_node` refuses any action with `refusal_code=authentication_required`
  (`src/copilot/nodes/plan.py`), and `/v1/confirm` 401s a guest.
- **Fail-closed + opt-in:** any verification failure → guest. Gating is enforced only once
  `COPILOT_AUTH_PUBLIC_KEY` is configured (open dev otherwise), mirroring the service-token default.
  The LLM/classify never sets `authenticated` — it is set by the HTTP layer, the auth boundary.

Config keys: [[wiki/ops/configuration]] (`COPILOT_AUTH_PUBLIC_KEY` / `_PATH`, `COPILOT_AUTH_ISSUER`,
`COPILOT_AUTH_AUDIENCE`, `COPILOT_AUTH_ALGORITHMS`). This is the first slice of the "Signed host
identity → RBAC" roadmap item; role-based action allow-lists build on the verified `roles`.

## See also

- [[wiki/security/sensitivity-model]] — the L1/L2/L3 tiers, verifier, and fail-fast config
- [[wiki/concepts/actions-and-adapters]] — `_validate_args`, `ActionBuildCtx`, the adapters
- [[wiki/concepts/abstain-and-critic]] — critic-reason sanitization and the bounded loop
- [[wiki/architecture/agent-graph]] — where `execute` and `run_confirm` sit
- [[wiki/architecture/state-and-results]] — why the plan discards method/path/body
- [[wiki/knowledge/database]] — the `plan` table backing `PgPlanStore`
- [[wiki/security/ssrf-defense]] — the crawler-side network guard
- [[overview]]
