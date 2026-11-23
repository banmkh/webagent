---
type: ops
tags: [extension, feedback, observability, privacy]
updated: 2026-11-23
status: current
sources: ["src/copilot/ext_routes.py", "src/copilot/accounts.py", "src/copilot/db.py", "src/copilot/trace.py", "extension/src/panel-view.ts", "extension/src/service-worker.ts", "extension/src/protocol.ts"]
---

# User feedback (per answer)

**TL;DR** Every extension answer, and every stopped loop, has 👍 / 👎 under it. 👎 opens fixed reason chips plus an optional note of at most 300 characters. The vote is stored server-side in `ext_feedback` against the **turn id** `ext-<loopId>`. That id is the prefix of every step's correlation id, so a 👎 leads straight to the trace of that turn. It was added 2026-11-23 so that small defects are found from real use, not only by the developer testing.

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

## Never stored
Page text, the snapshot, fill values, the URL path or query. The note is the user's own words, masked.

## Triage routine
Each week, list the 👎 votes, group them by reason, open the trace of each turn, and fix or file the cause. The same counts give a satisfaction rate for the report: 👍 / (👍 + 👎).

Related: [[trace-log]], [[extension-runtime]].

## Watching for 👎 (2026-11-23)
During a working session a monitor polls `GET /v1/admin/ext/feedback?rating=down` every 60 s, using the admin token on the server only. Each new 👎 not cast by a bench account becomes one event, and that turn is then diagnosed through `cid=<turn_id>*`. The monitor lives only while the session is open; round-the-clock alerting would need a server-side hook.
