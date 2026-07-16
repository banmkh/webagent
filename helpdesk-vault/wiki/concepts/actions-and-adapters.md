---
type: concept
tags: [actions, registry, adapters, execution, idor, not-mcp, manifest]
updated: 2026-07-16
status: current
sources: ["src/copilot/actions.py", "src/copilot/action_manifest.py"]
---

# Actions and Adapters

**TL;DR:** An **action** is a server-owned capability the co-pilot may invoke, with a fixed sensitivity level, an argument allow-list, and a `build` function that turns validated args into an `HTTPCall`. An **adapter** is how a built call actually runs — today a single shared HTTP client. This is deliberately **not** MCP. The catalog is **host-declared** ([[wiki/concepts/host-actions]]), falling back to the built-in demo catalog of five when none is configured.

- [[wiki/concepts/actions-and-adapters/registry-data-model]] — the four frozen dataclasses (`ArgSpec`/`HTTPCall`/`ActionBuildCtx`/`Action`)
- [[wiki/concepts/actions-and-adapters/demo-actions]] — the five demo actions + ctx-injected `user_ref` + lazy catalog
- [[wiki/concepts/actions-and-adapters/argument-validation]] — `_validate_args`, allow-list + IDOR-key rejection
- [[wiki/concepts/actions-and-adapters/adapters]] — the `ExecutionAdapter` Protocol, `ApiExecutionAdapter`, singleton lifecycle
- [[wiki/concepts/actions-and-adapters/result-narration]] — optional `narrate.py` LLM pass over successful results
- [[wiki/concepts/actions-and-adapters/error-surfacing]] — `error_summary` on `ok:false` steps
- [[wiki/concepts/actions-and-adapters/not-mcp]] — why not MCP + the preserved "still refused, honored" disagreement callout
- [[wiki/concepts/actions-and-adapters/per-site-scope]] — per-site host-declared registration (shipped)

## See also

- [[wiki/concepts/host-actions]] — the host-declared manifest engine + user-token forwarding
- [[wiki/security/guardrails]] — IDOR rejection, HTTPCall re-derivation, single-use claim
- [[wiki/security/sensitivity-model]] — the L1/L2/L3 levels each action declares
- [[wiki/architecture/agent-graph]] — the `build_plan` and `execute` nodes that use the registry
- [[wiki/architecture/http-api]] — the shared adapter's lifespan lifecycle
- [[wiki/history/slices]] — slice-1 scope and the round-5 per-site roadmap
- [[overview]]
