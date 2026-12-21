---
type: ops
tags: [deploy, hosting, cloudflare-tunnel, wsl, demo, shoptest, widget]
updated: 2026-12-10
status: current
sources: ["deploy/aws/docker-compose.prod.yml", "deploy/aws/Caddyfile", "src/copilot/ui_origin.py", "src/copilot/action_manifest.py", "src/copilot/actions.py", "extension/src/options-logic.ts"]
---

# Hosting since 2026-12-08: a LAN WSL host behind a Cloudflare quick tunnel

**TL;DR:** on 2026-12-08 the AWS account was locked (CLI keys rejected, instance unreachable), so
[[wiki/ops/deploy-aws]] no longer runs. The same image (`8effe98`) and the same database (restored
from the 2026-12-03 backup, row counts matched) now run on a LAN Windows box under **WSL2**
(SSH alias `wsl1`). A **Cloudflare quick tunnel** gives a public HTTPS address without opening any
port. The quick-tunnel address **changes whenever the tunnel restarts**. The same address also
serves the **ShopTest** demo shop, which embeds the WebAgent widget. A copy of the whole stack can
run on the operator's laptop as a fallback.

## Layout (host `wsl1`, compose project `webagent`)

| Service | Role |
|---|---|
| `copilot` | `webagent-copilot:8effe98`, unchanged image |
| `db` | `pgvector/pgvector:pg16`, restored with `pg_restore --clean` |
| `caddy` | plain HTTP on `:80` (TLS ends at Cloudflare), published only on `127.0.0.1:18080`. Routes `/v1/*`, `/admin`, `/admin/*`, `/dashboard`, `/healthz` to `copilot`; anything else is 404 (since 2026-12-13; before, it served ShopTest) |
| `shoptest` | the ShopTest demo site (FastAPI + Jinja + SQLite), a separate repo |
| `tunnel` | `cloudflare/cloudflared:2026.11.1`, `tunnel --url http://caddy:80` (quick tunnel, no account): the **WebAgent** origin (API, `/admin`) |
| `tunnel-shop` | same image, `tunnel --url http://shoptest:8000` (since 2026-12-13): the **ShopTest** origin, so the demo site never shares an origin with the admin page |

The compose file and Caddyfile are host-only copies derived from `deploy/aws/` (`docker-compose.wsl.yml`,
`Caddyfile.wsl`): the same `copilot`/`db` services, plus the routing, `shoptest` and `tunnel`.
`.env.prod` is the backed-up one with `SITE_HOST=:80`. Caddy takes the client IP only from `Cf-Connecting-IP`
(set by Cloudflare, trusted from private ranges = the `cloudflared` container) and **overwrites**
`X-Forwarded-For` with it (`header_up X-Forwarded-For {client_ip}`). Fixed 2026-12-10: before, a
client-sent `X-Forwarded-For` reached uvicorn (`--forwarded-allow-ips *` takes the leftmost entry), so
the per-IP guest mint limit could be bypassed with a fake header (verified with `9.9.9.9`, then fixed).

## Settings the widget demo needs

- **`COPILOT_SITE_ORIGIN` = the current ShopTest (`tunnel-shop`) address.** With the extension on in prod and no pinned
  site, a non-personal (service-token) caller gets a fail-closed `pinned(require_pin=True)` origin
  policy (`origin_policy_for`, `src/copilot/ui_origin.py:182`): every embedded `dom_snapshot` is
  refused ("origin is not allowed for this deployment"). Pinning is the intended fix, not a
  weakening. The extension's personal policy is unaffected. A host script re-pins after an
  address change and recreates `copilot` (about 2 minutes).
- **`COPILOT_ACTIONS_MANIFEST={"version":1,"actions":[]}`.** Without a manifest the registry falls
  back to the built-in demo catalog (`search_products`, …, `src/copilot/actions.py:297`), whose API
  path targets a host API ShopTest does not have, so a search ended `execution_failed`. An empty
  manifest leaves only the page (UI) path.
- **Knowledge base = ShopTest docs only.** `KB_BACKEND=memory` indexes every folder under `/kb`
  unscoped, and with the older demo sites present an answer cited `shop-may` policies on ShopTest.
  `kb/` now holds only `shoptest/` (its `huong-dan` and `chinh-sach` docs). The older folders were
  moved aside (not deleted), so extension answers on those sites no longer have a KB.

## ShopTest embed (same-origin proxy)

- The page loads `/static/copilot-embed.iife.js` with `data-api-base="/copilot"` and
  `data-ui-agent="true"` (see [[wiki/widget/embedding/mount-paths]]).
- ShopTest's own `copilot_proxy` route forwards **only** `v1/chat`, `v1/chat/stream`,
  `v1/confirm/{id}` and `v1/revise/{id}` to `http://copilot:8095`. It adds the service token
  **server side**, so the token never reaches the browser (the README warns against
  `data-service-token`).
- The proxy sets identity from the ShopTest session cookie, never from the browser: `user_ref`
  is `shoptest-u<id>` when logged in, otherwise a per-session guest id. Of the browser's
  `host_context` it keeps only `page_url`. Of the body it keeps only `message`, `history`,
  `host_context`, `code`, `args`, `dom_snapshot` and `tool_results` (2026-12-10; the first cut dropped the
  last two and broke every page step until 2026-12-11): `tools` is a host-only field, and on
  `/v1/confirm` a catalog sent with the request wins over the plan's snapshot (`graph._plan_action`),
  so a browser must not be able to supply one.
- Verified live: KB answers cite ShopTest docs; "find headphones" fills the search box, then asks
  an **L2** confirm before "Tìm kiếm" ([[wiki/concepts/dom-agent/level-rules]]), and lands on the
  results page.
- The widget transcript is per browser (localStorage, per `user_ref`, per origin). A new tunnel
  address therefore starts an empty transcript.

## When the address changes

1. Read the new `trycloudflare.com` address from the tunnel log and re-pin `COPILOT_SITE_ORIGIN`
   (the operator's `webagent-url` helper does both, `--fix` restarts the stack).
2. Paste it in the extension's **Options**. The stored backend overrides the build default
   (`extension/src/options-logic.ts`; `https` required, `http` only for loopback), so no rebuild
   is needed.

A fixed address needs a **named** tunnel and a domain on Cloudflare (not done).

## Laptop fallback

The same compose (minus `tunnel`) runs on the operator's laptop at `http://127.0.0.1:18080`, with
the origin pinned to that address and ShopTest included. `sync` pulls a fresh `pg_dump` from `wsl1`
over the LAN. It is kept stopped (about 1.8 GB RAM) and still needs internet for OpenRouter.

Back to [[wiki/ops/project-status]] · [[wiki/ops/deploy-aws]]


## Two origins (2026-12-13)
ShopTest moved to its own quick tunnel: a script on the test site (it is a fault-injection shop) shared the admin page's origin and could have called admin APIs with the admin's session. Now the WebAgent origin serves only `/v1`, `/admin`, `/dashboard`, `/healthz`; ShopTest's proxy reaches `copilot:8095` on the compose network and forwards `Cf-Connecting-IP` (never a client-sent `X-Forwarded-For`). `~/webagent/sync-origin.sh` prints both addresses and pins the site origin to the ShopTest one; the operator's `webagent-url` shows both. The laptop fallback keeps one local origin.
