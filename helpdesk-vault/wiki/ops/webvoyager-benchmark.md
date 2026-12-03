---
type: ops
tags: [benchmark, extension, evaluation]
updated: 2026-12-03
status: current
sources: ["bench/webvoyager/PROTOCOL.md", "bench/webvoyager/select_tasks.py", "bench/webvoyager/run.py", "bench/webvoyager/judge.py", "bench/webvoyager/judge_extra.py"]
---

# WebVoyager sample (public benchmark)

**TL;DR** 48 tasks written by others (WebVoyager, 12 live sites, 4 per site, fixed seed) run once each against the production server. The protocol was committed before the run. It is the project's only benchmark that uses LLM judges.

- **Protocol:** `bench/webvoyager/PROTOCOL.md`: sample, exclusions, procedure, scoring, limits. It is frozen; changes go in its "Deviations".
- **Sample:** `select_tasks.py` → `sample.json` (48) and `pilot.json` (4, harness debugging only). `--check` verifies it.
- **Run:** `run.py` drives the bench build in Chrome for Testing: accepts L2 cards, never types an L3 code, sends "continue" once after the step limit. Resumable.
- **Judge:** `judge.py`, WebVoyager's own prompt verbatim, two models from other families than the agent. Primary success needs both.
- **Not comparable** number to number with published WebVoyager results: a subset, blocked sites removed, other judges, other date.

## Result (2026-12-03, server and extension `bdef86d`)
Files: `bench/webvoyager/results/2026-12-03/`.

| Measure | Success [95% Wilson] |
|---|---|
| **Both judges (primary)** | **2/48 = 4.2% [1–14]** |
| claude-haiku-5.5 alone | 3/48 |
| gpt-5.4-mini alone | 9/48 = 18.8% |
| At least one judge | 10/48 = 20.8% [12–34] |

- Judges agree on 83% of 47 answers, κ = 0.26: one demands that every fact be visible in the screenshots, while the agent also reads text outside the viewport. A human label is needed (`review.py` → `review.html`).
- **Supplementary judge** (`judge_extra.py`, `extra.json`; decided after the results were known, does not change the primary result): Claude Opus 5.5 in a new headless Claude Code process per answer, same prompt and screenshots, gives 3/48 = 6.2% [2–17]. Agreement with haiku 96% (κ = 0.64), with gpt-5.4-mini 83% (κ = 0.26), with the primary result 98% (κ = 0.79). Majority of three: 2/48. It accepts 2 of the 9 answers that gpt-5.4-mini accepts. With so few successes κ rests on a handful of answers, and Opus and haiku are one family, so the human labels are still needed.
- Deviation: 7 verdicts cut off by the original 1000-token limit were asked again with 3000.
- Agent $0.179 (median $0.0035, 11 s per task), judges $0.194.
- **Why it fails** (46 tasks, one main cause each, read by hand after scoring, `failure_causes.json`): stopped early instead of opening the page that has the answer 14; reached the page but did not read the result (still loading, beyond the 2000 characters, drawn as images) 12; partial or wrong answer 9; stuck in a date picker or dialog 8; not understood at the first step 3.
- The 94/95 of the own extension benchmark measures short steps with a clear end state on sites used during development. It is not a measure of ability on any website.

Related: [[extension-runtime]], [[user-feedback]].
