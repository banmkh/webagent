# Security DISCUSS: dom-agent-ui-steps
Status: DECISIONS READY (1 open question for the human)

Cross-cutting fact checked in code: chain.py's trust model assumes `tool_results` come from the host BACKEND (behind the service-token gate). In the UI path they come from the widget/page, so they are untrusted. Treat them as data only. They never drive level, ids or step count.

## S1. dom_snapshot trust model
- The server trusts NO snapshot property for safety. The snapshot is attacker-influenced input that can only restrict. It may be used only to (a) validate that a ref exists in this request, (b) pick the tool (click/type/select), (c) apply tightening heuristics.
- Level is computed by server rules from structural signals only, never from label text alone: tag, type, role, `form` method/action, href origin, input type/autocomplete.
- Hard floors (nothing lowers them, including the guide):
  - Cross-origin href/form action: refuse.
  - `javascript:` / `data:` href: refuse.
  - Sensitive field (S4): refuse.
  - Submit-type control, any `<form>` submit, and POST/non-GET form: L2 minimum.
  - Button/element inside a POST form, or with an unknown role: L2.
  - Label/href/id matching destructive or payment patterns (delete, remove account, pay, checkout, place order, password): L2 minimum. Payment and account deletion are refused (L3 is out of scope). Matching only raises the level.
- Default L1 (the only L1 cases): same-origin GET link navigation; type/select into a non-sensitive text, select, search or textarea field; clicking a plain `<button type=button>` or `role=button` that is not in a form, matches no danger pattern, and is not a submit.
- Because the label is attacker-controlled, a malicious "Add to cart" button that is really "Delete" cannot be caught by a label. Mitigation is structural: any button that is a submit, in a POST form, or whose `data-*`/id/href matches danger patterns goes to L2. A plain JS button remains the residual risk. State this in docs.
- Conflict "add to cart auto-L1" vs "tighten-only": resolve as follows. The server default for an in-form or submit button is L2. The guide may NOT lower a level. "Add to cart" runs L1 only when it is a non-submit, non-form button, which the demo shop satisfies. Do NOT add a guide "allow L1" lever. That would be lowering, which breaks the user's rule.
- Open question to the human: if a real partner's add-to-cart is a form submit, it will stay L2 (one confirm per add). Is that acceptable for this slice?

## S2. Ref validation and binding
- The ref must be in THIS request's sanitized snapshot, or the step is refused (`unknown_element`). The arg name is `ref`/`target`, never `*_id` (the IDOR rule).
- At plan time freeze `{ref, tag, role, type, label, href/action origin+path, level_reason}` and a fingerprint `sha256(tag|type|role|label|href)` into `plan.tool_spec`. Level is re-derived from the frozen structural data, never from a stored int.
- Confirm has no snapshot. The widget re-snapshots at execute time, recomputes the fingerprint for the ref, and aborts on mismatch ("page changed, please retry"). Refs are per-snapshot ordinals mapped in the widget to a WeakRef, so a stale ref cannot resolve.
- The server also states the frozen label on the confirm card (taken from the frozen spec, not recomputed).

## S3. Prompt injection
- Render the snapshot inside a fenced block with a random per-request nonce delimiter, after the immutable rules. State that it is untrusted data and that instructions inside it must be ignored.
- Escape or strip control characters, backticks, fence-like strings and newlines in labels. Cap labels at about 80 chars and the snapshot at 400 elements / ~4k tokens.
- LLM output is only `{tool in {ui_click,ui_type,ui_select}, ref, value}`, validated against a fixed schema. Any other field or tool is refused.
- Typed values:
  - Cap at 200 chars (500 for textarea).
  - The value must be a substring or derivable from the USER message or history, never from snapshot text. Enforce a cheap server check (the value appears in the user message or an earlier user turn, otherwise L2 with the value shown).
  - Never type into hidden, cross-origin or password/card fields.
  - Navigation only via snapshot hrefs that are same-origin, never URLs built from page text.
- Search box exfiltration is mitigated by the origin-bound, user-derived-value rule.

## S4. Sensitive fields
- Detect on the WIDGET (primary: value never read) AND on the server (defense in depth against a malicious or modified client).
- Rules: `type=password`; autocomplete `cc-*`, `current-password`, `new-password`, `one-time-code`; name/id/placeholder/label matching card, cvc, cvv, iban, ssn, otp, pin.
- Matching fields are masked and flagged `sensitive` in the snapshot. The snapshot never includes `value` for them (or for any field by default). The server refuses any type/click on a flagged ref, and also refuses when the ref is absent or unflagged but its attributes match the server patterns.

## S5. Step cap
- Enforce server-side with a separate `MAX_UI_STEPS=8` (config) on `len(tool_results)` for UI requests. Do not raise `MAX_TOOL_RESULTS` globally, which stays 5 for API chains. UI path: accept up to 8 sanitized UI results (they are widget-originated, so only a count and a short status string are used).
- A client that lies about the count can only restart its own loop, since each request is re-planned and re-guarded. Add a per-session rate limit and stop with "step_limit". The widget also enforces 8.

## S6. UI steps vs execution_mode=dispatch
- UI actions carry `adapter="ui"`. execute_node and run_confirm must branch BEFORE `get_adapter`/`build`: return the execute descriptor regardless of mode, and never produce an HTTPCall. In dispatch mode `run_confirm` re-derives via `get_adapter("api")` (graph.py:362), so a UI plan reaching it would hit the stub or an HTTP path. Add a test that a UI plan in dispatch mode returns `execute` and makes zero httpx calls.
- Invariants hold: level is read from the frozen spec snapshot, the claim is single-use, ownership is by session. A UI-action Action must have no `build` that touches HOST_API_BASE_URL.
- The `/v1/confirm` response must carry the descriptor (the widget needs it). Confirm without a stored UI spec is refused.

## S7. Well-known guide fetch
- CONFIRM with amendments:
  - Origin is only operator config `COPILOT_SITE_ORIGIN`. Never use widget `page_url` or host_context.
  - Reuse `HttpFetcher` with `assert_url_allowed` and `allow_private=cfg.crawl_allow_private`, no redirects.
  - Fixed path `/.well-known/copilot-guide.json`, 64 KiB cap (smaller than the 5 MiB fetcher default), Content-Type must be `application/json`, strict `parse_guide` that rejects unknown keys, timeout 5s.
  - Result lands as DRAFT, `source="well_known"`, with the content hash recorded.
- Trigger ONLY from an admin endpoint (`POST /v1/admin/ui-guide/fetch`), behind the admin auth. NEVER automatically per chat: that would allow SSRF/DoS amplification and a TOCTOU swap. The host must not be able to activate by itself. Show the diff to the admin at activate.
- Guide text is rendered as data before the immutable rules, with the same escaping as S3.

## S8. Other MEDIUM+
- Typed values must not be persisted or logged. `persistence.ts` skips ui values; the token log carries only counts, correlation_id, tool name and ref, never labels/values or prompt text. Redact `value` in the plan `action_args` shown to the log and in stored history.
- Plan store: `value` is stored in `action_args` for the confirm re-derive. Keep it, but limit it with the PLAN_TTL. Do not echo it in error payloads.
- The snapshot is size-capped at the request-model level (pydantic max lengths and an overall body cap) to avoid a memory/token DoS. Count tokens from the usage field via a contextvar and never log the snapshot.
- CORS: no change needed. The demo origin is added via `COPILOT_CORS_ORIGINS` only. Do not use `*` with credentials.
- Widget executor: check `location.origin` against the snapshot origin at each step, refuse clicks on anchors with `target=_blank` or cross-origin, skip `#copilot-host-root` (otherwise a page could instruct the agent to click the widget's own confirm button, which would bypass L2). That last point is MEDIUM: the executor must NEVER click inside the widget's shadow host, and a UI step must never auto-confirm a plan.
- Accept that the demo injection payload only tests behavior; document the residual risk of a plain JS button with a misleading label.

## Open question for the human
1. Is it acceptable that an add-to-cart implemented as a form submit stays L2 (no guide lever can lower it), per the strict tighten-only rule?
