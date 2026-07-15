---
type: concept
tags: [actions, manifest, host-declared, idor, token-forwarding, execution, embedding]
updated: 2026-07-15
status: current
sources: ["src/copilot/action_manifest.py", "src/copilot/actions.py", "src/copilot/app.py", "src/copilot/nodes/execute.py", "src/copilot/graph.py", "manifests/steamclone.actions.json"]
---

# Host Actions — declared manifest + user-token forwarding

**TL;DR:** The co-pilot is **host-agnostic**: any embedding site declares *its own* actions in a
JSON **manifest** (endpoint, args, sensitivity, consequences) instead of the co-pilot hard-coding
them, and the co-pilot performs those actions against the host API **as the signed-in user** by
forwarding the user's real host-session token. The manifest is **operator-configured at deploy
time** — not page-declared at runtime — which is what keeps it from being the spoofable
`ai-actions.json` that [[wiki/concepts/actions-and-adapters]] deliberately refused. Generic
security invariants (no LLM-supplied identity ids, server-authoritative sensitivity) hold for
every declared action.

## Why a manifest — and why it is *not* the spoofable one

[[wiki/concepts/actions-and-adapters]] made the catalog static for slice 1 and explicitly refused a
"site-declared action manifest … because its author is spoofable — a hostile page could otherwise
declare its own high-privilege actions." **That objection still stands, and this design honors it.**
The distinction is *who declares* and *when*:

| | Refused (spoofable) | Shipped (this page) |
|---|---|---|
| Source of the manifest | the **page** / `host_context` at runtime | a **server-side file/env** the operator sets at deploy time |
| Who controls it | anything the browser can set | only whoever configures the deployment |
| Trust | untrusted, per-request | trusted, per-deployment (same trust as hard-coded actions) |

The manifest is loaded from `COPILOT_ACTIONS_MANIFEST_PATH` (a file) or `COPILOT_ACTIONS_MANIFEST`
(inline JSON) — **never** from `host_context` or any request field. So the capability set and its
risk levels remain **server-owned**, exactly as before; they are merely *externalized to config*
instead of baked into `actions.py`. A hostile page still cannot introduce an action. When no
manifest is configured, the built-in demo catalog is the fallback ([[wiki/concepts/actions-and-adapters]]).

## Manifest schema (version 1)

`src/copilot/action_manifest.py` parses a manifest into the same `Action` objects the demo catalog
uses, so the classifier prompt, `build_plan` / `guard` / `execute` pipeline, and confirm flow all
work unchanged.

```json
{
  "version": 1,
  "actions": [
    {
      "name": "topup_wallet",
      "description": "Add funds to the user's wallet. Required: amount.",
      "sensitivity": "L2",                    // L1 | L2 | L3 (or full enum names)
      "method": "POST",
      "path": "/api/wallet/topup",             // may contain {arg} placeholders
      "args": [{"name": "amount", "required": true, "description": "..."}],
      "body": {"amount": "{amount}"},          // template; {arg} and {ctx.user_ref}
      "consequences": ["Add {amount} to your wallet balance"]
    }
  ]
}
```

- **`parse_manifest(data)`** validates and builds the `Action` list; **`load_manifest_actions()`**
  reads the env-configured manifest. A configured-but-broken manifest **raises `ManifestError`
  (fail fast)** rather than silently falling back to demo actions.
- **Sensitivity** accepts short forms `L1`/`L2`/`L3` (added to `sensitivity.parse_level`) as well
  as the full enum names — a static, server-owned [[wiki/security/sensitivity-model|level]] per
  action, never set by the LLM.

## Template substitution

`build(args, ctx)` fills the declared `path` and `body` templates:

- **`{arg}`** → the validated user argument; **`{ctx.user_ref}` / `{ctx.session_ref}`** → the
  server-authoritative identifier from `ActionBuildCtx`. `{ctx.*}` resolves **only** to ctx
  fields, never to args — so a template can inject the authenticated `user_ref` but an *argument*
  named `user_ref` can never override it.
- **Path** substitutions are percent-encoded (safe for path segments / query values).
- **Body**: a field whose value is a single `{arg}` placeholder **preserves the arg's type** (a
  number stays a number); an optional field whose arg was not supplied is **dropped entirely**
  (no empty values sent).

## Role-aware actions (RBAC-lite)

The manifest may declare `"roles": ["dev"]` per action (the derivation emits these from
ai-actions.json's `role` field for auth-required actions). Three layers, shipped 2026-07-15:

- **Routing hint** — classify prepends `[verified user roles: …]` (from the signed JWT, never
  client-claimed) to the user turn, and each action's description carries "(requires role: …)".
  This is what routes a gamer's "my games" to `list_owned` (their library) instead of the dev-only
  `list_my_games` (uploads) — the live bug was a 403 from exactly that misroute. A hint only.
- **Enforcement** — `plan_node` refuses `role_not_permitted` when a VERIFIED caller's roles don't
  intersect `Action.allowed_roles`; `run_confirm` re-checks (defense in depth). The LLM never sets
  or sees the gate.
- **Opt-in** — deployments without a verified caller (no auth key / guest) skip the gate, mirroring
  the auth model: no verified identity → no role claims to enforce.

## The generic IDOR guard

The same [[wiki/security/guardrails|invariants]] the demo catalog enforces, generalized to declared
actions (`_validate_manifest_args`):

1. **Unknown keys rejected** — any arg not in the action's declared list.
2. **Identity ids hard-rejected, always** — `id`, `user_id`, `org_id`, `session_id`,
   `account_id`, `tenant_id` can never be an argument, even if a manifest tries to declare one
   (parse-time `ManifestError`) — they are injected server-side via `{ctx.*}` only.
3. **Other `*_id` args rejected unless opted in** — a manifest must explicitly mark an arg
   `"resource": true` to allow a user-selectable resource id (e.g. `game_id` for "buy this game").
   The host takes responsibility for the resource ids it marks selectable.

So the co-pilot can only ever act on the *current* user's scope, and the LLM can never widen it.

## Forwarding the user's session token

To actually execute as the user, the co-pilot forwards a bearer to the host API. The subtlety
([[wiki/architecture/http-api]]):

- The **`aud=copilot` JWT** ([[wiki/security/guardrails]] user auth) authenticates the user *to the
  co-pilot* — but the host's own API verifies *its own* tokens (e.g. steam-clone signs HS256 with
  its `SECRET_KEY`, `sub`=user id) and **rejects** the copilot JWT.
- So `host_context.api_token` carries the user's **real host-session token**, and the execute
  adapter forwards **that** as `Authorization: Bearer` (`api_token` preferred over the copilot JWT;
  the JWT is the fallback for hosts not yet supplying one).
- **The widget supplies it** via a `getApiToken` hook (parallel to `getAuthToken`), merged into
  `host_context` per request by the API client. The host wires
  `getApiToken: () => localStorage.getItem('access_token')`. Without this the co-pilot only has the
  aud=copilot JWT to forward, which the host API rejects — the concrete symptom is action calls
  failing **401** (e.g. `list_owned failed (401)`).
- Forwarded **only for a VERIFIED caller**, and **never logged or persisted**: it is kept out of
  `host_context` and threaded through the ephemeral `auth_bearer` state key into `execute_node`
  (L1) and `run_confirm` (L2/L3). The graph has no checkpointer, so state never survives the
  request. The co-pilot introduces **no trust anchor of its own** — it can only do what the user's
  own token already permits, and the host API applies its own authorization (`require_role`, etc.).

## The shipped steam-clone manifest — DERIVED from `ai-actions.json`

steam-clone already publishes a complete, self-describing action catalog at
`/help/ai-actions.json` (44 actions with `method`/`path`/`role`/`confirm`/`side_effects`/typed
`body`). Rather than hand-maintain a parallel manifest, the **operator ingests that file at
build/deploy time** via `scripts/derive_manifest.py`, which transforms it into the co-pilot's
schema — `manifests/steamclone.actions.json`, mounted via docker-compose
(`COPILOT_ACTIONS_MANIFEST_PATH`) and baked into the image so the suite validates it.

This is the security boundary in action: the manifest is **operator-vetted config generated from a
snapshot**, never read live from the (spoofable) page. Regenerate with:

```
python scripts/derive_manifest.py <path-to>/ai-actions.json -o manifests/steamclone.actions.json
```

The transform's mapping:

| `ai-actions.json` | co-pilot manifest |
|---|---|
| `confirm: true` (money/destructive) | **L3** |
| write, `confirm: false` (`side_effects` non-empty) | **L2** |
| read-only | **L1** |
| `{game_id}` path param | a **`title`** arg + a `resolve` block (title→id) |
| string query params (`genre`, `search`) | args → query string |
| int query params (`page`/`size`/`limit`) | dropped → server defaults (empty `page=` would 422) |
| `body` fields | args + body template |
| `side_effects` | `consequences` lines |

**24 of 44** actions are derived (e.g. `list_games` browse-by-genre, `purchase_game`,
`topup_wallet`, `get_download_link`, `list_owned`, `get_balance`, dev `create_game`, admin
read/approve). **20 are skipped, each with a logged reason**: auth/infra/telemetry/file-upload
(not chat-actionable); anything carrying a `user_id`/`post_id`/`conversation_id` (no safe
resolver — social/messaging/user-admin, future work); and `update_game` (its `title` resolve arg
collides with the body's new-`title` field). Skips are **loud**, never silent — see the script's
stdout summary.

## Resolving a title to an id (the `resolve` block)

Users say *"buy War Thunder"*, not *"buy game `a1b2…`"*. So an action may declare a **`resolve`**
block: a read lookup that turns a user-supplied value into a resource id **before** the state-changing
call, so **the LLM never has to supply an id at all** — the advertised arg is just `title`.

```json
"resolve": {
  "from": "title",                       // the user arg to resolve
  "into": "game_id",                     // the path/body key it fills
  "method": "GET",
  "path": "/api/games/?search={title}",  // read lookup on the host API
  "list_key": "items",                   // array key in the response
  "match_field": "title",                // exact (case-insensitive) match wins
  "id_field": "id"                       // field to lift as the id
}
```

`resolve_action_args` (in `action_manifest.py`) runs in the execute path — `execute_node` (L1) and
`run_confirm` (L2/L3) — **before** `build`, using the **same forwarded user token**, so the lookup
only sees what the user may see. Match rules, tuned for safety on an L3 purchase:

- an **exact** case-insensitive match on `match_field` wins;
- else a **single** result is used;
- else (zero, or several with no exact match) it **raises** → the turn refuses (`resolve_failed`)
  rather than guess a wrong id.

This is **stronger** than a user-supplied `resource: true` id: the id is produced by a trusted
server lookup and **overwrites** anything the args carried, so a crafted `game_id` can't smuggle a
different purchase past the title the user actually named. The `resource: true` opt-in still exists
for cases where the caller genuinely holds an id, but the resolve path is preferred for
name-addressable resources.

## Known gap / future

Resolution matches on **one field** (a title) against the host's own search; a site whose titles
collide heavily would hit the "ambiguous → refuse" path often and want a richer disambiguation
(e.g. surfacing the candidates back to the user to pick). The security boundary in every case
remains the host's own authorization on the forwarded token.

### v2 direction — execution-model hardening (staged; FUTURE.md "v2")

Forwarding the user's session token is sound v1 (never logged/persisted, ephemeral state), but the
co-pilot still briefly holds a **reusable 60-minute credential**. The staged fix, recorded in
FUTURE.md with a decision-log entry:

- **Stage 0 — short-lived delegation token. ✅ SHIPPED 2026-07-15** (steam-clone `f60a86f`). The
  host mints a 5-minute, `scope: "copilot"` session token at `/api/copilot/api-token` (signed like
  a normal login token, so its `get_current_user` needed no change); the widget's `getApiToken`
  fetches + caches that instead of handing over the raw 60-minute `access_token`, which now never
  leaves the host origin. Proven end-to-end: the copilot executed `list_owned` (200) forwarding
  only the 5-minute token. Same protocol, ~90% of the exposure gone.
- **Stage 1 — client-side execution (`executeRequest`).** The widget executes the *server-vetted*
  call in the host origin (new `execute_client` status); plan/guard/verify/claim stay
  server-authoritative; the token never leaves the host at all. A protocol inversion, sliced
  (reads → writes → resolve), dual-mode with server-exec for headless callers — deliberately NOT
  the "one-line swap" it first appears to be.
- **Stage 2 — hardening.** A regression test that the bearer never appears in logs.

## See also

- [[wiki/concepts/actions-and-adapters]] — the registry data model, adapters, and the original
  "deliberately not MCP" stance this page extends
- [[wiki/security/guardrails]] — the IDOR / re-derivation / single-use-claim invariants
- [[wiki/security/sensitivity-model]] — the L1/L2/L3 levels a manifest declares
- [[wiki/architecture/http-api]] — `host_context.api_token` and where the bearer is forwarded
- [[wiki/architecture/agent-graph]] — the `execute` node and `run_confirm` that dispatch
- [[overview]]
