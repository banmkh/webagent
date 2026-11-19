---
type: concept
tags: [extension, accounts, quota, guest, history, auth, security]
updated: 2026-11-20
status: current
sources: ["src/copilot/accounts.py", "src/copilot/ext_routes.py", "src/copilot/token_store.py", "src/copilot/app.py", "src/copilot/db.py", "tests/test_ext_accounts.py", "tests/test_pg_integration.py"]
---

# Extension accounts, guests and daily quota (PR1b)

**TL;DR:** extension users either **sign in** (username + password, hashed with scrypt) or run as a **guest** (an anonymous device token). Both identities ride the PR1 personal `wa_pt_` tokens ([[wiki/concepts/open-web-extension]]).
- **Accounts** get a larger daily message quota, which the admin can override per account, plus server-side history.
- **Guests** get a small quota, a spend cap shared by all guests each day, and history kept on the device only.

Counters live in Postgres and survive restarts. Everything is off unless `COPILOT_EXTENSION_ENABLED` is set; with it off, every route answers the default 404.

| identity | `user_ref` | how it is obtained | quota / day | history |
|---|---|---|---|---|
| account | `ext-user:<username>` | `POST /v1/ext/register` (`COPILOT_EXT_SIGNUP=invite\|open`) or `/login` | `COPILOT_EXT_QUOTA_ACCOUNT` (200) or the per-account value | server, `COPILOT_EXT_HISTORY_DAYS` (30) |
| guest | `ext-guest:<uuid>` | `POST /v1/ext/guest` (`COPILOT_EXT_GUEST_ENABLED`) | `COPILOT_EXT_QUOTA_GUEST` (20) plus the shared `COPILOT_EXT_GUEST_DAILY_COST_USD` (1.0) | device only |
| admin-minted | `ext-user:<input>` | `POST /v1/admin/extension-tokens` (PR1) | account default | server |

## Passwords and sign-in
- **Hashing:** `hashlib.scrypt` (N=2¹⁴, r=8, p=1, 32-byte key, 16-byte salt), stored as `scrypt$N$r$p$salt$key`.
- **Password policy:** 8–128 characters, no leading or trailing whitespace.
- **Usernames:** lowercase, matching `^[a-z0-9][a-z0-9._@+-]{2,63}$`.
- **Failed sign-in:** a wrong username, a wrong password and a disabled account all return the same 401 `invalid_credentials`. Exactly one scrypt runs in every case (against a dummy hash for an unknown user), so timing does not reveal which usernames exist.
- **Throttles:**

  | what | limit | window |
  |---|---|---|
  | failed logins per IP | 10 → 429 | 15 min |
  | failed logins per username | 10 → 429 | 15 min |
  | registrations per IP | 5 | 1 hour |
  | guest tokens per IP | `COPILOT_EXT_GUEST_MINTS_PER_IP_DAY` (5), persisted | UTC day |

  The IP is the real client because prod uvicorn trusts Caddy's `X-Forwarded-For` ([[wiki/ops/deploy-aws]]).
- **Signup mode:** `COPILOT_EXT_SIGNUP` is `off` (default), `invite` or `open`. `invite` requires `COPILOT_EXT_INVITE_CODE` of at least 12 characters, compared in constant time.
- **Tokens:** responses carry `Cache-Control: no-store`. `logout` revokes the current token. An admin `PATCH` that disables an account or changes its password **revokes every token** of that identity.

## Quota
- **What counts:** only *new user messages*, i.e. `/v1/chat` and `/v1/chat/stream` requests without `tool_results`. UI-loop continuation steps do not count; the per-token rate limit and the 8-step cap bound them.
- **Billed cost** (`usage.cost`) is recorded on every request, per identity. For guests it is also added to the shared `ext-guest:*` row.
- **The check runs in the endpoint before any work**, so a stream gets a JSON 429 rather than an SSE error.
- **Errors:**
  - `quota_exceeded`: the message carries the UTC reset time.
  - `guest_budget_exhausted`: all guests together reached today's spend cap. Accounts are unaffected.
- `/v1/ext/me`, `/v1/ext/history` and `/v1/events` authenticate without spending the per-token request budget.

## History
- **Stored, accounts only:**
  - the user's message on a new turn;
  - the assistant's outcome whenever the loop stops: answer, question, card or refusal summary, plus status meta.
- **Never stored:**
  - `execute` step descriptors, so fill values never reach history;
  - page snapshots.
- **Masking:** secret-looking strings are masked with the trace masker before storage (password phrases, card numbers, keys, JWTs).
- **Retention:** rows older than `COPILOT_EXT_HISTORY_DAYS` are pruned on write.
- **User control:** `GET /v1/ext/history?limit=` (≤ 500) and `DELETE /v1/ext/history` belong to the user.

## Storage
Postgres tables, mirrored in `db/schema.sql`:
- `ext_account`: unique username.
- `ext_usage`: primary key `(user_ref, day)`; messages and cost, written by upsert.
- `ext_history`: indexed on `(user_ref, ts)`.
- An index on `extension_token(user_ref)` serves `revoke_user`.

In-memory twins back dev and tests.

## Residual / not yet
- Login and registration windows are per process, so a restart resets them. Guest-mint and quota counters persist.
- No self-service account deletion or password reset yet; the admin `PATCH` sets a new password. Email flows are deferred.
- The shared guest budget is checked against spend already recorded, so concurrent requests can overshoot it by one request each.

Back: [[wiki/concepts/open-web-extension]] · Plan: [[plans/page-aware-planner-aws]] (PR1b)
