---
type: overview
tags: [overview, synthesis, architecture, security, rag, widget, ops]
updated: 2026-11-20
status: current
---

# WebAgent — System Overview

**TL;DR:** WebAgent (formerly Sitekick; code ids keep `copilot`) is an embeddable AI co-pilot: one `<script>` tag gives a host site grounded, cited Q&A
over its own docs plus security-gated execution of host-declared actions. The widget and the LLM
are untrusted; everything risky (sensitivity levels, identifiers, outbound HTTP) is
server-authoritative.

A turn flows widget → `/v1/chat` → one nine-node LangGraph: **classify** routes it to the
question lane (retrieve → generate → bounded critic; abstains rather than hallucinates), the
action lane (plan → guard by L1/L2/L3 → execute or confirm/verify via single-use plans), or
outlier → clarification. Results narrate optionally; failures surface the backend's reason.

- [[wiki/architecture/agent-graph]] — the graph, lanes, and entry points
- [[wiki/security/guardrails]] — the invariant set (IDOR, re-derivation, single-use claim)
- [[wiki/security/sensitivity-model]] — server-owned L1/L2/L3
- [[wiki/knowledge/rag-pipeline]] · [[wiki/knowledge/crawler]] — how knowledge gets in
- [[wiki/concepts/host-actions]] — the host-declared action manifest + token forwarding
- [[wiki/concepts/dom-agent]] — page-operating UI steps: server plans, widget executes (opt-in)
- [[wiki/knowledge/rag-pipeline/vietnamese-retrieval]] — Vietnamese partner KB: page-aware chunks, e5-small, routed BM25
- [[wiki/concepts/open-web-extension]] — the same agent on any site through a Chrome extension: personal tokens, origin policy, accounts and quota ([[wiki/concepts/open-web-extension/accounts-and-quota]])
- [[wiki/ops/trace-log]] · [[wiki/ops/deploy-aws]] — experiment tracing and the single-host AWS deployment
- **Where things stand right now:** [[wiki/ops/project-status]]
- [[wiki/widget/embedding]] · [[wiki/widget/streaming-client]] — the browser side
- [[wiki/llm/provider-and-models]] — one LLM seam, per-role model routing
- [[wiki/ops/docker-and-ci]] — a built image is a passed test gate
- [[wiki/history/slices]] — delivery arc + current status
- [[index]] — full catalog
