---
type: history
tags: [history, delivery, roadmap, decision-log, worktrees]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/plans/roadmap-future.md", "helpdesk-vault/plans/slice-1-agent-core.md", "helpdesk-vault/plans/sess-b-kb-rag.md", "helpdesk-vault/plans/sess-a2-preact-markdown.md", "helpdesk-vault/plans/sess-b2-eval-critic.md", "helpdesk-vault/plans/sess-a3-streaming-theming.md", "helpdesk-vault/plans/sess-b3-crawler-pgvector.md", "helpdesk-vault/plans/sess-b4-sse-crawl-intelligence.md", "helpdesk-vault/PROGRESS_REPORT.md"]
---

# Delivery Slices

**TL;DR:** The co-pilot was built as a foundational slice followed by four
review-gated rounds, developed in parallel across three git worktrees (A = widget,
B = backend, manager = glue/merges). Round 5 is queued. The
`helpdesk-vault/plans/*.md` files are the raw per-slice layer; `helpdesk-vault/plans/roadmap-future.md` is the
living roadmap this page synthesizes.

## The delivery arc

- [[wiki/history/slices/slice-1-agent-core]] — the StateGraph agent core + embeddable widget.
- [[wiki/history/slices/slice-2-kb-rag]] — knowledge package, retrieve/generate, abstain-before-LLM.
- [[wiki/history/slices/round-2-preact-critic]] — preact/markdown swap + the evaluate critic loop.
- [[wiki/history/slices/round-3-sse-crawler]] — SSE client + crawler/pgvector persistence.
- [[wiki/history/slices/round-4-sse-crawl-intel]] — backend SSE + crawl gates + manager glue.
- [[wiki/history/slices/round-5-queued]] — resilience, classify fix, RBAC, URL triage + backlog.

## Context

- [[wiki/history/slices/decision-log]] — SSE-contract-first, model tiers, RBAC-after-B3.
- [[wiki/history/slices/worktree-model]] — the A/B/manager worktrees + stakeholder PROGRESS_REPORT.

## See also

- [[wiki/architecture/agent-graph]] · [[wiki/knowledge/rag-pipeline]] · [[wiki/knowledge/crawler]] · [[wiki/knowledge/database]] — slices 1–3
- [[wiki/concepts/abstain-and-critic]] · [[wiki/widget/streaming-client]] · [[wiki/llm/failure-modes]] — rounds 2–5
- [[wiki/rules/wiki-maintenance]] · [[overview]]
