---
type: security
tags: [verification, l3, second-factor, challenge-code, single-use, retryable, host-delegated]
updated: 2026-08-26
status: current
sources: ["src/copilot/guardrails.py", "src/copilot/graph.py", "src/copilot/app.py", "src/copilot/store.py", "db/schema.sql", "tests/test_verify_challenge.py"]
---

# L3: the second factor — host-delivered one-time challenge

**TL;DR** — Since 2026-08-26 L3 has a **real** second factor. When a plan reaches
`needs_verification` (from `/v1/chat` or `/v1/revise`) the planner mints a random 6-digit
one-time code, stores only its HMAC on the plan row, and hands the code to the trusted host
backend in the **`X-Copilot-Challenge` response header** — never the JSON body, so a proxy
that forwards the body verbatim to the widget cannot leak it. The host delivers it out-of-band
(site message / email); the user types it into the Verify card; `/v1/confirm` checks it in
constant time, counts misses, and burns the plan at the attempt cap. The static
`DEV_VERIFY_CODE` survives only as a dev-mode fallback.

## Verify before claim (unchanged principle)

In `run_confirm`, L3 verification runs **before** the plan is claimed. A wrong code returns
`blocked` **without** consuming the plan, so the user can retry — up to the cap. This is the
whole reason verification and claiming are separate steps. See [[wiki/security/guardrails/plan-claim]].

## Mechanics

| Step | Where | Detail |
|---|---|---|
| Mint | `app.py` `_mint_challenge` | host_delegated mode only. `guardrails.make_challenge_code()` (CSPRNG, `CHALLENGE_DIGITS`=6). |
| Store | `store.create_plan(..., verify_hash=)` | `verify_hash` = `hash_challenge(code, session_ref, pepper)` — HMAC-SHA256 keyed by `COPILOT_VERIFY_PEPPER` (falls back to the service token), salted with the owning session. Columns `plan.verify_hash`, `plan.verify_attempts` (`db/schema.sql`; `ALTER TABLE … ADD COLUMN IF NOT EXISTS` upgrades old volumes). |
| Deliver | host backend | Reads the header, sends the code to the user out-of-band. `plan.verification_channel` (`host_delivered` / `dev_code` / `unavailable`) drives the widget's hint (`VerifyHint`, `messages.tsx`). |
| Check | `graph.run_confirm` | `ChallengeVerifier.verify` — whitespace-normalized, `hmac.compare_digest`. Wrong → `store.record_verify_failure` (atomic `UPDATE … RETURNING`) → `blocked verification_failed`; at `COPILOT_VERIFY_MAX_ATTEMPTS` (3) the plan is claimed (burned) → `blocked verification_locked`, after which even the right code gets `plan_not_pending`. |
| Revise | `run_revise(verify_hash=)` | An L3 replacement plan gets its **own** fresh code (new header); the old code dies with the consumed plan. L1/L2 replacements store no digest and send no header. |

## Modes

- **host_delegated + dev mode** (current deployment): challenge accepted **and** `DEV_VERIFY_CODE`
  accepted as a fallback (local testing without a delivery channel).
- **host_delegated + prod** (`COPILOT_DEV_MODE=false`): challenge only — the dev stub is dead and the
  old `verification_unavailable` hard-refuse no longer applies.
- **No challenge on the plan** (dispatch mode — the widget talks to us directly, so there is no
  trusted deliverer — or a plan issued by `/v1/chat/stream`, whose SSE body has no safe per-result
  header): dev mode → dev stub; prod → `blocked verification_unavailable` (unchanged).

## Hygiene

The plain code exists only in the minting request's memory and the response header: never in the
plan store (digest only), never in logs (`tests/test_verify_challenge.py::test_code_never_logged`),
never in the JSON body. Hosts must not log it either.

See [[wiki/security/sensitivity-model]] for the L3 tier and [[wiki/security/guardrails]] (hub).
