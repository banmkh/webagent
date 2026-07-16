---
type: concept
tags: [actions, manifest, host-declared, idor, token-forwarding, execution, embedding]
updated: 2026-07-16
status: current
sources: ["src/copilot/action_manifest.py", "src/copilot/actions.py", "src/copilot/app.py", "src/copilot/nodes/execute.py", "src/copilot/graph.py", "manifests/steamclone.actions.json"]
---

# Host Actions — declared manifest + user-token forwarding

**TL;DR:** The co-pilot is **host-agnostic**: any embedding site declares its own actions in a deploy-time JSON **manifest**, and the co-pilot performs them against the host API **as the signed-in user** by forwarding the user's real host-session token. Being **operator-configured at deploy time** — not page-declared at runtime — is what keeps it from being the spoofable `ai-actions.json` that [[wiki/concepts/actions-and-adapters]] refused.

- [[wiki/concepts/host-actions/manifest-and-trust]] — why a deploy-time manifest is *not* the spoofable page-declared one (trust table)
- [[wiki/concepts/host-actions/manifest-schema]] — v1 schema, `parse_manifest`/`load_manifest_actions`, `ManifestError` fail-fast
- [[wiki/concepts/host-actions/template-substitution]] — `{arg}` and `{ctx.*}` path/body filling; ctx ids can't be overridden
- [[wiki/concepts/host-actions/role-aware-actions]] — RBAC-lite: routing hint, `plan_node` enforcement, guest opt-out
- [[wiki/concepts/host-actions/idor-guard]] — the generic IDOR arg guard; identity ids hard-rejected
- [[wiki/concepts/host-actions/token-forwarding]] — forwarding `host_context.api_token`; the 401 symptom
- [[wiki/concepts/host-actions/token-safety]] — verified-only, never logged, ephemeral `auth_bearer` state
- [[wiki/concepts/host-actions/steamclone-manifest]] — the derived steam-clone manifest + regenerate command
- [[wiki/concepts/host-actions/derive-mapping]] — ai-actions.json → manifest mapping; 24/44 derived, 20 skipped loud
- [[wiki/concepts/host-actions/title-resolve]] — the `resolve` block: title → id before a state-changing call
- [[wiki/concepts/host-actions/resolve-vs-resource]] — why resolve beats a user-supplied `resource:true` id; known gap
- [[wiki/concepts/host-actions/v2-execution-hardening]] — staged delegation-token / client-exec hardening (Stage 0 shipped)

## See also

- [[wiki/concepts/actions-and-adapters]] — registry data model, adapters, the "deliberately not MCP" stance this page extends
- [[wiki/security/guardrails]] · [[wiki/security/sensitivity-model]] · [[wiki/architecture/http-api]] · [[wiki/architecture/agent-graph]] · [[overview]]
