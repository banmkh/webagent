---
type: ops
tags: [benchmark, extension, evaluation]
updated: 2026-12-03
status: current
sources: ["bench/webvoyager/PROTOCOL.md", "bench/webvoyager/select_tasks.py", "bench/webvoyager/run.py", "bench/webvoyager/judge.py"]
---

# WebVoyager sample (public benchmark)

**TL;DR** 48 tasks written by others (WebVoyager, 12 live sites, 4 per site, fixed seed) run once each against the production server. The protocol was committed before the run. It is the project's only benchmark that uses LLM judges.

- **Protocol:** `bench/webvoyager/PROTOCOL.md`: sample, exclusions, procedure, scoring, limits. It is frozen; changes go in its "Deviations".
- **Sample:** `select_tasks.py` → `sample.json` (48) and `pilot.json` (4, harness debugging only). `--check` verifies it.
- **Run:** `run.py` drives the bench build in Chrome for Testing: accepts L2 cards, never types an L3 code, sends "continue" once after the step limit. Resumable.
- **Judge:** `judge.py`, WebVoyager's own prompt verbatim, two models from other families than the agent. Primary success needs both.
- **Not comparable** number to number with published WebVoyager results: a subset, blocked sites removed, other judges, other date.

Related: [[extension-runtime]], [[user-feedback]].
