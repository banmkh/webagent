---
type: concept
tags: [actions, manifest, steam-clone, derivation]
updated: 2026-08-13
status: current
sources: ["scripts/derive_manifest.py", "scripts/build_steamclone_manifest.py", "manifests/steamclone.actions.json", "manifests/steamclone-tools.actions.json"]
---

# The shipped steam-clone manifest — DERIVED from `ai-actions.json`

steam-clone already publishes a complete, self-describing action catalog at `/help/ai-actions.json` (44 actions with `method`/`path`/`role`/`confirm`/`side_effects`/typed `body`). Rather than hand-maintain a parallel manifest, the **operator ingests that file at build/deploy time** via `scripts/derive_manifest.py` into `manifests/steamclone.actions.json`, mounted via docker-compose (`COPILOT_ACTIONS_MANIFEST_PATH`) and baked into the image so the suite validates it.

This is the security boundary in action: the manifest is **operator-vetted config generated from a snapshot**, never read live from the (spoofable) page. Regenerate with:

```
python scripts/derive_manifest.py <path-to>/ai-actions.json -o manifests/steamclone.actions.json
```

See the full derivation mapping and skip list: [[wiki/concepts/host-actions/derive-mapping]].

## m2.3 pivot (2026-08-13): gateway-shaped manifest + plan-only direction

> [!note] Contract change — the endpoint-shaped story above is now the PRE-gateway era.
> steam-clone's m2.3 slice replaces endpoint exposure with a tool gateway, and its
> ADR-0005 (ratified 2026-08-13, Option A: server-side orchestration) goes further:
> the co-pilot becomes a **plan-only planner**. The primary backend calls the planner
> (behind `COPILOT_SERVICE_TOKEN`), receives the validated `(action, args)` descriptor,
> and executes the tool **in-process under the user's own session** — the co-pilot
> container calls nothing on the host, holds no user token, and does no RBAC (Steam
> pre-filters the discovery catalog per role; the gateway re-checks on execute).

- `scripts/build_steamclone_manifest.py` now also emits the **gateway-shaped**
  `manifests/steamclone-tools.actions.json`: 31 tools (14 L1 / 11 L2 / 6 L3 —
  `whoami` dropped via `_GATEWAY_DENYLIST` to stay 1:1 with the shipped m2.3
  `call_tool` registry), uniform `POST /api/copilot/tools/<name>`, all args in the
  JSON body, **no real endpoints and no `resolve` blocks** (title/username→id
  resolution moved into the host's tool functions). `docker-compose.override.yml`
  points `COPILOT_ACTIONS_MANIFEST_PATH` at it. **Catalog source of truth
  (post-m2.3): the steam-clone registry export**
  `backend/app/copilot_tools/manifest.generated.json` (31 tools, endpoint-free,
  drift-tested against `call_tool`) — the default build mode converts its
  JSON-Schema `input_schema` into loader args (`*_id` properties auto-flagged
  `resource: true`; identity ids stay hard-denied). `ai-actions.json` is RETIRED
  by user direction ("don't want to leak it") — the live `/help/ai-actions.json`
  stub and stale checkout copies are dead ends; the pinned
  `manifests/steamclone.ai-actions.snapshot.json` (from steam-clone 70a0387)
  exists only for the `--legacy` rollback build of the endpoint-shaped social
  manifest. Once m2.4 lands, the role-filtered `GET /api/copilot/tools` discovery
  payload can become the per-user source.
- Under ratified Option A the manifest's `method`/`path` fields are **inert
  placeholders** — the catalog contract is names/args/sensitivity/consequences only.
  Regenerate to a path-free shape once the discovery payload is finalized.
- **SHIPPED 2026-08-19 — the `host_delegated` slice**: `COPILOT_EXECUTION_MODE=
  host_delegated` turns the copilot into the plan-only planner — see
  [[wiki/concepts/actions-and-adapters/adapters]] for the mechanism (an
  execution-mode branch, not an adapter instance: the descriptor needs
  `(tool_name, args)`, which `HTTPCall` doesn't carry). `/v1/chat` (L1) and
  `/v1/confirm` (L2/L3 post-claim) return `{"status":"execute","tool_name",
  "args","plan_id"}`; host_context `user_ref`/`roles` are trusted behind the
  service-token gate; [[wiki/concepts/host-actions/token-forwarding]] is retired
  in this mode. Guard machinery (classify→plan→guard→confirm claim→L3) is
  unchanged and covered by `tests/test_host_delegated.py`.
- Decision records live in the steam-clone repo: `docs/adr/0005-…` and
  `docs/plans/m2/m2.3-gateway-caller-contract.md` (commit 70a0387).

↩ Hub: [[wiki/concepts/host-actions]]
