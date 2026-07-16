---
type: history
tags: [history, delivery, worktrees]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/plans/sess-b4-sse-crawl-intelligence.md"]
---

# Round 4 — SSE Backend + Crawl Intelligence

### Round 4 (merge `95791f1`)

- **sess-b4** — the backend SSE endpoint (`7f31708`) sharing `_run_chat_and_persist`
  so the `result` event is byte-identical to `/v1/chat`; three drop-only
  deterministic offline crawl gates; observability fixes. The contract was amended
  for v1 answer-chunking (`efaf7a0`). See [[wiki/architecture/http-api]] and
  [[wiki/widget/streaming-client]].
- **Manager-shipped mid-round-4** (glue commits): the `/dashboard` monitor +
  crawl-run tracking (`c9c190f`), the direct-ingest API for SPA/private sites
  (`ede4e45`), the `CRAWL_ALLOW_PRIVATE` dev flag (`b9f0d3f`), deterministic
  crawl-scope globs + `{id}`-template collapse (`0cb921a`), and configurable
  `COPILOT_MAX_TOKENS` for free-tier keys (`615ee74`).
- Newest commits (`d724a19`, `bbefb1a`) mark B4 shipped and queue round-5 work;
  `bbefb1a` also dropped a hardcoded critic `max_tokens=120`.

Part of [[wiki/history/slices]].
