---
type: ops
tags: [ops, configuration, environment, critic]
updated: 2026-07-16
status: current
sources: [".env.example", "src/copilot/config.py"]
---

# Eval Critic Config

| Variable | Default | Purpose |
|----------|---------|---------|
| `EVAL_ENABLED` | `true` | Master switch for the critic. |
| `EVAL_MIN` | `3` | Minimum score (1–5) required for **both** groundedness and relevance. |
| `EVAL_MAX_ATTEMPTS` | `1` | Regenerate attempts before abstaining, clamped to `[0,3]`. |
| `EVAL_STRONG_SCORE` | `0.75` | Retrieval score at or above which the critic is skipped (the retrieval is strong enough to trust). |

Full critic loop: [[wiki/concepts/abstain-and-critic]].

Part of [[wiki/ops/configuration]].
