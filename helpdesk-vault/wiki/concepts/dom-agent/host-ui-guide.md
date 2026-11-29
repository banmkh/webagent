---
type: guide
tags: [dom-agent, host-ui-guide, partner, how-to]
updated: 2026-11-29
status: current
sources: ["src/copilot/site_profile.py", "src/copilot/ui_agent.py", "src/copilot/ui_origin.py", "src/copilot/app.py"]
---

> Moved from `docs/host-ui-guide.md` on 2026-11-20, when `docs/` was folded into the wiki. This is the partner-facing how-to. Design and rules: [[wiki/concepts/dom-agent]], [[wiki/concepts/dom-agent/level-rules]]. Under the open-web extension the guide applies only on its own origin ([[wiki/concepts/open-web-extension]]).

# Host UI Guide — partner how-to

The Host UI Guide is an optional JSON file a partner site publishes so WebAgent's DOM agent can
operate the site's pages with fewer steps and tighter safety. It is **tighten-only**: it can add
hints and make steps stricter, never looser.

Requires `COPILOT_UI_AGENT_ENABLED=true`, `COPILOT_SITE_ORIGIN=<your origin>` and the widget
script tag with `data-ui-agent="true"`.

## Schema (version 1)

```json
{"version": 1,
 "site_map": [{"path": "#/cart", "purpose": "Cart with the order button"}],
 "playbooks": [{"task": "Place an order", "steps": ["Click the Cart link", "Click Đặt hàng"]}],
 "sensitive_elements": [
   {"match": {"text": "Remove"}, "level": "L2"},
   {"match": {"selector": "#delete-account"}, "level": "forbidden"}],
 "forbidden_paths": ["#/account"],
 "notes": "Prices are in VND."}
```

| Field | Caps |
|---|---|
| `site_map` | ≤ 40 entries; `path` starts with `/` or `#/` (≤ 200); `purpose` ≤ 200 |
| `playbooks` | ≤ 20; `task` ≤ 200; ≤ 10 `steps` of ≤ 200 |
| `sensitive_elements` | ≤ 50; `match` is exactly one of `text` (≤ 200), `selector` (`#id`, `[name=x]` or a bare tag), `path`; `level` is `L1`, `L2`, `L3` or `forbidden` |
| `forbidden_paths` | ≤ 50; each starts with `/` or `#/` |
| `notes` | ≤ 1000 |

Unknown keys, wrong types and over-cap lists are **rejected, not truncated**. The rendered guide
must stay under 6000 characters. The server computes `content_sha256`; any value you send is
overwritten.

## Tighten-only

- `L2` makes matching elements ask the user to confirm. `L3` makes them an L3 step (since 2026-11-29: the user types the fixed code `000000` to confirm). `forbidden` makes them refused.
- `L1` is accepted but has **no effect**: a guide can never lower a level the server derived from
  the element's structure and label.
- `forbidden_paths` refuse any link, form action or page route that starts with the path.
- Playbooks and notes are context for the model, not instructions that override safety rules.

## Publishing and activating

1. Serve the file at `<COPILOT_SITE_ORIGIN>/.well-known/copilot-guide.json` as
   `Content-Type: application/json`, status 200 (no redirects), at most 64 KiB.
2. An admin triggers the fetch (the URL is always derived from `COPILOT_SITE_ORIGIN`; it cannot be
   supplied in the request):
   `POST /v1/admin/site-profile/ui-guide/fetch-well-known` with `{}` creates a **draft** version.
   Alternatively `PUT /v1/admin/site-profile/ui-guide` uploads the JSON directly.
3. **Review the guide text in the draft before activating.** The activation response shows only
   hashes, and playbook/notes text reaches the model's system prompt.
4. `POST /v1/admin/site-profile/{version}/activate`. Activation re-validates the guide; the response
   reports `ui_guide.sha256`, `previous_sha256` and `changed`.

The fetch never runs per chat request, and the host site cannot activate anything itself.

## Env-profile shadowing

If a site profile is configured through the environment or a file (`COPILOT_SITE_PROFILE*`), it
takes precedence over the database profile, so an activated DB guide is not used. Put the
`ui_guide` key in that profile, or remove the env profile.

## Residual risks to know about

- A plain JavaScript button with a misleading label (an "Add to cart" that actually deletes) runs at
  L1. Mark such controls with a `selector` entry at `L2` or `forbidden`.
- Full-document navigation ends the agent loop; same-document and hash navigation continue it.
- Hosts using `host_delegated` mode must forward `dom_snapshot` and `tool_results` through their
  proxy.

See the demo: `widget/demo-shop.html` with `widget/.well-known/copilot-guide.json`.
