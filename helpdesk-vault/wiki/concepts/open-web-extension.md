---
type: concept
tags: [extension, open-web, auth, personal-token, origin-policy, security]
updated: 2026-11-20
status: in-progress
sources: ["src/copilot/principal.py", "src/copilot/token_store.py", "src/copilot/extension_admin.py", "src/copilot/ui_origin.py", "src/copilot/ui_challenge.py", "src/copilot/app.py", "src/copilot/graph.py", "src/copilot/nodes/plan.py", "tests/test_extension_auth.py", "tests/test_ui_origin.py", "tests/test_extension_chat.py", "tests/test_ui_v1_pins.py"]
---

# Open-web extension — WebAgent on sites that did not embed it

**TL;DR:** a Chrome MV3 extension brings the DOM agent to any site the user opens and grants. The server side needs three things embedded hosts never needed:
- **who** is calling: a personal token, not a host's service token;
- **where** the agent may act: an origin policy with a built-in sensitive-site denylist and no private networks;
- a guarantee that embedded hosts see **no change** while all of this is off.

PR1 (this page) ships that server core, dead behind `COPILOT_EXTENSION_ENABLED`. The extension client itself (MV3 worker, content script, panel, loop, e2e) is [[wiki/concepts/open-web-extension/extension-runtime]] (PR2); what it tells the server about the page is [[wiki/concepts/open-web-extension/page-model]] (PR3). Plan: [[plans/open-web-extension-plan]] rev 2, plus [[plans/page-aware-planner-aws]].

```
extension ──Bearer wa_pt_<id>_<secret>──► resolve_principal ──► Principal(personal, ext-user:…, ext:<id>)
                                              │                        │
                         (flag off / other) ──┴► verify_service_token   └► Identity: no roles, no host tools,
                                                  (unchanged)              policy = extension (never None)
```

## Two triggers, both default off
1. `COPILOT_EXTENSION_ENABLED`. Without it, a `wa_pt_…` bearer is just a wrong service token (401), and the admin token routes answer FastAPI's default 404 *before* authentication, with a body identical to an unregistered path.
2. A valid personal token. It selects the personal principal and the extension origin policy.

Off-mode evidence: `tests/test_ui_v1_pins.py` freezes the embedded v1 path:
- classify prompt hashes;
- parsed snapshot and rendered note;
- `/v1/chat` JSON for a confirm turn and a done turn;
- six v2-shaped bodies through the v1 parser.

These pins are re-checked with the flag off plus a `wa_pt_` bearer, and with the flag on plus no token.

## Personal tokens (`token_store.py`, `extension_admin.py`)
- **Format:** `wa_pt_<12 hex id>_<43-char secret>`. Only `sha256(secret)` is stored, in the `extension_token` table.
- **Minting:** `POST /v1/admin/extension-tokens` (admin token) returns the plaintext **once**, with `Cache-Control: no-store`. `user_ref` is stored as `ext-user:<input>`.
- **Lifetime:** TTL defaults to 30 days, clamped to [1, 365]. `DELETE …/{token_id}` revokes immediately; Pg verify is uncached.
- **Verify:**
  - regex, then id lookup, then a constant-time hash compare (against a dummy when the id is unknown), then the not-revoked and not-expired checks;
  - every failure gets the same 401 `invalid_token` body.
- **Rate limits (in-process):**
  - per token: `COPILOT_EXTENSION_RATE_PER_MIN` (30) and `_PER_DAY` (500);
  - a per-IP throttle on invalid personal tokens (10/min);
  - all of them return 429 `rate_limited`.
- **Logs and trace:** carry `token_id` only. Response bodies with a `token` key are redacted by [[wiki/ops/trace-log]].

## Identity override (`principal.py`, `app.py`)
For a personal principal, the **token** decides the session (`ext:<token_id>`) and the user (`ext-user:…`). The body's `host_context` identity and roles are ignored.
- Host `tools` are refused (422 `invalid_tools`) on chat, confirm and revise.
- The request runs with an **empty** catalog (`tools={}`), so the static action registry is never offered or planned. Only `ui_*` steps exist.
- Plans live in the token's session: another token, or any service caller, gets `plan_not_found`.
- **Spoof guard:** with the flag on, a non-personal caller whose body `session_ref` starts with `ext:` (any case) gets 422 `invalid_session_ref`.

## Origin policy (`ui_origin.py`)
`origin_allowed(origin, cfg, policy=None)` is the single origin decision. With `policy=None` it is the original pinned/unpinned rule verbatim (embedded).

An **extension** origin passes only if all of these hold:
1. It is http(s) and normalises: lowercase, no trailing dot, no userinfo, IDNA → punycode.
2. It is not built-in sensitive. Categories: banking/payments, health, government (`gov`/`mil` labels, `dichvucong`), admin consoles, identity/mail. The list is mirrored in `tests/fixtures/sensitive_host_rules.json`.
3. It is not in `COPILOT_EXTENSION_DENY_HOSTS` (exact host or `.suffix`).
4. It is not a non-public host (loopback, RFC1918, link-local incl. `169.254.169.254`, `::1`, `fc00::/7`, `.local`/`.internal`/`.lan`, single-label) **unless** it is allowlisted.
5. If `COPILOT_EXTENSION_ALLOWED_ORIGINS` is set, it is in that list. Empty means any public origin, and the browser grant is the opt-in.

Where it is enforced:
- **Chat:** in `parse_snapshot` → refused `ui_origin_denied`, with 0 LLM calls (also when the `url` origin ≠ `origin`).
- **Confirm/revise:** in `graph._plan_action`, **before** the claim. A refused confirm leaves the plan pending. Embedded plans are re-checked against the current pin too.
- **Guide:** the host UI guide applies only when the snapshot origin equals `COPILOT_SITE_ORIGIN` (`guide_for`). Embedded is unchanged.
- **Non-personal callers in prod** with the flag on and no pinned site get `pinned(require_pin=True)`, i.e. UI steps are denied (fail closed).

## Challenge / ClickFix pages (`ui_challenge.py`)
Under the extension policy, element labels, placeholders and hints are checked against these phrases:
- "not a robot", "verify you are human", "confirm you're human";
- "press ctrl/win/cmd", "win+r", "paste this command";
- "powershell", "terminal".

A match, or a "Just a moment..." / "Attention Required!" title, refuses with `ui_challenge_page` before any LLM call. Prose that merely mentions CAPTCHA does not match. The client handoff ships in PR2; page sections are checked from PR3.

## Extension S3 rule (`nodes/plan.py`)
Under the extension policy, a fill value counts as "from the user" only if it appears in the **latest** message. Earlier turns are ignored, because they can hold text a page injected through a previous answer. So a value remembered from history gives an L2 card that shows the value. Embedded behaviour is unchanged. Levels are otherwise identical to the pinned path (`test_extension_level_parity_shop_snapshot`).

## Notes and residual risks
- **No CORS for the extension:** the service worker calls the server with `host_permissions`. Never put `chrome-extension://` in `COPILOT_CORS_ORIGINS`.
- Rate limits are per process. Restarts reset them, and multiple workers multiply them. Quota that survives restarts lands in PR1b (accounts).
- The denylist is a heuristic. Free-text names and unknown sensitive sites are not caught; the per-site user grant is the backstop.

Accounts, guests and quota: [[wiki/concepts/open-web-extension/accounts-and-quota]] (PR1b, done).

Next: PR2 extension shell → PR3 Page Model v2 → PR5′ answer planner ([[plans/page-aware-planner-aws]]).

Related: [[wiki/concepts/dom-agent]], [[wiki/concepts/dom-agent/level-rules]], [[wiki/security/guardrails]], [[wiki/ops/deploy-aws]].
