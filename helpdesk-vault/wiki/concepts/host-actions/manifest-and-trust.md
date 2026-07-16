---
type: concept
tags: [actions, manifest, host-declared, spoofing]
updated: 2026-07-16
status: current
sources: ["src/copilot/action_manifest.py", "src/copilot/actions.py"]
---

# Manifest trust boundary — why it's *not* the spoofable one

The co-pilot is **host-agnostic**: any embedding site declares *its own* actions in a JSON manifest instead of the co-pilot hard-coding them. [[wiki/concepts/actions-and-adapters]] refused a "site-declared action manifest … because its author is spoofable." **That objection still stands, and this design honors it.** The distinction is *who declares* and *when*:

| | Refused (spoofable) | Shipped |
|---|---|---|
| Source | the **page** / `host_context` at runtime | a **server-side file/env** the operator sets at deploy time |
| Control | anything the browser can set | only whoever configures the deployment |
| Trust | untrusted, per-request | trusted, per-deployment (same as hard-coded) |

The manifest loads from `COPILOT_ACTIONS_MANIFEST_PATH` (file) or `COPILOT_ACTIONS_MANIFEST` (inline JSON) — **never** from `host_context` or any request field. Capabilities and risk levels stay **server-owned**, merely externalized to config. A hostile page still cannot introduce an action. No manifest configured → the built-in demo catalog is the fallback.

↩ Hub: [[wiki/concepts/host-actions]]
