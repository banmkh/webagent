# Design Review (DISCUSS) - open-web-extension plan

Status: complete. Verdict: APPROVE WITH REQUIRED CHANGES (6 required).
Reviewed: plan + scope contract, app.py (auth :64-100, identity blocks :55-150, :545-690), ui_agent.py (790 lines), graph.py topology, nodes/retrieve.py, knowledge/retriever.py, widget dom modules and tsconfig/vite config, scripts/ui_bench.py.
Layering check: no write into helpdesk-vault/raw/, no raw->wiki reference, wiki does not reference .claude/. The one nuance is that B4 edits `helpdesk-vault/contracts/streaming-v1.md`, which CLAUDE.md §9 classes as source layer. That is acceptable only because it is an explicit, additive contract change; say so in the PR.

## 1. REQUIRED changes

**R1. Plan §0 row A1 (and §2.4, §2.8): the "one trigger" claim is false as written.**
- `origin_policy_for` (§2.4) returns `pinned(require_pin=True)` for NON-personal callers when `extension_enabled` and prod. The §2.8 carve-out also changes `validate_config` on the flag alone. So `extension_enabled` is a second trigger that changes embedded behaviour with no token present.
- Replace the A1 text with: "Two triggers, both default off. (1) `COPILOT_EXTENSION_ENABLED` changes config validation and makes non-personal callers fail closed without a pin (`require_pin`). (2) A valid `wa_pt_` token selects the extension Principal and policy. With the flag off, nothing changes (byte-identical)."
- Add to §4 item 1 a parity test for the flag-ON, no-token path: embedded prompt hashes unchanged, and an unpinned snapshot is refused only in prod.

**R2. Plan §2.2, B1 step 4, §6 change log: `Principal`, `resolve_principal`, `_personal_identity`, the `ext:` spoof guard and the 3 admin routes must NOT be added inline to app.py.**
- app.py is already 1307 lines and has three duplicated identity blocks, to which the plan adds a fourth branch each. B1, B2 and B3 all edit it.
- Edit: new `src/copilot/principal.py` holds the `Principal` dataclass, `resolve_principal`, `personal_identity(p, req) -> Identity` and `reject_ext_session_ref`. A new `src/copilot/extension_admin.py` holds an `APIRouter` with the 3 token routes, mounted with one `include_router` line before :1259.
- The new modules must not import from `app` (cycle). Pass in `verify_service_token`, or move `_AuthError` and `verify_service_token` into `auth.py`.
- `Identity` is a frozen dataclass: `user_ref, session_ref, roles, bearer, authenticated, tools_allowed, policy`. It replaces the "local `session_ref` variable at :630/:645/:651/:677/:682" patch.
- Make `Principal.kind` a `Literal["service","open","personal"]`. `origin_policy_for` takes the `Principal`, not a bare string (primitive obsession).
- Effect: app.py gains about 3 touch points instead of about 15.

**R3. Plan B2 step 1 and §2.1/§2.4: ui_agent.py (790 lines, already flagged) must not absorb about 300 more lines.**
- Edit: new `src/copilot/ui_origin.py` with `OriginPolicy`, `SENSITIVE_HOST_RULES`, `origin_policy_for`, `UiOriginDenied`, `origin_allowed(origin, cfg, policy=None)`, `guide_for`. ui_agent.py re-exports `origin_allowed` so the "ONLY origin seam" docstring and existing imports stay valid.
- New `src/copilot/ui_page_model.py` holds the v2 models (`DomRegionModel`, `DomSectionModel`), the v2 branch of parse, and the v2 renderer. ui_agent.py keeps level rules, binding and the v1 path.
- `parse_snapshot` and `render_snapshot_note` delegate in one line each when `v == 2` and the policy is extension. v1 stays byte-identical by construction.

**R4. Plan "Ordering" and B1/B2: restructure the batches. Two problems.**
- (a) Intermediate-state hole. After B1 a personal token resolves, but `origin_policy_for` only arrives in B2. A personal principal with `policy=None` falls to the legacy "unpinned = any origin" rule.
  - Edit: move `OriginPolicy`, `origin_policy_for`, the denylist, `guide_for`, the confirm origin check and `UiOriginDenied` into B1, or at minimum have `resolve_principal` fail closed. State the invariant: "`origin_policy_for('personal')` never returns None; with no policy implemented a personal principal is refused."
- (b) B2 is too large and mixes unlike risk.
  - Split it into B2a (policy, denylist, guide scoping, confirm re-derive), B2b (Page Model v2 parse and render, challenge refusal) and B2c (`origin_change` R3 relaxation).
  - B2c is the only relaxation of a §3 level rule (A5). Give it its own batch, commit and test list so security review can target it. It depends on B2a only.

**R5. Plan §2.6, B3 steps 2-3, §2.6 "Critic": page Q&A must not be two inline branches plus a sentinel.**
- A `Retriever` implementation is the wrong seam. `Retriever` (knowledge/retriever.py:6) wraps a persistent `KnowledgeStore` with a similarity threshold returning `(Chunk, score)`. Page text is per-request, ephemeral and unindexed, so it has no score.
- The "score 0.0 means critic runs" sentinel overloads `rag_results` and silently couples evaluate.py to a fake score. Replace it:
  - new `src/copilot/nodes/page_qa.py` with `page_retrieve(state)`, `build_page_messages(...)` and `page_citations(...)`;
  - retrieve.py and generate.py each gain a one-line delegation guarded by one explicit field, `state["context_kind"] == "page"`. Keep the retrieve→generate→evaluate→manager topology, because the repair loop reuses generate;
  - evaluate reads `context_kind` explicitly, not a score. Drop the 0.0 convention from §2.6 and B3;
  - remove `test_page_score_*` and add `test_critic_runs_for_page_context_when_eval_enabled`.

**R6. Plan B4 "Docs and wiki (after all batches)": conflicts with CLAUDE.md §9 and with any PR slicing.**
- Edit: delete B4 as a terminal batch. Each PR carries its own wiki delta, with one `index.md` refresh and one `log.md` line per PR.
- CLAUDE.md §4/§5 edits land in the PR that makes them true. For example, "DOM grounding leaves the deferred list" lands with the page-model PR, and the personal-token auth rule lands with the auth PR.

## 2. RECOMMENDED changes

1. **A9/A10 are sound, with caveats.**
   - Not importing ui-agent.ts is correct, since the registry is not serialisable. But the step cap, tool_result shaping and outcome rules now live in two places. Add a shared contract fixture (tool_result JSON) asserted by both widget and extension tests.
   - A10: the "two Preact copies break hooks" rationale is weak, because separate Vite entries are separate bundles. Vanilla is still fine for size. Require a pure `render(panelState)` view function (unidirectional), and `textContent` only, never `innerHTML`, for any page-derived string (answers, citations, labels).
2. **Plan §1 vs E3: persistence is inconsistent.** The diagram says `chrome.storage.session` `loop:<tabId>`, but E3 persists only at CARD and PAUSE. Persist the minimal loop state (k, tool_results, history, loop.origin) after every step. The cost is trivial, and SW suspension mid-loop is the main MV3 failure mode.
3. **Sharing widget modules via tsconfig include (E1.3).** Acceptable for the prototype. Make it safe:
   - the extension tsconfig must `extends` strictness parity with widget/tsconfig.json (`strict`, `noUnused*`), otherwise the shared files get checked under looser rules;
   - add a check that dom-snapshot, dom-actions and types import nothing outside the include set;
   - the `deep` code now ships in the embedded widget bundle even when unused. Record the bundle size delta in the PR (widget has a size budget concern, `size.ts`/`demo-size.html`).
   - A small shared package (npm workspace with `dom-core`) is the right end state once a third consumer or a second divergence appears. Not now: the lockfile and Vite alias churn exceed the benefit.
4. **Loop as state machine.** `runLoop(state, deps)` is async imperative, not a pure reducer, despite §1 saying "pure". Say "ports and adapters" in §1. Keep a pure `nextAction(state, event)` function for the transitions if tests start needing sequencing mocks.
5. **Policy parameter threading.** `policy=None` is added to six signatures (`parse_snapshot`, `evaluate_element`, `bind_step`, `action_from_ui_snapshot`, `_plan_action`, `run_confirm`/`run_revise`). That is tolerable now. If a third policy field appears, bundle `(policy, guide)` into a `UiContext`.
6. **Per-request token verify hits Pg every call** with no cache. Fine for a prototype; list it in §6 risks.
7. **Admin routes behind a flag-404** are good. Prefer not registering the router at all when `extension_enabled=false`.
8. **E5 `demo-shop.html` dynamic widget injection** modifies a shared demo for one consumer. Prefer a separate `demo-shop-nowidget` entry or a query flag read by the existing embed snippet. Low risk.

## 3. Benchmark harness as a component

Today `scripts/ui_bench.py` is a stdlib script that aggregates usage-log lines by a correlation-id regex (`^(ui|api)-...`) and labels tasks C/D/E/P by first-seen order. Task identity inferred by order is fragile with 3 arms. The plan's one-line regex change (`ext`) is fine for THIS slice. Do not build the harness inside the feature PRs.

**Where:** a top-level `bench/` package (not `scripts/`), stdlib-only core. The core is independent of the product code (it reads logs and HTTP only). Arms are plugins.

**Interfaces:**
- **TaskRegistry:** `Task{id, site, prompt, arms, setup, oracle, max_steps}`, data-driven (JSON/YAML). The same `task_id` across arms is what makes "embedded vs extension vs api" comparable.
- **Arm (runner) protocol:** `run(task, run_ctx) -> RunRecord`. Implementations: `ApiArm` (today's api-run), `WidgetArm` and `ExtensionArm` (browser-driven, Playwright/CDP, loading the unpacked extension). The arm sets the correlation prefix `<arm>-<run_id>-s<k>` and writes the `task_id → run_id` mapping explicitly, never by first-seen order.
- **Oracle:** deterministic outcome check, separate from the agent: `(task, end_state) -> verdict{pass|fail|partial, evidence}`. Examples: demo-shop server cart state, DOM or URL predicate, answer contains X plus a cited section. For n=1 live runs the oracle may be a recorded human verdict, but it goes through the same field.
- **RunIsolation:** fresh browser profile, fresh token and `session_ref` per run, in-memory plan store reset, demo-shop state reset, pinned model and config hash, call budget enforced BEFORE the request (as api-run does).
- **Results schema** (JSONL, versioned): `schema_v, run_id, task_id, arm, model, config_hash, git_sha, started_at, verdict, oracle_evidence, steps, llm_calls, prompt_tokens, completion_tokens, latency_ms, refusals[], handoffs, no_effect_count`. Token and call counts are joined from `llm_usage` by correlation id. The table renderer reads only this schema.

For this slice: record results in this schema shape by hand/script (the §5 table), so the later harness is a drop-in.

## 4. Proposed PR slicing (base v3, each green and flag-off byte-identical)

0. **PR1 - backend identity and origin policy** (B0 pins, B1, R4a, B2a). Auth, token store, admin routes, `OriginPolicy`, denylist, guide scoping, confirm re-derive. No v2, no `origin_change`. This is the security-critical core and reviewable on its own. It ships dead behind `COPILOT_EXTENSION_ENABLED`.
1. **PR2 - extension shell and loop on v1 snapshots** (E1 `deep` and `allowCrossOriginTo` opt-ins as the first commit, E2, E3, E4, E5 fixtures, loop minus origin-change card). Depends on PR1. Delivers demo-shop C/P, the-internet dropdown/checkbox, same-origin navigation, sensitive-field handoff and no-effect handling. This is already a demonstrable research artifact. The widget opt-ins could be an even earlier micro-PR, since they only need the golden.
2. **PR3 - Page Model v2** (B2b + `page-model.ts`, challenge detection and refusal, PII masking). Server and client land together, tied by the `dom_snapshot_v2.json` fixture.
3. **PR4 - `origin_change`** (B2c + client pause and card). Isolated because it is the one rule relaxation. This gives security review a focused diff.
4. **PR5 - page-grounded Q&A** (B3 per R5 + panel citations). Depends on PR3.
5. **PR6 - bench harness and measurement** (the `bench/` package, §5 live run, results in the wiki, slide numbers).

Rationale: the user's 4-way split (backend / shell / Q&A / bench) bundles v2 and the R3 relaxation into the first backend PR. That is the largest and riskiest diff, and it would be the one reviewers skim. Separating policy (PR1) from v2 (PR3) and the relaxation (PR4) keeps each security-relevant change small. If fewer PRs are wanted, merge PR3 into PR2 and PR4 into PR3; do not merge PR4 into PR1.

Parallel-edit note: with R2 and R3 the shared-file conflict (app.py touched by B1-B3) mostly disappears. After PR1, PR2 (extension side) and PR3's server half do not touch the same files. The E-series is fully parallel with the B-series except for the contract fixture, which B0 already pins.
