---
type: concept
tags: [actions, per-site, host-declared, scope]
updated: 2026-07-16
status: current
sources: ["src/copilot/action_manifest.py"]
---

# Scope — per-site registration (shipped)

What was slice-1 "static and generic" is now **host-declared**: a site provides its own actions in a trusted deploy-time manifest, with server-authoritative sensitivity per action (the LLM still cannot set or downgrade a level — [[wiki/security/sensitivity-model|is_downgrade]]). The mechanism, schema, generic IDOR guard, and user-token forwarding live in [[wiki/concepts/host-actions]]. Still open: resolving a resource id by title before a state-changing call (see [[wiki/concepts/host-actions/title-resolve]]). Delivery context: [[wiki/history/slices]].

↩ Hub: [[wiki/concepts/actions-and-adapters]]
