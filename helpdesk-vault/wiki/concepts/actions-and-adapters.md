---
type: concept
tags: [actions, registry, adapters, execution, idor, not-mcp]
updated: 2026-07-09
status: current
sources: ["src/copilot/actions.py"]
---

# Actions and Adapters

**TL;DR:** An **action** is a statically registered, server-owned capability the co-pilot may
invoke; `actions.py` holds a small demo catalog of five, each with a fixed sensitivity level, an
argument allow-list, and a `build` function that turns validated args into an `HTTPCall`. An
**adapter** is how a built call actually runs — today a single shared HTTP client. This is
deliberately **not** MCP, and the catalog is static/generic for slice 1.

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
actions and `get_action(name)` (`src/copilot/actions.py:258`) looks one up.

## Argument validation

`build` runs `_validate_args` (`src/copilot/actions.py:68`) before assembling the call: it rejects
any key not in the action's allow-list, and separately rejects any identifier-shaped
(IDOR) key. The exact rules — `_IDOR_EXACT`, the `_id` suffix, the two-step check — are documented
in [[wiki/security/guardrails]].

## Adapters — the execution layer

An adapter is the runtime that turns an `HTTPCall` into a real effect, behind the
`ExecutionAdapter` Protocol (`src/copilot/actions.py:266`): an async `execute(call) ->
{status_code, ok, body}`.

- **`ApiExecutionAdapter(base_url)`** (`src/copilot/actions.py:272`) is the real one. It lazily
  creates and **reuses** a single `httpx.AsyncClient`, issues `request(method, base_url + path,
  json=body)`, parses the response as JSON (falling back to text, `None` if the body is empty), and
  returns `{status_code, ok: resp.is_success, body}`. Its `aclose` releases the client. The app
  owns this as a process-wide singleton via `init_shared_adapter` (`src/copilot/actions.py:330`),
  `close_shared_adapter` (`:336`), and `get_shared_adapter` (`:344`) — the lifecycle managed in the
  [[wiki/architecture/http-api|app lifespan]].
- **`_UiAutomationStub`** (`src/copilot/actions.py:314`) raises `NotImplementedError` — a
  placeholder for a future UI-automation adapter.

`get_adapter(name)` (`src/copilot/actions.py:353`) resolves `"api"` to the shared singleton,
`"ui_automation"` to the stub, and raises `ValueError` for anything else.

## Deliberately NOT MCP

This action layer is intentionally **not** built on MCP (Model Context Protocol). The catalog is a
small, static, in-process registry with server-authored `build` functions and a fixed sensitivity
level per action — the whole point is that the set of capabilities and their risk levels are owned
by the server and cannot be expanded or re-leveled by anything the model or a page sees. An
`ai-actions.json`-style, site-declared action manifest is deliberately **not consumed**, because
its author is spoofable — a hostile page could otherwise declare its own high-privilege actions.

## Scope and the future seam

The current catalog is **static and generic** — slice-1 scope. Per-site action registration (a
host site declaring its own actions at runtime, with the server validating any requested
sensitivity level against a trusted baseline via
[[wiki/security/sensitivity-model|is_downgrade]]) is future work, tracked in FUTURE.md round 5. See
[[wiki/history/slices]].

## See also

- [[wiki/security/guardrails]] — IDOR rejection, HTTPCall re-derivation, single-use claim
- [[wiki/security/sensitivity-model]] — the L1/L2/L3 levels each action declares
- [[wiki/architecture/agent-graph]] — the `build_plan` and `execute` nodes that use the registry
- [[wiki/architecture/http-api]] — the shared adapter's lifespan lifecycle
- [[wiki/history/slices]] — slice-1 scope and the round-5 per-site roadmap
- [[overview]]
