# WebVoyager round 2: protocol (frozen before the run)

Written and committed on 2026-12-03 **before** any task of this sample was given to the agent. Later changes go in "Deviations" at the end.

## Question
Round 1 (`PROTOCOL.md`) gave 2/48. Its two largest causes of failure were "stopped early" (14) and "result not read" (12). Both were worked on, using round 1's tasks as the development set. Does the change help on tasks it was **not** developed on?

## Design
- **Same tasks, two versions, compared task by task.** Before = `bdef86d` (server and extension of round 1). After = the commit that adds this file (server and extension).
- **Sample:** 48 new tasks, the next 4 per site of the same shuffle (`sample2.json`, `select_tasks.py --check`; the 5th was the pilot's). Same 12 sites, same date shift, no task replaced.
- **Order:** the whole before arm, then the whole after arm, the same evening. Live pages can change in between; this is not corrected.
- **Servers:** both run on the development computer with the same settings (model `deepseek/deepseek-v4.1-flash`, temperature 0, 8 page steps, no knowledge base), not on AWS as in round 1. The two arms differ only in the code.
- **Procedure per task:** exactly as in round 1 (`run.py` of each version; its procedure is the same).
- **Budget:** $0.25 for the before arm, $0.40 for the after arm, $0.40 for the judges. A task not run because a budget ended counts as a failure, and the report says how many there were.

## Scoring
- Same judges, prompt, screenshots and rule as round 1 (`judge.py`, then `--retry-cut` for replies cut before their verdict). A task with no answer is a failure and is not judged.
- **Primary:** success only if both judges say SUCCESS; before against after with the exact McNemar test, two-sided, α = 0.05.
- Also reported: each judge alone, at least one judge, Claude Opus 5.5 (`judge_extra.py`, as a supplementary judge), majority of the three, time, steps, calls and cost.
- If the judge budget ends before both judges have seen every answer, only the answers both have seen in both arms are compared, and that is stated.

## What this can and cannot show
- With few successes in the before arm the test needs about 6 gains and no loss to reach p < 0.05. A smaller effect may be real and not shown.
- The before arm also says how much round 1's rate depends on its sample.
- Opus 5.5 and Haiku 5.5 are one model family. Human labels are still the reference for which judge is right.

## Deviations
1. **Order of judging (2026-12-03).** The judge budget was split by hand into halves per arm, so the first pass stopped before the `--retry-cut` step of the after arm (3 replies of `claude-haiku-5.5` cut before their verdict). The step was then run inside the total budget ($0.397 of $0.40). It was run after the first summary had been seen. Primary result before it: 19/48 against 9/48, p = 0.006 (`summary.first.json`); after it: 20/48 against 9/48, p = 0.003.
2. **Impossible date (found 2026-12-04).** The date shift moved `Booking--28` from a leap year to "February 29, 2027", a day that does not exist. The task was kept and counts as a failure in both arms.
