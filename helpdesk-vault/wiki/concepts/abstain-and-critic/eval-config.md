---
type: concept
tags: [config, eval, knobs, critic]
updated: 2026-07-16
status: current
sources: ["src/copilot/config.py"]
---

# EVAL_* configuration knobs

From `src/copilot/config.py` (see [[wiki/ops/configuration]]):

| Knob | Default | Effect |
|---|---|---|
| `EVAL_ENABLED` | `true` | Master switch; when false, `_after_generate` skips straight to respond. |
| `EVAL_MIN` | `3` | The minimum groundedness and relevance score to pass. |
| `EVAL_MAX_ATTEMPTS` | `1` | Regeneration budget, **clamped to `[0, 3]`**; the loop's hard bound. |
| `EVAL_STRONG_SCORE` | `0.75` | If the top retrieval score clears this, skip the critic entirely. |
| `EVAL_MODEL` | `""` → base model | Which model runs the critic. |

Because `_after_generate` calls `load_config()` at invoke time, changing `EVAL_ENABLED` / `EVAL_STRONG_SCORE` takes effect without rebuilding the graph.

↩ Hub: [[wiki/concepts/abstain-and-critic]]
