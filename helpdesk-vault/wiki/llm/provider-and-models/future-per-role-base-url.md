---
type: llm
tags: [openrouter, model-routing]
updated: 2026-07-16
status: current
sources: ["src/copilot/llm.py"]
---

# Future: Per-Role base_url

Today all roles share one `base_url`. `helpdesk-vault/plans/roadmap-future.md` notes a planned evolution to a
**per-role `base_url`** so, e.g., the critic could run against a different
provider entirely (not just a different OpenRouter model) — further decorrelating
failure and letting cost/latency be tuned per role.

The single-call-site design of `chat_completion` (see
[[wiki/llm/provider-and-models/the-seam]]) is what keeps that change small.

Part of [[wiki/llm/provider-and-models]].
