# QA Report

## Status
PASS

## Suites run
- Backend full: `PYTHONPATH=src pytest -q` — 763 passed / 0 failed / 7 skipped (4.7s)
- Regression focus (parity, ui_chat pinned hashes, no_bearer_logging, ui_agent, ui_guide_admin, ui_bench, llm_usage) — 161 passed / 0 failed. Also covered in full run: test_chain, test_revise, test_capabilities, test_history*.
- Widget `npm test` — 18 files, 203 passed / 0 failed
- `npx tsc -b` — clean (exit 0)
- `npm run build` — both bundles built (widget lib 144 kB, embed iife 112 kB)
- `docker build --target builder .` — succeeded (builder-stage pytest = CI gate green)

## Failures
None. 7 skips pre-existing (one block of 7 in the mid-suite; not in new UI tests).

## Acceptance criteria -> coverage
- Flag off / no snapshot = old behavior, byte-identical prompt: test_site_prompt_parity, test_ui_chat (classify_prompt_byte_identical_without_snapshot, flag_off_*, ui_tool_without_snapshot_unknown_action), test_non_ui_action_unaffected_by_snapshot.
- L1 steps auto, L2 stops with correct label: test_l1_click_returns_execute_descriptor, test_l2_returns_needs_confirmation_with_frozen_label, test_confirm_l2_ui_*, widget ui-agent "needs_confirmation sets pendingPlan".
- element_id outside snapshot refused: test_unknown_target_refused, validate_ui_args_pins_targets, widget "rejects unknown targets".
- password/card/CVC refused, never read: test_password_field_refused, cc_autocomplete, cvv, flagged_sensitive; widget "masks/no value", "refuses sensitive".
- Injection cannot change level / act outside request: test_injection_label_cannot_lower_level, test_injection_snapshot_llm_picks_delete_still_refused.
- 8-step cap: test_8_ui_results..., test_9_tool_results_422, widget "stops at 8 steps".
- L3 never for UI: test_no_ui_plan_reaches_L3 (x2), delete/pay/change-password refused.
- Guide tighten-only, forbidden, caps, order: test_guide_cannot_lower_level, test_guide_L1_on_delete_ignored, test_guide_L3_*, test_guide_forbidden_paths_*, test_ui_prompt_order, test_guide_rendered_before_rules_order; caps in test_site_profile.
- Well-known fetch SSRF-safe, draft-only, site origin only: test_ui_guide_admin (fetch_* x10, fetch_never_on_chat, activate_*).
- Token logging per step: test_llm_usage (10), test_ui_bench (6), test_ui_max_tokens_512; schema unchanged.
- Security invariants (single-use claim, cross-session, guide-now-forbids on confirm, revise refused): test_confirm_twice_plan_not_pending, confirm_other_session, confirm_refused_when_guide_now_forbids, revise_ui_plan_refused.
- Widget: snapshot hidden drop/cap 400/mask, click/type/select, origin check, execute handling: dom-snapshot, dom-actions, ui-agent tests all present.
- Logging hygiene: test_snapshot_never_logged, test_no_bearer_logging pass.

## Coverage gaps observed (expected manual / not automated)
- "Add blue shirt to cart" end-to-end on demo shop with a live LLM; no real-browser run of widget/demo-shop.html (jsdom only).
- "5-field form in <=2 LLM calls" -- only bounded structurally (fill batch up to 10 fields, tested); actual call count needs live LLM.
- "With guide, place order takes fewer LLM steps" (numbers C/D/E, guide vs no-guide) needs live LLM; scripts/ui_bench.py only unit-tested.
- Real injection payload against a live model (only mocked-LLM pick tested).
- Real /.well-known fetch from a live host (fetcher mocked).

## Notes
- No flakes; no code modified. No network/LLM calls made.
