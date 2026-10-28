# Design Pattern Review

## Status
PASS (0 CRITICAL, 0 HIGH)

## Findings
- **[MEDIUM]** `src/copilot/chain.py:27` — low-level `chain` module now imports `normalize_label` from the feature module `ui_agent` (and `ui_agent` is imported by graph, guard, execute, plan, classify, site_profile). A shared text-sanitising helper belongs in a neutral module (e.g. `jsonutil`/`textutil`) so core modules do not depend on an optional feature.
- **[MEDIUM]** `src/copilot/ui_agent.py:1-791` — one module holds snapshot pydantic models, danger/level evaluation, Action construction, prompt rendering and the state accessor `action_for`. Cohesion is acceptable today, but consider splitting into `ui_snapshot` / `ui_policy` / `ui_prompt` before it grows. The `origin_allowed` seam (line 65) is well isolated.
- **[MEDIUM]** `src/copilot/nodes/execute.py:37-45` and `src/copilot/graph.py:354-367` — the `adapter == "ui"` validate-then-hand-to-widget block is duplicated. It mirrors the existing host_delegated duplication, so it is consistent, but one helper such as `ui_agent.dispatch_result(...)` would stop the two copies drifting.
- **[LOW]** `src/copilot/graph.py:233-240` — `_plan_action` reaches into the global `site_profile()` to re-derive the level. This is correct (current guide) but it is a hidden global in graph; pass it in or keep it behind `ui_agent`.
- **[LOW]** `src/copilot/state.py:55` — `ui_action: Any` is a typed hole. `Action | None` would work under TYPE_CHECKING.
- **[LOW]** `widget/src/ui-agent.ts:8` — the shared module imports the widget-local `./types`. This is type-only, so it is erased at build, but it ties the extension-reuse goal to `types.ts`. Move the shared result types next to `dom-actions.ts`, or note the constraint.
- **[LOW]** `src/copilot/nodes/plan.py:40-66` — the UI branch builds its plan dict inline, parallel to the standard path. A small `_ui_plan()` helper would keep `plan_node` readable.

## Passing
- UI steps reuse classify→plan→guard→execute/respond and `run_confirm`. There is no second guard or confirm engine. The level comes from `evaluate_element`, is frozen into the plan as `kind: "ui"`, and is re-derived on confirm from the stored elements plus the current guide. The server-authoritative, non-downgrade invariant is preserved.
- `action_for` is one lookup seam used by guard and execute, so the nodes do not branch on UI themselves.
- `get_adapter("ui")` is deliberately unreachable. Execution is always widget-side.
- `sanitize_tool_results(widget=True)` plus the `source: "widget"` refusal in `resolve_result_refs` keeps untrusted widget data out of `$result:` chaining.
- Layering holds. Nothing writes to `helpdesk-vault/raw/`, and the vault does not reference `.claude/`.
- `dom-snapshot.ts` and `dom-actions.ts` depend only on DOM types and each other. The widget root arrives via an `exclude` parameter, and `ui-agent.ts` takes injected `deps`. This meets the framework-free design goal.
- The prompt change is gated: `ui is None` leaves the legacy prompt byte-for-byte unchanged.

## Notes for follow-up
- `app.py` grew about 200 lines (admin ui-guide endpoints, local imports inside handlers). Consider a router module.
