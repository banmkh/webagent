---
type: history
tags: [history, decision-log]
updated: 2026-07-16
status: current
sources: ["helpdesk-vault/plans/roadmap-future.md"]
---

# Decision Log Highlights

From `helpdesk-vault/plans/roadmap-future.md`:

- **2026-07-01 — SSE contract pinned before implementation.**
  `helpdesk-vault/contracts/streaming-v1.md` was written and merged (`5912d35`)
  before either side coded against it; the `result` is authoritative over streamed
  tokens *because the critic may regenerate or abstain after tokens are sent*. See
  [[wiki/widget/streaming-client]].
- **2026-07-02 — round-3 model tiers** — per-role model selection so the critic can
  use a decorrelating family.
- **2026-07-02 — RBAC sequenced after B3.** Role verification needs a per-site
  signing secret that comes from B3's site registry, so RBAC was deliberately
  deferred to round 5.

Part of [[wiki/history/slices]].
