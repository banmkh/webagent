# Security Review — dom-agent-ui-steps

## Status
PASS (WITH LOW FINDINGS). 0 CRITICAL / 0 HIGH / 0 MEDIUM. pytest 760 passed, widget npm test 200 passed.

## Findings
- **[LOW]** `src/copilot/chain.py:73` — widget `tool_results[].output.url` is only length-capped (300), not run through `normalize_label`; a hand-crafted client can put newlines/fence text into the prompt note (`tool_results_note`). Impact is self-inflicted (attacker = the caller; level/ids/steps are not influenced), but use `normalize_label(url, 300)` for parity with `outcome`.
- **[LOW]** `src/copilot/ui_agent.py` `_consequences_for` (ui_select) + `widget/src/persistence.ts` `redactUiTurn` — `plan.consequences` for `ui_select` embeds the chosen value and is not redacted before localStorage (action_args and ui.elements[].value are). Values are user-derived option names; redact/blank consequences for `plan.ui` turns.
- **[LOW]** `ui_agent.py` `count_ui_results` / `classify.py:164` — step cap counts only `ui_*` entries in client-supplied tool_results; a client can omit them to avoid the cap. Bounded by `max_length=8`, per-request re-plan and re-guard, so no level/scope gain; there is no per-session rate limit (S5 mentioned one). Accept or add a limiter.
- **[LOW]** `ui_agent.py` `_structural_click_level` — `ui_select` is always L1 even inside a POST form with an auto-submit `onchange`, and plain JS buttons stay L1 (documented residual risk, S1). Consider L2 for selects with `in_form` and non-GET method.
- **[LOW]** `app.py` well-known fetch — `assert_url_allowed` then httpx re-resolves (pre-existing crawler DNS-rebinding window); mitigated: URL from operator config only, admin-triggered, no redirects, 64 KiB cap, JSON content-type, draft-only. Activation response shows hashes only, so the admin should review guide text before activate (playbook/notes text reaches the system prompt).
- **[LOW]** `widget/src/auto-core.ts:68` — shadow root is `open`; hostile page JS could click the widget's Confirm. Pre-existing; executor never clicks inside widget root, and no UI step auto-confirms.

## Passing
- Level server-authoritative: bound `Action` is built from structure only (`evaluate_element`); labels/guide only raise or refuse; no path produces L3 or needs_verification (levels clamped to 1/2; payment/delete-account/password refused).
- IDOR/scope: LLM args are validated to exact key sets, refs must exist in this request's snapshot, no `*_id` args; `validate_ui_args` rechecks stored args against frozen refs.
- Confirm: `action_from_ui_snapshot` re-derives level (max of stored and rules re-run with CURRENT guide) before claim, fingerprint-checked; `run_confirm`/`execute_node` return `execute` before `get_adapter`, so zero HTTP in dispatch mode; `run_revise` refuses UI plans; single-use claim unchanged.
- Sensitive fields: widget never reads `.value` (the label also skips field text); server independently re-detects (type, autocomplete, tokens); client `value` key is dropped by the model.
- Prompt injection: single nonce-fenced system note, labels NFC/ctrl/backtick/`<<<`/`>>>`-stripped, `data_hint` not rendered, caps (400 elements, 64k total chars, 16k render); widget tool_results coerced to fixed shape, `source=widget` blocks `$result:` refs; typed values must come from user turns else L2.
- Origin: `origin_allowed` single seam, pinned required when not dev; R3 refuses cross-origin href/form action/target_blank/unsafe schemes; the executor rechecks origin, preimage, widget root, sensitivity and `formaction`.
- DoS: snapshot, options, fields (10), value length, tool_results (8), `max_ui_steps` clamped to [1, 8], and a lower `max_tokens` for UI steps.
- Logging: usage log counts and tool name only; the snapshot is request-only state, never persisted; CORS unchanged (explicit origins; X-Correlation-ID already allowed).
- Guide: strict key validation, reject-not-truncate caps, hash recomputed server-side, `L1` guide level has no effect (tighten-only); draft-only, activation re-validates.

## Out of scope / assumptions
- Live LLM behaviour, a malicious server/widget build, the pre-existing client-supplied X-Correlation-ID, and Markdown rendering in the widget. The client-reported origin is not a CORS/Origin-header check.
