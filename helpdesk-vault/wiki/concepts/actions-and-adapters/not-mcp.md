---
type: concept
tags: [actions, not-mcp, manifest, spoofing, disagreement]
updated: 2026-07-16
status: current
sources: ["src/copilot/actions.py", "src/copilot/action_manifest.py"]
---

# Deliberately NOT MCP

This action layer is intentionally **not** built on MCP (Model Context Protocol). The catalog is a small, in-process registry with server-authored `build` functions and a fixed sensitivity level per action — the whole point is that the set of capabilities and their risk levels are owned by the server and cannot be expanded or re-leveled by anything the model or a page sees. An `ai-actions.json`-style, site-declared action manifest is deliberately **not consumed** *from the page / `host_context`*, because its author is spoofable — a hostile page could otherwise declare its own high-privilege actions.

> **Update (2026-07-15) — this constraint still holds, and the manifest respects it.** The catalog is now **host-declared via a JSON manifest**, but the manifest is loaded from a **server-side file/env the operator sets at deploy time**, *never* from the page or `host_context`. So capabilities and risk levels remain server-owned — the manifest merely externalizes them to config instead of hard-coding them. The spoofable, page-declared variant above is *still* refused. Full reasoning and the trust table: [[wiki/concepts/host-actions]].

↩ Hub: [[wiki/concepts/actions-and-adapters]]
