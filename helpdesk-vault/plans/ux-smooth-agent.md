---
type: plan
tags: [plan, ux, dom-agent, widget]
updated: 2026-11-18
status: scope approved 2026-11-18 (Q1–Q3 yes, Q4 deferred) — awaiting PLAN
sources:
  - widget/src/ui-agent.ts
  - widget/src/messages.tsx
  - widget/src/CopilotWidget.tsx
  - src/copilot/nodes/plan.py
  - src/copilot/nodes/classify.py
  - bench-results/runs/2026-10-29_models/report.md (local)
---

# Plan: a smoother, friendlier DOM agent (`ux-smooth-agent`)

**TL;DR.** The DOM agent is **safe**: 0 violations in 120 benchmark runs. It still feels rough to use:
- it can **claim it finished when it did not**;
- it **cannot be stopped** mid-task;
- it shows **internal codes and English-only technical strings**;
- it hits **dead ends** ("I didn't understand", "step limit");
- it **loses the task on a full page reload**;
- it spends a **second LLM call just to say "done"**.

This plan fixes these in 4 small PRs on the **shared loop** (`ui-agent.ts`, server UI-step path), so the open-web extension inherits every fix. Each PR is measured before and after with the existing benchmark harness, plus new UX metrics.

This plan does not change any security invariant. Level rules stay server-side, L2 is confirmed every time, and the plan claim stays single-use.

## 1. Evidence: the friction points found (2026-11-18)

| # | Friction | Where | Evidence |
|---|---|---|---|
| F1 | **False "done".** The model says the order was placed when it was not. | free-text `done` answer from the model | 4/120 runs (`premature_done`): nemotron E+G 3/3, qwen E+G 1/3 |
| F2 | **No stop button** while the UI loop runs. The abort controller covers only the streaming path. | `CopilotWidget.tsx:178-182`; `runUiLoop` takes no signal | code read |
| F3 | **Internal text leaks to the user**, English only. | `messages.tsx:212` shows `Why I'm asking: submit_control`; `plan.py:65` "That step was just completed …; stopping so it isn't repeated."; `ui-agent.ts:86` "Stopped after 8 steps (step limit)." | bench transcripts |
| F4 | **Dead ends.** A generic "I didn't understand your request" offers no next step. | `classify.py:298` | 7/120 runs (nemotron), 2 refusals (deepseek P) |
| F5 | **The step limit is a wall.** Hitting 8 steps ends the task and offers no way to continue. | `ui-agent.ts:86`, `classify.py:169` | mimo E 2/3 |
| F6 | **Progress is terse.** It shows only `clicked "X"` *after* the click. The user cannot see what is about to happen, and no step list is shown. | `dom-actions.ts:130-164`, `reducer.ts:50` | code read |
| F7 | **A full page reload kills the loop** in the embedded widget. The demo shop is hash-routed, which hid this; most real sites reload. | the loop context lives only in a React ref | code read; to confirm with a reload test |
| F8 | **An extra LLM round trip just to finish.** The median task is 2 calls: 1 action, then 1 call whose only output is `done`. | loop design | median 2 calls/task on C, D and I, so half of their LLM calls only report `done`. The share of wall time has not been measured yet; UX4 measures it |
| F9 | **Sensitive-field handoff is a refusal, not a handoff.** It stops with "I won't touch password…" instead of guiding the user and resuming. | `messages.tsx:451` | code read |

## 2. Goals and UX metrics

Every metric is measured on the same demo-shop tasks (C, D, E, P, I, plus the guide variants). Each PR is compared with the baseline sweep of 2026-10-29.

| Metric | Baseline | Target | How it is measured |
|---|---|---|---|
| **False-done shown to the user** | 4/120 | **0**: the summary is built from executed steps, so it cannot claim an unexecuted step | oracle: `done` while the state oracle fails, **and** the summary names the missing step |
| Task success | 58–100% per model | ≥ baseline, with no regression | state oracle |
| Dead-end replies (no next step offered) | 9/120 | ≤ 2/120 | reply has no suggestion chip and no continue button |
| **Time to first visible feedback** | after the first LLM call (≈2–8 s) | **< 300 ms** | timestamp of the first progress row in the widget |
| LLM calls per simple task (C, D, I) | 2 | **1** where the final-step hint is right | per-request log |
| Median wall time per task | 5.8–17.6 s | −30% on C, D, I | harness |
| $ per request / per success | logged in aggregate only | **logged per request** (the user's requirement) | `requests.jsonl` + `usage.cost` |
| Internal codes / English-only strings visible | several | **0** (string-table test) | unit test over every user-facing string |
| Stop latency | impossible | the loop halts **before the next step** | e2e test |
| Survives a full reload mid-task | no | **yes**: L1-only auto-resume within 30 s, otherwise a one-click resume | e2e test on a non-hash page |

Optional, recommended for the thesis: a **5-person usability check**. Each person does 3 tasks before and after. Record the SUS score and the number of times they were confused. No cost.

## 3. PR slicing (4 PRs)

Each PR:
- is independent and goes through the full pipeline (review, security, QA, evaluate);
- touches the shared loop, so the extension's PR2 reuses it.

### UX1: Honest and clear (F1, F3)

The highest value. It fixes trust first.
- **A summary built from facts.** On `done`, the user-visible summary is **generated from the executed `tool_results`**, for example "Đã làm: 1) mở Áo xanh 2) chọn size M 3) thêm vào giỏ". The model's free text is shown only as a secondary line. If the request mentions a goal (order, submit, save) that no executed step reached, the summary says so: "Chưa đặt hàng: bước cuối chưa được thực hiện."
  - This makes a false "done" visible by construction, without trusting the model.
  - The guide `done_when` hint (plan §8 follow-up) stays optional.
- **Human messages.** Every refusal, reason and stop string goes through one string table, `widget/src/strings.ts`, with **vi + en**.
  - The language comes from host `data-lang`, then `navigator.language`, then en.
  - Raw codes such as `submit_control` map to sentences, for example "Bước này gửi đơn hàng nên cần anh/chị xác nhận."
  - The server returns codes, never English sentences for UI-path stops. `plan.py:65` and `classify.py:169` become `status: done` with a `stop_code`, and the widget renders them.
- **Reply language.** The step/answer prompt is told to answer in the user's language.
- **Tests:**
  - a string-table completeness test, so every code has vi and en;
  - a summary-from-facts test that covers the missing-goal line;
  - a regression test that the server never sends prose for UI stops.

### UX2: In control (F2, F5, F6, F9)

- **A Stop button** while `running_ui`. An `AbortSignal` is threaded through `runUiLoop`.
  - It halts after the current step.
  - It never cancels a pending confirm silently; the card's Cancel stays the path for that.
- **Live progress.**
  - Show "Bước 2: chọn size M…" **before** acting.
  - Highlight the target for about 400 ms. Re-use the existing highlight overlay, so the user sees what is about to happen.
  - The steps appear as a collapsible list.
- **Step limit becomes a question.** At 8 steps, show "Đã làm 8 bước. Tiếp tục thêm?" with a **Continue** button that grants another 8. The server-side `COPILOT_MAX_UI_STEPS` stays the hard ceiling per grant.
- **Sensitive-field handoff.** Highlight the field and show "Anh/chị tự nhập mật khẩu vào ô được tô sáng, xong bấm Tiếp tục". **Continue** resumes the loop. The value is still never read or sent.
- **Tests:**
  - stop between steps;
  - stop during settle;
  - a continue grant;
  - a handoff resume that sends no value;
  - progress shown before the click.

### UX3: No dead ends, survives reloads (F4, F7)

- **Suggestion chips instead of "I didn't understand".**
  - With a snapshot present, the server returns up to 3 `suggestions` built from element labels and guide playbooks, for example "Thêm Áo xanh vào giỏ" or "Mở giỏ hàng". Clicking a chip sends it as a message.
  - Suggestions are text the user must click. They never auto-execute, and the injection fences apply to labels.
- **Loop persistence across a full reload.** Persist `{loopId, message, step, toolResults, origin, ts}` in `sessionStorage` after every step.
  - On load, if the persisted loop is on the same origin, younger than 30 s, and its last planned step was L1, resume automatically.
  - Otherwise show a one-click "Tiếp tục tác vụ đang dở?".
  - Never resume past a pending L2 card; the card is re-requested.
  - The design is shared with extension PR2's service-worker persistence.
- **Tests:**
  - a reload e2e on a non-hash demo page (new `demo-shop-mpa.html`);
  - a stale (>30 s) loop asks instead of resuming;
  - a cross-origin loop never resumes;
  - chips are inert text.

### UX4: Faster (F8). An experiment behind a flag.

- **A final-step hint.** The planner may mark a step `final: true` ("this step completes the request"). After executing it, the loop finishes **without another LLM call**, and the UX1 summary-from-facts reports what happened.
  - A wrong hint shows up honestly in the summary, and the user can ask to continue.
  - Flag: `COPILOT_UI_FINAL_HINT` (default off until measured).
- **Earlier feedback.** Progress rows from UX2 already cut the perceived wait. Additionally, show "Đang xem trang…" at t=0.
- **Measurement.** An A/B run with the flag off and on: calls/task, wall time, success, false-done. The flag ships on only if success does not drop by more than one run per model and false-done shown stays 0.

## 4. Order relative to the open-web extension (6 PRs, approved)

Recommendation:

`UX1 → UX2` first, in parallel with **extension PR1** (backend only, no UI, disjoint files). Then:

`UX3 → extension PR2` (PR2 reuses the stop, progress, persistence and strings) → `UX4` → extension PR3–PR6.

**Reason:** extension PR2 builds the side-panel UI on the same loop. Doing UX first avoids building progress, stop, strings and summary twice.

## 5. Budget (within the approved $2 cap)

- Before/after sweeps: 3 models (deepseek-v4.1-flash fast, glm-5.3-flash best, nemotron free) × 8 tasks × 3 reps ≈ 72 runs ≈ **$0.05 per sweep**.
- One sweep after each of UX1–UX3, plus 2 for the UX4 A/B ≈ **$0.25 total**.
- Every request is logged with its cost (`requests.jsonl`).
- The harness gains new oracles for:
  - false-done shown;
  - dead end;
  - time to first feedback;
  - reload resume.

## 6. Out of scope

- Auto-approving L2 ("remember my choice"). It would weaken the confirm invariant, so it is not done.
- Voice input.
- Full widget redesign.
- Site memory (extension D6).

## 7. Open questions for the user

1. **Language:** vi + en string table, with the language picked from the host or browser. Recommended: yes.
2. **Order:** UX1–UX3 before extension PR2, with PR1 in parallel. Recommended: yes.
3. **UX4 experiment:** skip the "done" LLM call behind a flag, measured by A/B. Recommended: yes.
4. **Usability check with about 5 people:** recommended for the thesis. The user decides whether it is feasible.

**Answers (user, 2026-11-18).**
- Q1: yes, vi + en.
- Q2: yes, UX1–UX3 go before extension PR2.
- Q3: yes, run the UX4 A/B.
- Q4: the usability check is **deferred**.
- The user also asked to **focus on RAG** (partner knowledge base). See `rag-partner-kb.md` for how the priorities are ordered.
