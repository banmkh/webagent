---
type: security
tags: [idor, identifiers, invariants]
updated: 2026-07-16
status: current
sources: ["src/copilot/actions.py"]
---

# Identifier safety — IDOR rejection + ctx-only identifiers

Two invariants keep identifiers out of the LLM's reach.

**IDOR-argument rejection.** Actions accept only a declared allow-list of argument keys; identifier-shaped keys are rejected outright so a user — or an injected prompt — can never target **another** user's records. `_validate_args` (`src/copilot/actions.py:68`) runs two checks per argument: not in the allow-list → `ActionError("unexpected argument key")`; IDOR-shaped → `ActionError` "IDOR-rejected key". `_is_idor_key` (`src/copilot/actions.py:25`) flags a key in `_IDOR_EXACT = {"id", "org_id", "user_id", "session_id"}` (`src/copilot/actions.py:22`) **or** ending in `_id`.

**Identifiers from `ActionBuildCtx` only.** The identifiers an action needs are injected server-side from the frozen `ActionBuildCtx(session_ref, user_ref)` — never from LLM args. `checkout` and `delete_account` set `user_ref = ctx.user_ref` from the trusted host context. Mechanics: [[wiki/concepts/actions-and-adapters]].

Hub: [[wiki/security/guardrails]]
