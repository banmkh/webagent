---
type: ops
tags: [extension, feedback, observability, privacy]
updated: 2026-11-24
status: current
sources: ["src/copilot/ext_routes.py", "src/copilot/accounts.py", "src/copilot/db.py", "src/copilot/trace.py", "src/copilot/feedback_cases.py", "src/copilot/app.py", "scripts/replay_case.py", "extension/src/panel-view.ts", "extension/src/service-worker.ts", "extension/src/protocol.ts"]
---

# User feedback (per answer)

**TL;DR** Every extension answer, and every stopped loop, has 👍 / 👎 under it. 👎 opens fixed reason chips plus an optional note of at most 300 characters. The vote is stored server-side in `ext_feedback` against the **turn id** `ext-<loopId>`. That id is the prefix of every step's correlation id, so a 👎 leads straight to the trace of that turn. It was added 2026-11-23 so that small defects are found from real use, not only by the developer testing.

Since 2026-11-24, a 👎 also keeps a **feedback case** unless the user unticks "Send page context". The case holds what the agent saw and did on that turn, plus the page at vote time. Without it, the trace alone could not rebuild the context: strings are capped at 4000 characters, the file rotates, and at `content` level it has no prompts or snapshots. See [§ Feedback cases](#feedback-cases-2026-11-24).

## Flow
1. **Tag the turn.** `service-worker.ts` `answerRef` tags the assistant or system turn with:
   - `turnId = ext-<loopId>`;
   - `outcome`: the result status or stop reason;
   - `origin`: the site origin only.
2. **Panel.** `panel-view.ts` `renderFeedback` draws the controls.
   - 👍 and 👎 both send at once (2026-11-23: a 👎 used to wait for Send, and a real user's votes never arrived).
   - 👎 also opens an optional details form; Send re-posts the same turn, replacing the vote with reasons and a note. The choices live in `LocalState`, so a state push never wipes them.
   - Saved history is read-only and has no controls.
3. **Send.** The panel sends `{type:'feedback'}` → `POST /v1/ext/feedback` with the personal bearer token. Guests can send feedback too, and it does not count against the chat quota.
4. **Validate and store** (`ext_routes.parse_feedback`):
   - `turn_id` must be `^ext-[A-Za-z0-9_-]{1,64}$`;
   - `rating` is `up` or `down`;
   - `reasons` must be a subset of `wrong_action, stopped_early, wrong_answer, language, slow, other`; unknown codes get 400;
   - the note is ≤300 characters and passes through `trace.mask_text`, so passwords, cards and keys are masked;
   - the origin is reduced to `scheme://host`.
   - Storage is one row per `(user_ref, turn_id)`, so a second vote replaces the first.
   - Each identity can send at most 200 per UTC day (`feedback_limit` 429).
   - Each vote also writes a trace event, `ext.feedback`.
5. **Read back** with the admin token:
   - `GET /v1/admin/ext/feedback?rating=down&days=7` returns the rows plus up/down counts;
   - then `GET /v1/admin/traces?cid=ext-<loopId>*` returns every step of that turn. A `cid` ending in `*` is a prefix match (`trace.read_events`).

## Never stored in `ext_feedback`
Page text, the snapshot, fill values, the URL path or query. The note is the user's own words, masked. Page context lives only in the separate, consented `ext_feedback_case` (below).

## Feedback cases (2026-11-24)
**Why.** Diagnosing a real 👎 used to mean guessing the page and re-running the task. The vote row has no context, and the trace is truncated and rotates. A case keeps the exact inputs, so a 👎 becomes a replayable regression test from a real site.

**Capture (memory only).**
- `app._run_chat_and_persist` handles extension steps: a personal token with cid `ext-<loop>-s<k>` (`feedback_cases.turn_of`).
- For those steps it calls `trace.case_start()`. While the collector is set, every `trace.event` is **also** appended at FULL detail with secrets masked, whatever `COPILOT_TRACE` says. That includes the `llm.call` prompts and completions and the node outputs; `trace.enabled()` returns true while collecting.
- `_buffer_case_step` then stores one step in `app.state.case_buffer` (`feedback_cases.CaseBuffer`, keyed `(user_ref, turn_id)`):
  - the **request as received**, i.e. a replayable `/v1/chat` body: message, history, tool results, and the raw page model the extension already masked. `host_context` is cut down to `page_url`/`locale`, so no host auth token is kept.
  - `result.to_dict()`;
  - the collected events, with `dom_snapshot` dropped because it is already in the request.
- Limits:
  - each step ≤400 KB (events are dropped first, flagged `events_truncated`);
  - ≤12 steps per turn;
  - the buffer drops a turn after 3 h and holds ≤48 MB in total, oldest evicted first. One process only (single uvicorn worker).
  - A restart empties the buffer; a later 👎 then stores a case with `steps_missing: true` and only the final page.

**Store (only on 👎 + consent).**
- `POST /v1/ext/feedback` accepts `context: bool` and `final_page` (object ≤400 KB, re-masked by `trace.redact`).
- With `rating=down` and `context=true`, `_keep_case` builds `build_case(row, buffered steps, final_page, prior)` and upserts it into `ext_feedback_case(user_ref, turn_id, data JSONB, ts)`. A later Send keeps the first capture's steps and page unless it brings new ones.
- Any other vote (👍, or the box unticked) **deletes** the case.
- Retention:
  - each write prunes cases older than `COPILOT_FEEDBACK_CASE_DAYS` (default 60);
  - `DELETE /v1/ext/history` also deletes that account's cases.
- A case failure never fails the vote: it is logged as the trace event `ext.feedback_case_failed`.

**Extension.**
- The 👎 form has a "Send page context…" checkbox, **ticked by default** (user decision 2026-11-24, `panel-view.ts` `feedbackContext`).
- The first 👎 click sends `context:true` together with `final_page`.
  - `final_page` is the same masked page model a chat step sends. It comes from `service-worker.ts` `finalPage` → `driverFor(tab).snapshot('')`, with a 4 s cap.
  - It is taken only from the panel's tab (or else the loop's tab), only when that tab is on the turn's own origin, granted and not denied. The per-site "page text off" setting is honoured.
  - It is sent once per turn (`pageSentFor`).
- Send then carries the box's state. Unticking and pressing Send deletes the case.

**Read and replay.**
- `GET /v1/admin/ext/feedback` rows carry `has_case`.
- `GET /v1/admin/ext/feedback/case?user_ref=&turn_id=` (admin) returns the case.
- `python scripts/replay_case.py case.json` prints, per step: the page, the message, earlier steps, the result and the LLM call count.
- `--step N --body` prints a body ready to replay. `--step N --post <server>` (with `WA_TOKEN`) re-runs it and shows the stored result next to the new one. The replay cid ends in `r`, so it is not buffered again.

Tests: `tests/test_feedback_cases.py` (capture → store → admin, masking, consent off/👍 deletes, second vote keeps capture, restart case, user isolation, size caps, collector with trace off, retention, replay script); extension `panel.test.ts` (box default on, untick) and `sw.test.ts` (page sent once; not on another site).

## Triage routine
Each week, list the 👎 votes, group them by reason, open the trace of each turn, and fix or file the cause. The same counts give a satisfaction rate for the report: 👍 / (👍 + 👎).

Related: [[trace-log]], [[extension-runtime]].

## Watching for 👎 (2026-11-23)
During a working session a monitor polls `GET /v1/admin/ext/feedback?rating=down` every 60 s, using the admin token on the server only. Each new 👎 not cast by a bench account becomes one event, and that turn is then diagnosed from its feedback case (`has_case`), falling back to `cid=<turn_id>*`. The monitor lives only while the session is open; round-the-clock alerting would need a server-side hook.
