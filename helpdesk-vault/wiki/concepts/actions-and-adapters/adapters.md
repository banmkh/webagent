---
type: concept
tags: [actions, adapters, execution, httpx, singleton, host-delegated]
updated: 2026-08-19
status: current
sources: ["src/copilot/actions.py", "src/copilot/config.py", "src/copilot/nodes/execute.py", "src/copilot/graph.py"]
---

# Adapters — the execution layer

An adapter is the runtime that turns an `HTTPCall` into a real effect, behind the `ExecutionAdapter` Protocol (`src/copilot/actions.py`): an async `execute(call, bearer=None) -> {status_code, ok, body}`. The optional `bearer` is the caller's **verified user session token**, forwarded so the host API authenticates the call *as the user* — see [[wiki/concepts/host-actions/token-forwarding]].

- **`ApiExecutionAdapter(base_url)`** is the real one. It lazily creates and **reuses** a single `httpx.AsyncClient`, issues `request(method, base_url + path, json=body)` — attaching `Authorization: Bearer <bearer>` when one is supplied — parses the response as JSON (falling back to text, `None` if the body is empty), and returns `{status_code, ok: resp.is_success, body}`. Its `aclose` releases the client. The app owns this as a process-wide singleton via `init_shared_adapter` (`:330`), `close_shared_adapter` (`:336`), and `get_shared_adapter` (`:344`) — lifecycle managed in the [[wiki/architecture/http-api|app lifespan]].
- **`_UiAutomationStub`** (`src/copilot/actions.py:314`) raises `NotImplementedError` — a placeholder for a future UI-automation adapter.

- **`adapter="ui"`** (2026-10-29) is **widget-executed** and is *not* the `_UiAutomationStub`: `execute_node`/`run_confirm` return the `execute` descriptor for `ui_*` actions before `get_adapter`, so no server HTTP happens in any mode (`get_adapter("ui")` is deliberately unreachable). The server-side `ui_automation` adapter stays a deferred stub. See [[wiki/concepts/dom-agent]].

`get_adapter(name)` (`src/copilot/actions.py:353`) resolves `"api"` to the shared singleton, `"ui_automation"` to the stub, and raises `ValueError` for anything else.

## host_delegated mode (2026-08-19, ADR-0005 Option A) — no adapter at all

The plan-only planner mode is deliberately **not** an `ExecutionAdapter`: the adapter
Protocol receives an `HTTPCall`, but the host needs the validated `(tool_name, args)`
pair — which the `HTTPCall` type intentionally doesn't carry. So the seam is an
**execution-mode branch before dispatch**, keyed off `Config.execution_mode`
(`COPILOT_EXECUTION_MODE`, `"dispatch"` default | `"host_delegated"`):

- `execute_node` (L1) and `run_confirm` (L2/L3, after ownership / level
  non-downgrade / role gate / L3 second factor / atomic single-use claim) still
  run `action.build(args, ctx)` so the allow-list + IDOR validation applies, then
  **discard the `HTTPCall`** and return `{"status":"execute", "tool_name", "args",
  "plan_id"}` (`STATUS_EXECUTE`). The host backend executes the tool in-process
  under the user's own session; the copilot dispatches nothing and forwards no
  bearer. `resolve` blocks are skipped — the host's tool functions own id resolution.
- L1 descriptors get their `plan_id` from the app seam, which persists an
  **already-claimed** plan row (audit correlation; inert for `/v1/confirm`).
- Identity in this mode: the caller is the host backend behind
  `COPILOT_SERVICE_TOKEN`, so `host_context.user_ref`/`roles` are trusted verbatim
  and user JWTs ([[wiki/concepts/host-actions/token-forwarding]]) are retired.
  `validate_config` fails fast if `host_delegated` runs in production without a
  service token. Tests: `tests/test_host_delegated.py`.

↩ Hub: [[wiki/concepts/actions-and-adapters]]
