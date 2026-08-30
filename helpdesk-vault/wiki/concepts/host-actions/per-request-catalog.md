---
type: concept
tags: [host-actions, catalog, tools, host-delegated, planner-contract, rbac]
updated: 2026-08-30
status: current
sources: ["src/copilot/action_manifest.py", "src/copilot/actions.py", "src/copilot/app.py", "src/copilot/graph.py", "src/copilot/nodes/plan.py", "src/copilot/store.py", "db/schema.sql", "tests/test_request_tools.py"]
---

# Per-request tool catalog — the host owns discovery

**TL;DR** — In `host_delegated` mode the host backend can send `tools` with every planner call: exactly
the tools *this* user may use right now. The planner then plans only against that list — the classify
catalog is built from it, anything outside it is `unknown_action`, and the planner's own role gate is
skipped because the host's list *is* the permission. The chosen tool's spec is snapshotted on the plan
row so `/v1/confirm` and `/v1/revise` re-derive sensitivity/args from what the user was shown, without
the host resending its catalog. Omit `tools` and the static manifest + role gate apply as before.

## Why

User direction (2026-08-30): "the helpdesk doesn't filter the tools itself; the external system provides
the relevant tools for that specific user." The planner cannot verify identity anyway — it trusts the host
backend behind the service token — so pretending to gate roles from a 32-tool static manifest added prompt
size (slower classify) without adding security. Now the host's registry, already filtered per role for
`GET /api/copilot/tools`, is the single source of truth per request.

## Contract

Request (`/v1/chat`, chain callbacks; optional on `/v1/confirm`, `/v1/revise`):

```json
"tools": [{"name": "add_to_wishlist", "description": "Add a game to your wishlist by title.",
           "sensitivity": "L2", "args": [{"name": "title", "required": true, "description": "…", "enum": ["…"]}],
           "consequences": ["Add {title} to your wishlist"]}]
```

Same shape as a manifest action ([[wiki/concepts/host-actions/manifest-schema]]) minus `method`/`path`
(inert under host_delegated; defaulted to `POST /api/copilot/tools/<name>`). `roles` is accepted and
ignored. Max 64 (`MAX_REQUEST_TOOLS`); malformed → `422 invalid_tools` (missing `name` → `invalid_request`).

| Situation | Behaviour |
|---|---|
| `tools` on chat | catalog = exactly these (`state["tools"]`, `lookup_action`); `unknown_action` for anything else; no planner role gate; sensitivity from the spec |
| plan persisted | `plan.tool_spec` JSONB snapshot of the chosen spec (`ALTER … IF NOT EXISTS` upgrade) |
| confirm/revise **without** `tools` | `action_from_snapshot(plan.tool_spec)` — what the user was shown |
| confirm/revise **with** `tools` | the fresh list wins; action missing → `refused role_not_permitted` (plan not consumed) |
| `tools` absent everywhere | static manifest + role gate, unchanged |
| `tools: []` | no actions at all → every action `unknown_action` (docs Q&A still works) |

## Invariants kept

Level non-downgrade (sensitivity from the host spec / snapshot, never the LLM), single-use claim,
fresh-context re-derive (a catalog sent with confirm is authoritative), IDOR/allow-list build, enum
enforcement, L3 challenge lock — all unchanged; `tool_spec` is host-provided data, never LLM output.
`tools` is request-scoped state like history: never logged, only the snapshot persists.

## Steam-clone side (m2.7)

`planner_client.chat/confirm/revise(tools=…)` = the per-role registry list serialized to ToolSpec, sent on
every planner call. See [[wiki/concepts/host-actions/steamclone-manifest]] — the static manifest becomes a
fallback for hosts that don't send a catalog.
