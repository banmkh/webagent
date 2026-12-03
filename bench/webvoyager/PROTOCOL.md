# WebVoyager sample: protocol (frozen before the run)

Written and committed on 2026-12-03 **before** any sampled task was given to the agent. Later changes go in "Deviations" at the end, never into the text above it.

## Question
How often does WebAgent (extension, production server and model) finish tasks that were written by others, on websites it was not built for?

## Data
- WebVoyager (He et al., 2024, "WebVoyager: Building an End-to-End Web Agent with Large Multimodal Models"), 643 tasks on 15 live websites, Apache 2.0, copied unchanged into `data/`.
- **Sites excluded before any run**, because an ordinary automated visit to the start page was blocked on 2026-12-03: Allrecipes, Cambridge Dictionary, Google Search. We do not work around such blocks. 12 sites and 515 tasks remain.
- **Sample:** 4 tasks per remaining site, 48 in total, drawn with seed 20261203 (`select_tasks.py`, output in `sample.json`). No task is replaced for being hard, vague, unsupported or out of date.
- **One edit:** Booking and Google Flights cannot search past days, so their dates move to the next occurrence at least 14 days ahead (`date_shifted`, original kept). All other text is verbatim English.
- 4 further tasks (`pilot.json`), not in the sample, are used only to debug. They showed two general defects (a false "human verification" on ordinary pages, and a stop when a slow page replaced itself), which were fixed in the same commit, before the freeze.

## System under test
- Server: AWS deployment of the commit that adds this file, model `deepseek/deepseek-v4.1-flash`, temperature 0, at most 8 page steps per request.
- Extension: bench build of the same commit (differs from the user build only in pre-granted site permissions), Chrome for Testing 148 headless, 1200×900, Vietnamese IP address, not signed in anywhere, cookies cleared before each task.
- The agent, its prompts and its settings do not change during the run.

## Procedure
1. Open the task's start page, give the task text to the panel once.
2. The harness plays a user who agrees: it confirms L2 cards (at most 8 per task). It never types an L3 code and never does a hand-off; either ends the task as failed.
3. If the reply says the step limit was reached, the harness sends "continue" **once**. WebVoyager allows 15 steps; this gives at most 16. Results are reported with and without it.
4. Limit 240 s per message.
5. One run per task. A run is repeated only when it broke before the agent's first step (page did not load, browser crash), at most twice, and this is recorded.
6. Stop when the agent has spent $0.60.
7. Saved per task: steps, full answer, final URL, the last screenshots (one per observed step, at most 5), and cost, tokens and calls from the server's usage log.

## Scoring
- **Task success rate (SR)** = successful tasks / all 48 tasks. A task with no answer (refused, stopped, handed off, timed out, clarification asked) is a failure and is not judged.
- **Judge:** WebVoyager's own evaluation prompt, verbatim (`judge.py`), with the task, the answer and up to 5 last screenshots, temperature 0. Two judges from other model families than the agent: `anthropic/claude-haiku-5.5` and `openai/gpt-5.4-mini`.
- **Primary result:** success only if **both** judges say SUCCESS. Also reported: each judge alone, their agreement and Cohen's κ.
- **Human check:** `review.py` writes a page with every answer and its screenshots for the author to label. Human labels, once given, are reported next to the judges, with the agreement. They do not silently replace the primary result.
- 95% confidence intervals: Wilson.
- Secondary: SR per site, by reference type (`golden`: one fixed answer; `possible`: open or changing), steps, time, cost, reason of each failure.

This is the only benchmark of the project that uses an LLM as judge: the answers are open and the sites change, so string matching does not work. All others are scored by code.

## What this can and cannot show
- 48 tasks give a wide interval (about ±14 points). It is an estimate, not a ranking.
- It is a subset with blocked sites removed, on live pages of December 2026, with other judges. **It must not be compared number to number with published WebVoyager results.**
- The agent reads page structure and text, not images.

## Deviations
1. **Cut verdicts (2026-12-03, after the first judging pass, before reading any score by task).** In 7 of 94 replies, all by `claude-haiku-5.5`, the reasoning reached the original prompt's 1000-token limit before the verdict. Those 7 were asked again with the same messages and a limit of 3000 (`judge.py --retry-cut`). A missing verdict counts as not successful in the first pass; both results are reported. `judgements.first.json` keeps the first pass.
2. **Supplementary judge (2026-12-03, decided after the results of the two judges were known, written before it ran).** Claude Opus 5.5 judges the same 47 answers once each, because the two judges agree poorly (κ = 0.26). It gets the same prompt, message layout and screenshots (`judge_extra.py`), in a new headless Claude Code process per answer, with no tools, no project files and no earlier verdicts. Differences: temperature and seed cannot be set, and the reply has no 1000-token limit. It is from the same family as `claude-haiku-5.5`, so it is not a third independent family. Reported: its own success rate over 48, agreement and κ with each judge and with the primary result, and the majority of three. **It does not change the primary result**, and it does not replace the human labels.
