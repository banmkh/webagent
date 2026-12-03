---
type: ops
tags: [benchmark, extension, evaluation]
updated: 2026-12-03
status: current
sources: ["bench/webvoyager/PROTOCOL.md", "bench/webvoyager/select_tasks.py", "bench/webvoyager/run.py", "bench/webvoyager/judge.py", "bench/webvoyager/judge_extra.py", "bench/webvoyager/PROTOCOL-2.md", "bench/webvoyager/compare.py"]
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

## Round 2: before and after (2026-12-03)
Protocol `PROTOCOL-2.md`, files `bench/webvoyager/results/2026-12-03-round2/`. 48 **new** tasks (same 12 sites), each run once with `bdef86d` and once with `3e41d54` ([[extension-runtime]], "Going on when the page does not answer"). Both servers local, same settings. Round 1's tasks were the development set.

| Success | Before | After | Gained / lost | McNemar p |
|---|---|---|---|---|
| **Both judges (primary)** | 9/48 = 18.8% [10–32] | **20/48 = 41.7% [29–56]** | 12 / 1 | 0.003 |
| claude-haiku-5.5 alone | 9 | 21 | 12 / 0 | < 0.001 |
| gpt-5.4-mini alone | 12 | 25 | 14 / 1 | 0.001 |
| Opus 5.5 (supplementary) | 8 | 20 | 12 / 0 | < 0.001 |

- **Price of it:** median 19.8 s instead of 6.9 s per task, 3.5 steps instead of 2, $0.365 instead of $0.169 for the 48 tasks.
- Judges agree better than in round 1: κ = 0.82 before, 0.75 after.
- **Do not compare round 2 with round 1's 2/48.** The old version itself scores 9/48 here: other tasks, and a local server instead of AWS. Only before against after is a fair comparison.
- The sites are the same as in the development set, only the tasks are new. It does not show the effect on other sites.
- **Why 28 still fail** (`after/failure_causes.json`, read by hand after scoring): search or filter not finished 8; date picker or dialog 5; blocked, blank or error page 4; right page but the fact not read 4; wrong choice or constraint 4; the two judges disagree and Opus accepts 3.
- The two "I didn't understand" answers were a blocked page (Amazon's challenge) and a blank first page (Booking): the message is wrong, and the first read does not wait for an empty page (`fresh` is only set after a step).
- `Huggingface--12`: the right model was named "[token]" because the PII mask took a long model name for a secret.

Related: [[extension-runtime]], [[user-feedback]].
