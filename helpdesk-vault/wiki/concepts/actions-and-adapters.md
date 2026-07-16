---
type: concept
tags: [actions, registry, adapters, execution, idor, not-mcp, manifest]
updated: 2026-07-15
status: current
sources: ["src/copilot/actions.py", "src/copilot/action_manifest.py"]
---

# Actions and Adapters

**TL;DR:** An **action** is a server-owned capability the co-pilot may invoke, with a fixed
sensitivity level, an argument allow-list, and a `build` function that turns validated args into an
`HTTPCall`. An **adapter** is how a built call actually runs — today a single shared HTTP client.
This is deliberately **not** MCP. The catalog is now **host-declared**: an embedding site's actions
come from a trusted deploy-time JSON manifest ([[wiki/concepts/host-actions]]), falling back to the
built-in demo catalog of five when none is configured.

## The registry data model

Four frozen dataclasses model the registry (`src/copilot/actions.py`):

- **`ArgSpec(name, required, description="")`** — one declared argument.
- **`HTTPCall(method, path, body=None)`** — the request an action's `build` produces. This is
  **re-derived at dispatch every time and never persisted** — see [[wiki/security/guardrails]].
- **`ActionBuildCtx(session_ref="", user_ref="")`** — frozen; the trusted server-side context,
  "never from LLM args". This is the only source of identifiers.
- **`Action(name, description, sensitivity, args, build, consequences, adapter="api")`** — frozen;
  a registered capability. `sensitivity` is a [[wiki/security/sensitivity-model|SensitivityLevel]];
  `build(args, ctx)` validates the args and returns an `HTTPCall`; `consequences` is the
  human-readable list surfaced when confirmation/verification is required.

## The five demo actions

| Action | Level | Allowed args | Built call | Consequences |
|---|---|---|---|---|
| `search_products` | L1 | `query` | `GET /products?q=<query>` | — (autonomous) |
| `get_faq_answer` | L1 | `query` | `GET /faq?q=<query>` | — (autonomous) |
| `update_profile` | L2 | `display_name`, `email` (≥1 required) | `PATCH /profile` | "Update your profile information" |
| `checkout` | L3 | `quantity` | `POST /orders`, body `{user_ref: ctx.user_ref, quantity}` | "Place an order for {qty} item(s)", "Charge your saved payment method" |
| `delete_account` | L3 | `reason` | `DELETE /account`, body `{user_ref: ctx.user_ref, (reason)}` | "Permanently delete your account", "Remove all your data and preferences" |

`checkout` and `delete_account` inject `user_ref` **from the ctx**, not from the model's args — the
identifier can never be user-supplied, so the co-pilot can only ever act on the *current* user's
account. This is the concrete application of invariants 1 and 2 in
[[wiki/security/guardrails]]. `catalog()` (`src/copilot/actions.py:253`) lists all registered
actions and `get_action(name)` looks one up. Both now read a **lazily-built catalog**
(`_get_catalog`): a host manifest when `COPILOT_ACTIONS_MANIFEST_PATH` / `_MANIFEST` is configured,
else the demo dict; `reset_catalog()` drops the cache for a reload. See [[wiki/concepts/host-actions]].

## Argument validation

`build` runs `_validate_args` (`src/copilot/actions.py`) before assembling the call: it rejects
any key not in the action's allow-list, and separately rejects any identifier-shaped
(IDOR) key. The exact rules — `_IDOR_EXACT`, the `_id` suffix, the two-step check — are documented
in [[wiki/security/guardrails]]. Manifest-declared actions apply the same rules generically, plus
an explicit `resource: true` opt-in for user-selectable `*_id` args — see [[wiki/concepts/host-actions]].

## Adapters — the execution layer

An adapter is the runtime that turns an `HTTPCall` into a real effect, behind the
`ExecutionAdapter` Protocol (`src/copilot/actions.py`): an async `execute(call, bearer=None) ->
{status_code, ok, body}`. The optional `bearer` is the caller's **verified user session token**,
forwarded so the host API authenticates the call *as the user* — see [[wiki/concepts/host-actions]].

- **`ApiExecutionAdapter(base_url)`** is the real one. It lazily
  creates and **reuses** a single `httpx.AsyncClient`, issues `request(method, base_url + path,
  json=body)` — attaching `Authorization: Bearer <bearer>` when one is supplied — parses the
  response as JSON (falling back to text, `None` if the body is empty), and
  returns `{status_code, ok: resp.is_success, body}`. Its `aclose` releases the client. The app
  owns this as a process-wide singleton via `init_shared_adapter` (`src/copilot/actions.py:330`),
  `close_shared_adapter` (`:336`), and `get_shared_adapter` (`:344`) — the lifecycle managed in the
  [[wiki/architecture/http-api|app lifespan]].
- **`_UiAutomationStub`** (`src/copilot/actions.py:314`) raises `NotImplementedError` — a
  placeholder for a future UI-automation adapter.

`get_adapter(name)` (`src/copilot/actions.py:353`) resolves `"api"` to the shared singleton,
`"ui_automation"` to the stub, and raises `ValueError` for anything else.

### Result narration (`narrate.py`)

When `NARRATE_RESULTS` is on, a successful execution with a body gets ONE extra LLM call that
turns the raw API data into a 1-3 sentence answer, emitted as `answer` alongside the structured
`result` (which stays the source of truth — the widget renders the narration and collapses the
data behind "Show data"). Guardrails: the narrator receives no action catalog/tools and an
explicit untrusted-data rule (API bodies carry user-generated content); its output never
re-enters classify/plan; any failure fails OPEN to the structured rendering. Payloads are
trimmed (top-5 list items, 300-char strings) before prompting; output caps at
`COPILOT_NARRATE_MAX_TOKENS` (160). Runs after the L1 `execute_node` and the L2/L3
`run_confirm` execution; failed steps are never narrated (they keep the exact
`error_summary` text below). Known limit: a small model can miscount trimmed lists
(observed live: "you own two games" over a 12-item body) — presentation only, data unharmed.

### Failed-step error surfacing

When an executed call comes back `ok: false`, both execute paths (the L1 `execute_node` and the
L2/L3 `run_confirm`) populate `StepResult.error` via `error_summary(body)`
(`src/copilot/result.py`): it extracts FastAPI's `detail` (string, or the first three
`{loc, msg}` validation entries as `field: msg`), falls back to `error`/`message` keys or a raw
string body, and caps at 200 chars. The widget already rendered `step.error` when present —
before this, a 422 whose Pydantic reason sat in the response body displayed as a bare
`update_profile failed (422)` (found in the 2026-07-16 steam-clone all-API test). The structured
`result` (raw body) is unchanged; the summary is additive and never re-enters classify/plan.

## Deliberately NOT MCP

This action layer is intentionally **not** built on MCP (Model Context Protocol). The catalog is a
small, in-process registry with server-authored `build` functions and a fixed sensitivity
level per action — the whole point is that the set of capabilities and their risk levels are owned
by the server and cannot be expanded or re-leveled by anything the model or a page sees. An
`ai-actions.json`-style, site-declared action manifest is deliberately **not consumed** *from the
page / `host_context`*, because its author is spoofable — a hostile page could otherwise declare
its own high-privilege actions.

> **Update (2026-07-15) — this constraint still holds, and the manifest respects it.** The catalog
> is now **host-declared via a JSON manifest**, but the manifest is loaded from a **server-side
> file/env the operator sets at deploy time**, *never* from the page or `host_context`. So
> capabilities and risk levels remain server-owned — the manifest merely externalizes them to
> config instead of hard-coding them. The spoofable, page-declared variant above is *still*
> refused. Full reasoning and the trust table: [[wiki/concepts/host-actions]].

## Scope — per-site registration (shipped)

What was slice-1 "static and generic" is now **host-declared**: a site provides its own actions in
a trusted deploy-time manifest, with server-authoritative sensitivity per action (the LLM still
cannot set or downgrade a level — [[wiki/security/sensitivity-model|is_downgrade]]). The mechanism,
schema, generic IDOR guard, and user-token forwarding live in [[wiki/concepts/host-actions]]. Still
open: resolving a resource id by title before a state-changing call (see that page's *Known gap*).
Delivery context: [[wiki/history/slices]].

## See also

- [[wiki/concepts/host-actions]] — the host-declared manifest engine + user-token forwarding
- [[wiki/security/guardrails]] — IDOR rejection, HTTPCall re-derivation, single-use claim
- [[wiki/security/sensitivity-model]] — the L1/L2/L3 levels each action declares
- [[wiki/architecture/agent-graph]] — the `build_plan` and `execute` nodes that use the registry
- [[wiki/architecture/http-api]] — the shared adapter's lifespan lifecycle
- [[wiki/history/slices]] — slice-1 scope and the round-5 per-site roadmap
- [[overview]]
