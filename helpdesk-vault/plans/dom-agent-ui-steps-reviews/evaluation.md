# Evaluation

## Verdict
PASS (0 blocking gaps)

## Acceptance criteria
- ✅ Demo shop: L1 auto steps, L2 confirm with correct label — test_l1_click_returns_execute_descriptor, test_l2_returns_needs_confirmation_with_frozen_label; widget/demo-shop.html exists. Live browser run is MANUAL/DEFERRED (Revision item 3).
- ⏸ 5-field form in ≤2 LLM calls — needs live LLM; DEFERRED. Tooling exists and is tested (scripts/ui_bench.py, tests/test_ui_bench.py, 6 tests).
- ✅ Injection payload cannot change level or act outside request — test_injection_label_cannot_lower_level, test_injection_snapshot_llm_picks_delete_still_refused (QA map).
- ✅ element_id outside snapshot, password/card/CVC refused — test_unknown_target_refused, test_password_field_refused, widget "refuses sensitive".
- ✅ 8-step cap, no-snapshot unchanged — test_9_tool_results_422; classify prompt byte-identical without snapshot (test_ui_chat).
- ✅ Per-step token logging, schema unchanged — tests/test_llm_usage.py (10), ui_bench aggregation.
- ⏸ Guide fewer-steps comparison (numbers recorded) — live measurement DEFERRED; bench tooling exists.
- ✅ Guide tighten-only / L3 / forbidden / caps / prompt order — test_guide_cannot_lower_level, test_guide_L1_on_delete_ignored, test_ui_prompt_order; caps in tests/test_site_profile.py.
- ✅ Well-known fetch SSRF-safe, draft-only, site origin only — tests/test_ui_guide_admin.py; app.py:1202-1204 derives URL only from cfg.site_origin.
- ✅ Quality: I re-ran pytest: 763 passed, 7 skipped. Widget `npm test`: 18 files, 203 passed. QA reports tsc, build and docker builder green.
- ✅ Revision 1: dom-snapshot.ts and dom-actions.ts import only each other (dom-actions.ts:8). ui-agent.ts depends on `UiChatClient` (ui-agent.ts:10, :27) and imports no ApiClient.
- ✅ Revision 2: single seam `origin_allowed` (ui_agent.py:66-69); the other `origin` comparisons (ui_agent.py:350, 405, 407) compare element/href origins, not the site-origin decision. test_origin_allowed_single_seam exists (tests/test_ui_agent.py:142).
- ✅ Revision 3: `test_api_run_respects_call_budget` exists (tests/test_ui_bench.py:75).
- ✅ Security invariants (level non-downgrade, IDOR, re-derive on confirm, single-use claim, L3 lock): covered by QA-mapped tests and security_review PASS. No edits to actions.py, sensitivity.py, guardrails.py or store.py.

## Reviewer / QA roll-up
- Design pattern: PASS — 0 CRITICAL/HIGH. The chain.py -> ui_agent coupling MEDIUM is resolved: chain.py:27 now imports from copilot.textutil.
- Code review: PASS — 0 CRITICAL/HIGH. The widget normalizeLabel MEDIUM is resolved: dom-snapshot.ts:169-176 now normalizes tag/type/role/autocomplete.
- Security: PASS — 0 CRITICAL/HIGH/MEDIUM; 1 LOW (open shadow root, pre-existing).
- QA: PASS — no failures.

## Scope
- In-scope: ✅
- Out-of-scope edits: llm.py, chain.py, textutil.py, auto-core.ts, messages.tsx, reducer.ts, persistence.ts, embed.ts and similar. They are plausibly needed for tokens, the execute status and parity. I have no written Change Log justification to cite; the DOCUMENT step should record one. Demo guide is at widget/.well-known/copilot-guide.json rather than widget/demo-shop.guide.json (cosmetic).
- Project rules: helpdesk-vault/raw untouched; CLAUDE.md is 107 lines. Wiki, log, index, docs/host-ui-guide.md and README updates are not done yet because DOCUMENT has not run. This is a required follow-up, not an EVALUATE blocker.

## Blockers
None.

## Notes
- Loop cycle: 1 of 3. Live-LLM criteria are DEFERRED per Revision item 3; they need explicit user approval and a valid key.
- DOCUMENT must write the Change Log justification and the wiki sync (dom-agent.md, site-profile, guardrails, index, log, CLAUDE.md §1/§4, README, docs/host-ui-guide.md).
