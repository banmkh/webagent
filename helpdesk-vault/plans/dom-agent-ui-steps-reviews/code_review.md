# Code Review

## Status
PASS (0 CRITICAL, 0 HIGH)

## Findings
- **[MEDIUM]** `widget/src/dom-snapshot.ts:169-176` — `describe()` sends `tag`, `type`, `role`, `autocomplete` with a plain `.slice()` (UTF-16 units, no normalization). The server runs `normalize_label` on them (`ui_agent.py:202-209`), and the preimage `tag|type|role|label|href` includes `tag`, `type` and `role`. A page role such as `role="button "` or one containing a control char or backtick gives the widget a different live preimage from the plan.ui preimage the server froze. A confirmed step then aborts with `page_changed`. The failure is safe, but it is a real parity gap. Fix: wrap those four fields in `normalizeLabel(..., 32|64)` in `describe()`. Add a fixture case for a role with trailing whitespace.
- **[LOW]** `src/copilot/ui_agent.py:667-669` — dead code. For `ui_click`, `value` is already `None` in `view_elements`, so the loop that sets it to `None` does nothing. Delete it.
- **[LOW]** `widget/src/dom-actions.ts:156-158` — the server resolves a select value to the normalized option value (`_resolve_option`, capped at 80 code points and whitespace-collapsed). The widget matches `o.value === args.value` against the raw option value. An option whose value has padding or is over 80 chars is "option missing" on the widget. The failure is safe and rare. Fix: also compare `normalizeLabel(o.value, 80)`.
- **[LOW]** `widget/src/dom-snapshot.ts:187` — `disabled` reads only `el.disabled`, so inputs inside `<fieldset disabled>` are reported enabled. Use `el.matches(':disabled')`. The browser ignores the click anyway, so this is cosmetic.
- **[LOW]** `src/copilot/llm.py:200-203` — `_record` runs only on a successful completion. Retried or failed attempts are not counted. The bench's `--max-llm-calls` budget therefore under-counts real calls. Document it or record per attempt.
- **[LOW]** `src/copilot/observability.py:238-240` — the usage-file append is blocking I/O inside the async request path. Acceptable behind an opt-in env var. Note it.
- **[LOW]** `src/copilot/config.py:95` and `src/copilot/ui_agent.py:46` — `_ORIGIN_RE` is defined twice, and only the config one is IGNORECASE. Reuse a single definition.

## Passing
- Label normalization matches step by step (NFC, ctrl→space, backtick and fence removal, the same whitespace class, code-point cap, trailing trim). The 18-case fixture is loaded by both pytest and vitest.
- Fingerprint/preimage `tag|type|role|label|href` is built the same way on both sides. `href` is `_clean_url` / `cleanUrl` with a 512 code-point cap.
- Refusal codes, the step cap (classify returns `done` without an LLM call, the 422 above 8 results, the widget cap of 8) and the `sanitize_tool_results` widget coercion plus `$result` block all follow §2.5, §2.8 and §2.4.
- Levels only go up. The guide, labels and S3 all go through `raise_to`/`max`, and the confirm re-derive uses `max(stored, recomputed)` before the claim. A frozen `ui` spec wins over request `tools`.
- Every §6 test name exists, including the widget "stops at 8 steps" and "password and cc-number flagged sensitive" tests. A grep confirms this.
- The widget modules are framework-free and take the roots through options. The `origin_allowed` seam is used by `parse_snapshot` only.
- `execute_node` and `run_confirm` never touch HTTP for `adapter=="ui"`, and `/v1/revise` refuses UI plans.

## Notes for follow-up
- Server tokenizer (`casefold`) and widget (`toLowerCase`) differ on edge characters such as ß. The server is authoritative for refusals, so this is harmless.
- I did not run the suites. The caller reported both green.
