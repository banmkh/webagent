---
type: ops
tags: [observability, logging, experiment, telemetry]
updated: 2026-11-20
status: current
sources: ["src/copilot/trace.py", "src/copilot/trace_http.py", "src/copilot/llm.py", "src/copilot/graph.py", "widget/src/telemetry.ts", "scripts/trace_view.py", "tests/test_trace.py"]
---

# Trace log — record everything during user testing

**TL;DR:** set `COPILOT_TRACE=full` and `COPILOT_TRACE_LOG=/path/trace.jsonl`. Every HTTP request, every agent step, every LLM call and (opt-in) every widget/extension UI event then becomes one JSON line sharing the request's `cid`. Read it with `scripts/trace_view.py` or `GET /v1/admin/traces`.

Off by default. With tracing off, the middleware passes requests straight through and nothing is written. The counts-only usage log ([[wiki/ops/configuration]]) is unaffected.

## Levels (`COPILOT_TRACE`)

| level | adds |
|---|---|
| `meta` | event kind, ids (`cid`, `seq`, session, user, path), timings, statuses, levels, token and cost counts. No free text. |
| `content` | user messages, answers, plans and args, retrieval hits (source/title/score), client event data |
| `full` | LLM prompts and completions, page snapshots, HTTP request/response bodies, retrieved chunk text |

> **Conflict flagged on purpose.** `llm.py` says "never log the messages array". `full` is the one deliberate, operator-chosen exception, for the experimental phase only. Tell testers their page content and messages are recorded, and use `content` or `meta` outside of tests.

**Never written at any level** (`trace.redact`, `trace.mask_text`):
- credential-like keys: `authorization`, `*_token`, `password`, `secret`, `code`, `verify_code`, cookies, the challenge header;
- secret-looking strings: `wa_pt_…` tokens, `sk-…` keys, JWTs, `Bearer …`, "mật khẩu là …" / "password: …" phrases, Luhn-valid card numbers.

Prices and order numbers are kept. Strings are capped at 200, 4000 or 20000 characters depending on level.

Trace lines go **only** to the trace file, and to stdout when `COPILOT_TRACE_STDOUT=true`. They never go to the Python app logger, so the "no content in app logs" tests hold at every level: the full suite also passes under `COPILOT_TRACE=full`.

**Feedback-case collector (2026-11-24).** `trace.case_start()` / `case_end()` set a per-request list. While it is set, each `event()` is also appended at FULL detail with secrets masked, regardless of the file level, and `enabled()` returns true. Only extension chat steps use it, and the result stays in memory unless the user votes 👎 with consent. See [[user-feedback#Feedback cases (2026-11-24)]].

## Events

| event | where | meta (examples) |
|---|---|---|
| `http.request` / `http.response` / `http.error` | `trace_http.TraceMiddleware` (outermost, pure ASGI, SSE untouched) | method, path, client IP, body size, `n_history`, `has_dom_snapshot`, `n_elements`; then status, latency, result `status`/`tool_name`/`refusal_code` |
| `node.<name>` | `trace.traced_node` wraps every LangGraph node (`graph.py`) | duration, what the node changed: category, action, sensitivity, refusal code, hits |
| `llm.call` | `llm.chat_completion`, one per attempt (retries included) | model, temperature, max_tokens, attempt, latency, prompt/completion tokens, billed `cost_usd`, `empty_completion`, error type/status |
| `chat.usage` | `observability.log_llm_usage` | per-request totals (same fields as the usage log) |
| `http.invalid_request` | validation handler | error locations and types |
| `client.<kind>` | `POST /v1/events` | `source` (widget / extension / bench), client timestamp, version, plus `data` at content level |

The middleware makes `X-Correlation-ID` authoritative: if the client sends none, one is injected into the request headers, so endpoint, nodes, LLM calls and response all share one `cid`. `seq` orders events within a request.

## Client events (widget)

`widget/src/telemetry.ts` is opt-in, enabled with `data-telemetry="on"` or `mountCopilot({telemetry:true})`. It batches events (up to 20, or every 2 s, plus a keepalive flush on `pagehide`) and posts them to `{apiBase}/v1/events` with the widget's service token. Failures are dropped silently.

Kinds:
- `widget_mounted`, `panel_open`, `panel_close`;
- `message_sent` (chars, not text);
- `result_shown` (status, tool, refusal), `error_shown`;
- `confirm_click`, `cancel_click`;
- `verify_submit` (code *length* only), `verify_failed`;
- `revise_submit` (field names only);
- `ui_step` (tool, ok, abort, outcome label, path);
- `user_login`, `user_logout`.

The extension (PR2) will use the same endpoint with `source="extension"`.

`/v1/events` validation: `kind` must match `^[a-z][a-z0-9_.]{0,47}$`; at most 50 events per batch and 4 KB of data per event. It needs the service token, like `/v1/chat`. It returns 204 even when tracing is off.

## Reading the trace

- `python scripts/trace_view.py trace.jsonl`: one line per request (path, session, message, final status, LLM calls, $, latency).
- `--cid <id>` gives the full timeline of one request; `--session <s>` gives one user's session; `--follow` tails the file.
- `GET /v1/admin/traces?cid=&session=&since=&kinds=node.,llm.&limit=` uses the admin token.

## Storage

- JSONL, rotated at `COPILOT_TRACE_MAX_MB` (default 50) into `.1` … `.4`.
- On AWS the file lives on the copilot volume ([[plans/page-aware-planner-aws]] PR-D).

Related: [[wiki/ops/configuration]], [[wiki/ops/testing]], [[wiki/security/guardrails]].

**Turn lookup (2026-11-23):** `cid=ext-<loopId>*` (trailing `*`) returns every step of one extension turn — used from [[user-feedback]].
