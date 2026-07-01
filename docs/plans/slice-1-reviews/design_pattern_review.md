# Design Pattern Review

## Status
PASS

## Findings

- **[HIGH]** `src/copilot/nodes/execute.py:7` — `execute_node` imports `_ADAPTERS` (private symbol) directly from `actions.py` and branches on `adapter_name == "api"` at lines 25–28 to decide constructor arguments, leaking each adapter's constructor signature through the Protocol seam. Replace with a public factory function in `actions.py` (e.g., `get_adapter(name: str, base_url: str) -> ExecutionAdapter`) that hides the dispatch table and construction details; `execute_node` would call the factory and invoke `.execute(call)` only.

- **[MEDIUM]** `src/copilot/nodes/execute.py:30–34` vs `src/copilot/graph.py:201` — Two execution paths derive `HTTPCall` differently: `execute_node` reconstructs from the in-memory plan's stored `method/path/body`; `run_confirm` re-derives via `action.build(action_args, ctx)`. The plan names the re-derive pattern as the intended convention (security invariant §3). `execute_node` should also call `get_action(action_name).build(action_args, ctx)` for consistency, making the L1 and confirm paths structurally identical.

- **[LOW]** `src/copilot/config.py:20–22` — `Config.upstream_url()` is dead code; it returns `self.host_api_base_url` unchanged and is never called in production code. Remove to eliminate noise at the seam.

- **[LOW]** `src/copilot/graph.py:183,206` — `load_config()` is called twice inside `run_confirm` (once for `DevStubVerifier`, once for the adapter). A single call at the top of the function removes the redundancy.

- **[LOW]** `src/copilot/sensitivity.py:26–45` — `parse_level()` and `is_downgrade()` are defined and tested but never invoked in production code; the non-downgrade guarantee is enforced by ignoring LLM output entirely, not by calling these helpers. They are speculative generality until a caller exists; annotate with a `# used by: <future seam>` comment or defer until the calling site exists.

## Passing

- Graph/node routing is cleanly at the edge: `_after_classify` and `_after_guard` in `graph.py` carry all branching logic; no routing decisions are buried inside node bodies.
- `SensitivityLevel` is genuinely server-authoritative: `plan_node` and `run_confirm` read only from `action.sensitivity` (registry); the LLM output carries no level field.
- Node name `"build_plan"` correctly avoids collision with the `"plan"` state key; the comment in `graph.py:69` documents the reason.
- `PlanStore` Protocol seam is clean: `InMemoryPlanStore` is a complete drop-in; the asyncpg seam is a docstring note, not a half-impl.
- `_UiAutomationStub` is a proper deferred stub (raises `NotImplementedError`), not a partial implementation.
- `ActionBuildCtx` frozen dataclass correctly isolates server-sourced identifiers; `_validate_args` layered allow-list + IDOR-suffix check is well-structured defense-in-depth.
- `run_confirm` verifies L3 code before claiming the plan (fail without consuming), then atomically claims; the single-use invariant is correctly ordered.
- Module boundaries (`state`, `result`, `sensitivity`, `actions`, `guardrails`, `store`, `graph`, `nodes/*`) align with the plan and show appropriate single-responsibility discipline.

## Notes for follow-up

- `classify_node` bakes the action catalog into `_SYSTEM_PROMPT` at import time (`classify.py:54`). This is fine for a static catalog but will require a forced module reload or a runtime build call if the catalog becomes dynamic — worth documenting as a known constraint.
