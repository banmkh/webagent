---
type: concept
tags: [actions, adapters, execution, httpx, singleton]
updated: 2026-07-16
status: current
sources: ["src/copilot/actions.py"]
---

# Adapters — the execution layer

An adapter is the runtime that turns an `HTTPCall` into a real effect, behind the `ExecutionAdapter` Protocol (`src/copilot/actions.py`): an async `execute(call, bearer=None) -> {status_code, ok, body}`. The optional `bearer` is the caller's **verified user session token**, forwarded so the host API authenticates the call *as the user* — see [[wiki/concepts/host-actions/token-forwarding]].

- **`ApiExecutionAdapter(base_url)`** is the real one. It lazily creates and **reuses** a single `httpx.AsyncClient`, issues `request(method, base_url + path, json=body)` — attaching `Authorization: Bearer <bearer>` when one is supplied — parses the response as JSON (falling back to text, `None` if the body is empty), and returns `{status_code, ok: resp.is_success, body}`. Its `aclose` releases the client. The app owns this as a process-wide singleton via `init_shared_adapter` (`:330`), `close_shared_adapter` (`:336`), and `get_shared_adapter` (`:344`) — lifecycle managed in the [[wiki/architecture/http-api|app lifespan]].
- **`_UiAutomationStub`** (`src/copilot/actions.py:314`) raises `NotImplementedError` — a placeholder for a future UI-automation adapter.

`get_adapter(name)` (`src/copilot/actions.py:353`) resolves `"api"` to the shared singleton, `"ui_automation"` to the stub, and raises `ValueError` for anything else.

↩ Hub: [[wiki/concepts/actions-and-adapters]]
