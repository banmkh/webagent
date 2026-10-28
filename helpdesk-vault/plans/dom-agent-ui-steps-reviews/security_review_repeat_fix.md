# Security Review (repeat guard + has_value)

## Status
PASS (0 CRITICAL/HIGH/MEDIUM). pytest 773 passed/7 skipped; widget npm test 205 passed.

## Findings
- **[LOW]** `src/copilot/nodes/plan.py:53` — a legitimate deliberate repeat (e.g. clicking the same "add to cart" twice) right after a successful identical step is turned into `done`. Fail-safe (no action), only a usability cost; acceptable.
- **[LOW]** `src/copilot/app.py:490` — `except Exception` silently swallows store errors (no log). Fail-open to "guard not applied" is safe; consider a counts-only debug log.
- **[LOW]** `src/copilot/app.py:488` — `ok`/`plan_id`/`source` come from the client, so a client can only trigger a self-DoS `done` for plans in its own session.

## Passing
- `done` bypass: STATUS_DONE is set only in plan_node after a UI binding succeeded and matched the stored previous step. Nothing is dispatched on that path, so skipping guard cannot cause an action or skip a confirmation. A non-matching step still goes through guard and level evaluation. `ui_last_step` is built server-side only (never from request fields). The test asserts the adapter is not called and no plan is created.
- Plan lookup: `store.get_plan(plan_id, session_ref)` is owner-checked (in-memory under lock, Postgres UUID-validated and session-scoped). Bad or foreign ids raise PlanNotFound, which is caught and returns None. Plan contents are not logged. The answer text carries only tool verb and label, never fill values. A `tool_spec` of None is handled with `or {}`, and the kind must be `ui`.
- `has_value`: forced False when `_is_sensitive` is true (the flag, password, `cc-*`, one-time-code autocomplete, name tokens), on both the widget and the server. Server-side the check is a refactor of the old R2 logic with identical conditions. The widget sends a boolean only, and the test confirms no value strings in the payload. It is excluded from the preimage and fingerprint (asserted on both sides) and does not feed level rules. Rendered `filled` only for field tags, inside the nonce fence.
- Prompt: the new rule line is added inside `ui_rules_block()`, which is appended only when `ui is not None`. With the flag off, the prompt is byte-identical.
- Tests assert the repeat, different-target, different-args, failure-retry, other-session and unknown-id cases, plus sensitive forcing and fingerprint stability.

## Out of scope
- Postgres store was not exercised live; reviewed by reading only. Prior commits already reviewed.
