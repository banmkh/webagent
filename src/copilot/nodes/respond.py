"""Respond node: assembles the final AgentResult from state."""

from copilot.result import (
    STATUS_ANSWERED,
    STATUS_BLOCKED,
    STATUS_DONE,
    STATUS_EXECUTE,
    STATUS_EXECUTED,
    STATUS_NEEDS_CLARIFICATION,
    STATUS_NEEDS_CONFIRMATION,
    STATUS_NEEDS_VERIFICATION,
    STATUS_REFUSED,
    STATUS_REREAD,
    AgentResult,
    ExecutionResult,
    StepResult,
)
from copilot.i18n import localize
from copilot.state import CopilotState


def _editable_args_for(action_name: str | None, tools: dict | None = None) -> list[dict]:
    """Declared arg specs for the confirm-card edit UI ([] if unknown)."""
    from copilot.actions import editable_arg_specs, lookup_action

    action = lookup_action(action_name or "", tools)
    return editable_arg_specs(action) if action is not None else []


def _build_exec_result(result_dict: dict | None) -> ExecutionResult | None:
    if result_dict is None:
        return None
    steps = [
        StepResult(
            action=s.get("action", ""),
            status_code=s.get("status_code", 0),
            ok=s.get("ok", False),
            result=s.get("result"),
            error=s.get("error", ""),
        )
        for s in result_dict.get("steps", [])
    ]
    return ExecutionResult(steps=steps)


def respond_node(state: CopilotState) -> CopilotState:
    """Assemble the final AgentResult and store it as agent_result_dict."""
    status = state.get("status", STATUS_REFUSED)
    if status in (STATUS_ANSWERED, STATUS_DONE) and state.get("answer"):
        # Fixed server replies follow the user's language (LLM-written text passes through).
        state = {**state, "answer": localize(state["answer"], state.get("message", ""))}
    if status == STATUS_NEEDS_CLARIFICATION and state.get("question"):
        state = {**state, "question": localize(state["question"], state.get("message", ""))}

    if status == STATUS_REREAD:
        result = AgentResult(status=STATUS_REREAD, read_query=state.get("read_query", ""), found=state.get("ui_found", ""))
    elif status == STATUS_ANSWERED:
        result = AgentResult(
            status=STATUS_ANSWERED,
            answer=state.get("answer", ""),
            citations=state.get("citations"),
        )

    elif status == STATUS_NEEDS_CLARIFICATION:
        result = AgentResult(
            status=STATUS_NEEDS_CLARIFICATION,
            question=state.get("question", ""),
        )

    elif status == STATUS_NEEDS_CONFIRMATION:
        plan = state.get("plan", {})
        client_plan: dict = {
            "action_name": plan.get("action_name"),
            "action_args": plan.get("action_args"),
            "sensitivity": plan.get("sensitivity"),
            "editable_args": _editable_args_for(plan.get("action_name"), state.get("tools")),
        }
        if plan.get("ui"):
            client_plan["ui"] = plan["ui"]
            client_plan["editable_args"] = []
        result = AgentResult(
            status=STATUS_NEEDS_CONFIRMATION, plan=client_plan, chain=bool(state.get("chain")),
            explore=bool(state.get("ui_explore")), found=state.get("ui_found", "") if state.get("ui_explore") else "",
        )

    elif status == STATUS_NEEDS_VERIFICATION:
        plan = state.get("plan", {})
        client_plan = {
            "action_name": plan.get("action_name"),
            "action_args": plan.get("action_args"),
            "sensitivity": plan.get("sensitivity"),
            "consequences": plan.get("consequences", []),
            "verification_required": True,
            "editable_args": _editable_args_for(plan.get("action_name"), state.get("tools")),
        }
        if plan.get("ui"):
            # An L3 page step (confirmed with the fixed UI code): the client shows the frozen step.
            client_plan["ui"] = plan["ui"]
            client_plan["editable_args"] = []
        result = AgentResult(
            status=STATUS_NEEDS_VERIFICATION, plan=client_plan, chain=bool(state.get("chain"))
        )

    elif status == STATUS_EXECUTED:
        result = AgentResult(
            status=STATUS_EXECUTED,
            # Optional narration from execute_node (presentation-only; "" when disabled/failed).
            answer=state.get("answer", ""),
            result=_build_exec_result(state.get("result")),
        )

    elif status == STATUS_EXECUTE:
        # host_delegated descriptor: plan_id is stamped at the app seam after the
        # plan row is persisted (the graph has no store access by design).
        result = AgentResult(
            status=STATUS_EXECUTE,
            tool_name=state.get("tool_name", ""),
            tool_args=state.get("tool_args") or {},
            chain=bool(state.get("chain")),
            explore=bool(state.get("ui_explore")),
            found=state.get("ui_found", "") if state.get("ui_explore") else "",
        )

    elif status == STATUS_DONE:
        # Slice B: the host's executed tools fulfilled the request; narration only.
        result = AgentResult(status=STATUS_DONE, answer=state.get("answer", ""))

    elif status == STATUS_REFUSED:
        result = AgentResult(
            status=STATUS_REFUSED,
            refusal_code=state.get("refusal_code", ""),
        )

    elif status == STATUS_BLOCKED:
        result = AgentResult(
            status=STATUS_BLOCKED,
            refusal_code=state.get("refusal_code", ""),
        )

    else:
        result = AgentResult(status=STATUS_REFUSED, refusal_code="internal_error")

    return {**state, "agent_result_dict": result.to_dict()}
