"""Execute node: dispatches an L1-AUTONOMOUS plan.

Re-derives the HTTPCall at dispatch time from (action_name, action_args) via
get_action().build() — never uses stored method/path/body from the plan dict.
Uses get_adapter() factory so call sites are decoupled from adapter constructors.
"""

from copilot.action_manifest import resolve_action_args
from copilot.actions import ActionBuildCtx, ActionError, get_adapter
from copilot.config import load_config
from copilot.narrate import narrate_result
from copilot.result import STATUS_EXECUTE, STATUS_EXECUTED, STATUS_REFUSED, error_summary
from copilot.state import CopilotState
from copilot.ui_agent import action_for, validate_ui_args


async def execute_node(state: CopilotState) -> CopilotState:
    """Re-derive HTTPCall from registry and execute via the registered adapter."""
    plan = state.get("plan")
    if not plan:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "no_plan"}

    action_name = plan.get("action_name", "")
    action_args = plan.get("action_args", {})
    host_context = state.get("host_context", {})

    action = action_for(state, action_name)
    if action is None:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "unknown_action"}

    # Identifiers from host_context (server-authoritative), not from plan args.
    ctx = ActionBuildCtx(
        session_ref=host_context.get("session_ref", ""),
        user_ref=host_context.get("user_ref", ""),
    )

    # DOM-agent step: the WIDGET performs it in the user's own page. Never an HTTP call, in any
    # execution mode — get_adapter("ui") is deliberately unreachable.
    if action.adapter == "ui":
        try:
            validate_ui_args(action, action_args)
        except ActionError:
            return {**state, "status": STATUS_REFUSED, "refusal_code": "action_build_error"}
        return {**state, "status": STATUS_EXECUTE, "tool_name": action_name, "tool_args": dict(action_args)}

    # host_delegated (ADR-0005 Option A): the copilot dispatches NOTHING. Validate
    # the args through the same build path (allow-list + IDOR rejection), discard
    # the HTTPCall, and hand the descriptor to the host backend, which executes the
    # tool in-process. resolve blocks are skipped — the host's tool functions own
    # id resolution, and resolving here would require an HTTP call to the host.
    if load_config().execution_mode == "host_delegated":
        try:
            action.build(action_args, ctx)
        except ActionError:
            return {**state, "status": STATUS_REFUSED, "refusal_code": "action_build_error"}
        return {
            **state,
            "status": STATUS_EXECUTE,
            "tool_name": action_name,
            "tool_args": dict(action_args),
        }

    adapter_name = plan.get("adapter", "api")
    try:
        adapter = get_adapter(adapter_name)
    except ValueError:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "unknown_adapter"}

    # Forward the verified user JWT so the host API authenticates the call as the
    # user (empty → anonymous, e.g. dev-open mode). Read from the ephemeral state
    # key, never from host_context.
    bearer = state.get("auth_bearer") or None

    # Server-side resolve (e.g. game title → id) before building the call, using
    # the same forwarded token so the lookup sees only what the user may see.
    try:
        action_args = await resolve_action_args(action, action_args, ctx, adapter, bearer)
    except ActionError:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "resolve_failed"}

    # Re-derive the HTTPCall — same code path as run_confirm; stored values ignored.
    try:
        call = action.build(action_args, ctx)
    except ActionError:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "action_build_error"}

    try:
        exec_dict = await adapter.execute(call, bearer=bearer)
        ok = exec_dict.get("ok", False)
        err = "" if ok else error_summary(exec_dict.get("body"))
        result_dict = {
            "steps": [
                {
                    "action": action_name,
                    "status_code": exec_dict.get("status_code", 0),
                    "ok": ok,
                    **({"error": err} if err else {}),
                    **({"result": exec_dict["body"]} if exec_dict.get("body") is not None else {}),
                }
            ]
        }
        # Optional presentation-only narration (fail-open; see narrate.py guardrails).
        cfg = load_config()
        answer = ""
        if cfg.narrate_results and ok and exec_dict.get("body") is not None:
            answer = await narrate_result(
                action_name,
                action_args,
                exec_dict["body"],
                user_message=state.get("message", ""),
                max_tokens=cfg.narrate_max_tokens,
            )
        return {**state, "status": STATUS_EXECUTED, "result": result_dict, "answer": answer}
    except NotImplementedError:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "adapter_not_implemented"}
    except Exception:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "execution_failed"}
