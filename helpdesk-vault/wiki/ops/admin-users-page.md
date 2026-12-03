---
type: ops
tags: [admin, accounts, extension, security]
updated: 2026-12-03
status: current
sources: ["src/copilot/admin_panel.py", "src/copilot/admin_users.py", "src/copilot/admin_page.py", "src/copilot/ext_routes.py", "tests/test_admin_panel.py"]
---

# User management page (`/admin/users`)

**TL;DR** A signed-in admin sees who uses the extension and how much, and can create an account, set its daily quota, lock it, reset its password and sign out its devices. It shows counters and 👍/👎 notes, never conversations or page content. It exists only while `COPILOT_EXTENSION_ENABLED` is on.

## Admins
- Separate from extension accounts ([[accounts-and-quota]]): tables `admin_user` and `admin_session`. An extension token, an extension password or the service token does not open the page, and an admin session does not open `/v1/admin/*` outside the panel.
- **Create or reset, on the server only:** `python -m copilot.admin_users set <username>` (in production inside the `copilot` container). It prints a random 24-character password once. That password must be changed at the first sign-in; until then every other call answers 403 `password_change_required`.
- **Password rules** (`admin_password_problem`): 12 to 128 characters, at least 6 different ones, and not too similar to the username, the product names, the old password or common passwords. Letter swaps (`W3b-Ag3nt`) are undone before comparing.

## Session and protection
- Cookie `wa_admin`: HttpOnly, Secure, SameSite=Strict, path `/v1/admin/panel`, 8 hours. The database keeps only its sha256. Sign-out, any password change and `admin_users set` end sessions on the server.
- Changes also need the header `X-WebAgent-Admin: 1`, which another site cannot send without a refused CORS preflight.
- Failed sign-ins: 10 per address and 50 per username in 15 minutes. The second is high so that strangers cannot lock the admin out.
- The page has a nonce Content-Security-Policy (`default-src 'none'`), cannot be framed, and writes server data as text only.
- Passwords are masked in the trace by key name; `admin.*` events record who signed in and what was changed.

## API (`/v1/admin/panel`)
| Call | Does |
|---|---|
| `POST /login`, `POST /logout`, `GET /me`, `POST /password` | session and own password |
| `GET /summary` | accounts with messages, cost and devices (today, 7 days), hand-made tokens, guests as one group, totals |
| `GET/POST /accounts`, `PATCH /accounts/{username}` | the same handlers as `/v1/admin/ext/accounts`; PATCH also takes `reset_password: true` (new password shown once) and `sign_out: true` |
| `GET /feedback` | the same handler as `/v1/admin/ext/feedback`, without the stored cases |

## Not there
- Deleting an account (locking is enough for now and can be undone), more than one admin role, an audit page.

Related: [[accounts-and-quota]], [[user-feedback]], [[deploy-aws]].
