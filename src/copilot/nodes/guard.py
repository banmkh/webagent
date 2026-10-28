"""Guard node: evaluates the plan's sensitivity and sets routing decision.

If plan_node already set a terminal status (needs_clarification/refused),
guard_node passes through without overriding it.
"""

from copilot import guardrails
from copilot.ui_agent import action_for
from copilot.result import STATUS_DONE, STATUS_NEEDS_CLARIFICATION, STATUS_NEEDS_CONFIRMATION, STATUS_NEEDS_VERIFICATION, STATUS_REFUSED
from copilot.state import CopilotState


def guard_node(state: CopilotState) -> CopilotState:
    """Evaluate action sensitivity; set status + guard_decision for routing."""
    # Pass through if plan_node already set a terminal status.
    existing_status = state.get("status", "")
    if existing_status in (STATUS_DONE, STATUS_NEEDS_CLARIFICATION, STATUS_REFUSED):
        return state

    plan = state.get("plan")
    if plan is None:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "no_plan"}

    action_name = plan.get("action_name", "")
    action = action_for(state, action_name)
    if action is None:
        return {**state, "status": STATUS_REFUSED, "refusal_code": "unknown_action"}

    decision = guardrails.evaluate(action)
    guard_decision: dict = {
        "route": decision.route,
        "prompt": decision.prompt,
        "consequences": decision.consequences,
        "verification_required": decision.verification_required,
    }

    if decision.route == "execute":
        return {**state, "guard_decision": guard_decision}

    if decision.route == "needs_confirmation":
        return {**state, "guard_decision": guard_decision, "status": STATUS_NEEDS_CONFIRMATION}

    # needs_verification (L3_CRITICAL)
    return {**state, "guard_decision": guard_decision, "status": STATUS_NEEDS_VERIFICATION}
