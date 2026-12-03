"""LangGraph StateGraph for the co-pilot agent.

Chat graph:  START → classify → {build_plan → guard → {execute → respond | respond}
                                 | retrieve → {generate → {evaluate → manager →
                                     {generate | respond} | respond} | respond}
                                 | respond}
Confirm entry: run_confirm (separate function, no checkpointer).

The generate/evaluate/manager cycle is built unconditionally (a single
process-wide compiled graph, see get_graph()); a runtime conditional edge
(_after_generate) reads load_config() at invoke time so EVAL_ENABLED/
EVAL_STRONG_SCORE changes (e.g. across tests) take effect without a rebuild.
The loop is bounded by manager_node incrementing eval_attempts in state, not
by LangGraph's recursion_limit.

Node names avoid collision with CopilotState keys:
  classify, build_plan, guard, execute, respond, retrieve, generate, evaluate, manager
  (verified: no state key with these names — rag_results/citations are the RAG state
  keys; eval/eval_attempts/eval_decision are the critic-loop state keys).
"""

from typing import Any

from langgraph.graph import END, START, StateGraph

from copilot import trace

from copilot.action_manifest import ManifestError, action_from_snapshot, resolve_action_args
from copilot.actions import (
    ActionBuildCtx,
    ActionError,
    editable_arg_specs,
    get_action,
    get_adapter,
)
from copilot.config import load_config
from copilot.guardrails import (
    UI_L3_CODE,
    ChallengeVerifier,
    DevStubVerifier,
    FixedCodeVerifier,
    VerificationError,
    enforce_verification,
)
from copilot.narrate import narrate_result
from copilot.nodes.answer_plan import answer_plan_node
from copilot.nodes.classify import classify_node
from copilot.nodes.evaluate import evaluate_node
from copilot.nodes.execute import execute_node
from copilot.nodes.generate import generate_node
from copilot.nodes.guard import guard_node
from copilot.nodes.manager import manager_node
from copilot.nodes.plan import plan_node
from copilot.nodes.respond import respond_node
from copilot.nodes.retrieve import retrieve_node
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
    AgentResult,
    ExecutionResult,
    StepResult,
    error_summary,
)
from copilot.sensitivity import SensitivityLevel
from copilot.site_profile import site_profile
from copilot.state import CopilotState
from copilot.store import PlanConflict, PlanNotFound
from copilot.ui_agent import UiRefusal, action_from_ui_snapshot, validate_ui_args
from copilot.ui_page_model import has_page_text
from copilot.ui_origin import guide_for, origin_allowed


def _after_classify(state: CopilotState) -> str:
    # "done" (slice B chaining) already set status/answer in classify → straight to respond.
    if state.get("ui_explore") and not state.get("category"):  # "done" that says the answer is missing
        return "classify"
    if state.get("category") == "action":
        return "build_plan"
    if state.get("category") == "question":
        # Page Model v2 text present (extension) → the answer planner; otherwise the KB path.
        return "plan_answer" if has_page_text(state.get("dom_snapshot")) else "retrieve"
    return "respond"


def _after_answer_plan(state: CopilotState) -> str:
    if state.get("category") == "action":  # ui_read: open one linked page, answer on the next turn
        return "build_plan"
    if state.get("ui_explore"):  # nothing to read here: ask for the step toward the answer
        return "classify"
    if state.get("status") in (STATUS_ANSWERED, "reread"):  # no evidence → abstain / re-read, 0 more calls
        return "respond"
    return "generate"


def _after_retrieve(state: CopilotState) -> str:
    # retrieve_node already set status=STATUS_ANSWERED (abstain) on empty/low-score results.
    if state.get("status") == STATUS_ANSWERED:
        return "respond"
    return "generate"


def _after_generate(state: CopilotState) -> str:
    if state.get("ui_explore"):  # this page did not (fully) answer: take a step toward the answer
        return "classify"
    if state.get("status") == "reread":  # the client reads the page again; nothing to evaluate
        return "respond"
    cfg = load_config()
    if not cfg.eval_enabled:
        return "respond"
    top = max((r.get("score", 0) for r in state.get("rag_results", [])), default=0)
    if top >= cfg.eval_strong_score:
        return "respond"
    return "evaluate"


def _after_manager(state: CopilotState) -> str:
    return "generate" if state.get("eval_decision") == "regenerate" else "respond"


def _after_build_plan(state: CopilotState) -> str:
    # A v2 loop stopped on a repeat/cycle answers from the current page (plan._ui_stop).
    if state.get("ui_page_answer"):
        return "plan_answer"
    # A v2 step that was a model mistake goes back to classify once, told what was wrong.
    if state.get("ui_retry"):
        return "classify"
    if state.get("status") == STATUS_ANSWERED:  # exploring found no safe step: the answer so far
        return "respond"
    return "guard"


def _after_guard(state: CopilotState) -> str:
    # Terminal status from plan_node (needs_clarification / refused) → respond
    existing_status = state.get("status", "")
    if existing_status in (STATUS_DONE, STATUS_NEEDS_CLARIFICATION, STATUS_REFUSED):
        return "respond"

    gd = state.get("guard_decision")
    if gd is None:
        return "respond"

    route = gd.get("route", "respond")
    return "execute" if route == "execute" else "respond"


def build_graph() -> Any:
    """Build and compile the co-pilot StateGraph."""
    g = StateGraph(CopilotState)

    g.add_node("classify", trace.traced_node("classify", classify_node))
    # Named "build_plan" (not "plan") to avoid collision with the "plan" state key.
    g.add_node("build_plan", trace.traced_node("build_plan", plan_node))
    g.add_node("guard", trace.traced_node("guard", guard_node))
    g.add_node("execute", trace.traced_node("execute", execute_node))
    g.add_node("respond", trace.traced_node("respond", respond_node))
    g.add_node("retrieve", trace.traced_node("retrieve", retrieve_node))
    # Node named "plan_answer": "answer_plan" is a state key (LangGraph forbids the clash).
    g.add_node("plan_answer", trace.traced_node("plan_answer", answer_plan_node))
    g.add_node("generate", trace.traced_node("generate", generate_node))
    g.add_node("evaluate", trace.traced_node("evaluate", evaluate_node))
    g.add_node("manager", trace.traced_node("manager", manager_node))

    g.add_edge(START, "classify")
    g.add_conditional_edges(
        "classify",
        _after_classify,
        {"build_plan": "build_plan", "retrieve": "retrieve", "plan_answer": "plan_answer", "respond": "respond",
         "classify": "classify"},
    )
    g.add_conditional_edges(
        "plan_answer",
        _after_answer_plan,
        {"build_plan": "build_plan", "generate": "generate", "respond": "respond", "classify": "classify"},
    )
    g.add_conditional_edges(
        "build_plan",
        _after_build_plan,
        {"guard": "guard", "plan_answer": "plan_answer", "classify": "classify", "respond": "respond"},
    )
    g.add_conditional_edges(
        "guard",
        _after_guard,
        {"execute": "execute", "respond": "respond"},
    )
    g.add_edge("execute", "respond")
    g.add_conditional_edges(
        "retrieve",
        _after_retrieve,
        {"generate": "generate", "respond": "respond"},
    )
    g.add_conditional_edges(
        "generate",
        _after_generate,
        {"evaluate": "evaluate", "respond": "respond", "classify": "classify"},
    )
    g.add_edge("evaluate", "manager")
    g.add_conditional_edges(
        "manager",
        _after_manager,
        {"generate": "generate", "respond": "respond"},
    )
    g.add_edge("respond", END)

    return g.compile()


_GRAPH: Any = None


def get_graph() -> Any:
    """Return the singleton compiled graph."""
    global _GRAPH
    if _GRAPH is None:
        _GRAPH = build_graph()
    return _GRAPH


async def run_chat(state: CopilotState) -> tuple[AgentResult, CopilotState]:
    """Run the chat graph. Returns (AgentResult, final_state).

    The caller receives final_state so it can persist the plan for L2/L3 paths
    without the graph needing to know about the store.
    """
    graph = get_graph()
    final_state: CopilotState = await graph.ainvoke(state)
    result_dict = final_state.get("agent_result_dict", {})
    result = _dict_to_agent_result(result_dict)
    return result, final_state


def _dict_to_agent_result(d: dict[str, Any]) -> AgentResult:
    exec_result: ExecutionResult | None = None
    if "result" in d and d["result"] is not None:
        steps = [
            StepResult(
                action=s.get("action", ""),
                status_code=s.get("status_code", 0),
                ok=s.get("ok", False),
                result=s.get("result"),
                error=s.get("error", ""),
            )
            for s in d["result"].get("steps", [])
        ]
        exec_result = ExecutionResult(steps=steps)

    return AgentResult(
        status=d.get("status", STATUS_REFUSED),
        answer=d.get("answer", ""),
        question=d.get("question", ""),
        plan=d.get("plan"),
        result=exec_result,
        refusal_code=d.get("refusal_code", ""),
        citations=d.get("citations"),
        tool_name=d.get("tool_name", ""),
        tool_args=d.get("args"),
        plan_id=d.get("plan_id", ""),
        chain=bool(d.get("chain", False)),
        read_query=d.get("query", "") if d.get("status") == "reread" else "",
        explore=bool(d.get("explore", False)),
        found=d.get("found", ""),
    )


def tools_specs_for(tools: "dict[str, Any] | None", name: str) -> "dict[str, Any] | None":
    """Raw host spec for `name` from a request-scoped catalog (Actions carry it as `.spec`)."""
    action = (tools or {}).get(name)
    return getattr(action, "spec", None) if action is not None else None


def _plan_action(plan_dict: dict[str, Any], tools: "dict[str, Any] | None", policy: Any = None):
    """Resolve the Action a stored plan executes with, honouring the host-scoped catalog.

    Returns (action, host_scoped, refusal_code). Order: a catalog sent WITH this request
    wins (fresh-context re-derive — an action missing from it means the user lost access);
    else the snapshot stored at plan time (what the user was shown); else the registry.
    """
    name = plan_dict.get("action_name", "")
    snapshot = plan_dict.get("tool_spec")
    # A frozen DOM-agent step wins over any catalog sent with this request (a host catalog can
    # never speak for a ui_* step): re-derive its level from the stored elements + CURRENT guide.
    if snapshot and snapshot.get("kind") == "ui":
        # Origin re-check BEFORE any claim: a site that became denied (or a pin that changed)
        # since the card was shown can no longer be acted on, even with a valid plan_id.
        origin = str(snapshot.get("origin", ""))
        cfg = load_config()
        if not (origin_allowed(origin, cfg) if policy is None else origin_allowed(origin, cfg, policy)):
            return None, True, "ui_origin_denied"
        try:
            return action_from_ui_snapshot(snapshot, guide_for(origin, policy, site_profile().ui_guide)), True, ""
        except UiRefusal as refusal:
            return None, True, refusal.code
    if tools is not None:
        action = tools.get(name)
        return action, True, ("role_not_permitted" if action is None else "")
    if snapshot:
        try:
            return action_from_snapshot(snapshot), True, ""
        except (ManifestError, KeyError):
            return None, True, "unknown_action"
    action = get_action(name)
    return action, False, ("unknown_action" if action is None else "")


async def run_confirm(
    plan_id: str,
    host_context: dict[str, str],
    code: str | None,
    store: Any,
    correlation_id: str,
    bearer: str | None = None,
    roles: "tuple[str, ...] | None" = None,
    tools: "dict[str, Any] | None" = None,
    policy: Any = None,
) -> AgentResult:
    """Confirm pipeline: verify → claim → re-derive call → execute.

    Separate entry (no checkpointer): the confirm request arrives on a fresh
    HTTP call whose host_context must be independently re-verified.

    Security invariants enforced here:
    1. L3 lock — enforce_verification BEFORE claiming; a failed verify does NOT
       consume the plan, allowing the user to retry with the correct code.
    2. Atomic single-use claim — PlanConflict on second attempt after success.
    3. HTTPCall re-derived from stored (action_name, args) via get_action().build
       — never the stored method/path/body.
    4. Level non-downgrade — sensitivity read from registry, not the stored int.
    5. Dev mode gate — outside dev_mode, L3 hard-refuses instead of using stub verifier.
       Exception: an L3 PAGE step (adapter="ui") needs the fixed code UI_L3_CODE in every mode.
    """
    cfg = load_config()  # Single load; reused throughout.
    session_ref = host_context.get("session_ref", "")
    user_ref = host_context.get("user_ref", "")

    # Step 1: Read the plan non-destructively to check ownership and existence.
    try:
        plan_dict = await store.get_plan(plan_id, session_ref)
    except PlanNotFound:
        return AgentResult(status=STATUS_REFUSED, refusal_code="plan_not_found")

    action_name: str = plan_dict.get("action_name", "")
    action_args: dict[str, Any] = plan_dict.get("action_args", {})

    action, host_scoped, refusal = _plan_action(plan_dict, tools, policy)
    if action is None:
        return AgentResult(status=STATUS_REFUSED, refusal_code=refusal or "unknown_action")

    # Level non-downgrade: always read from the registry (or the host's spec snapshot /
    # freshly sent catalog), not the stored int — never from anything the LLM produced.
    registered_sensitivity = action.sensitivity

    # Role gate (defense in depth — plan_node already refused before storing, but
    # the registry may have changed between chat and confirm). `roles` are the
    # VERIFIED JWT roles from the confirm request's own auth boundary; None means
    # the caller was not role-verified (open/dev mode) and the gate is skipped,
    # mirroring the opt-in auth model.
    if not host_scoped and action.allowed_roles and roles is not None:
        if not (set(roles) & set(action.allowed_roles)):
            return AgentResult(status=STATUS_REFUSED, refusal_code="role_not_permitted")

    # Step 2: L3 second-factor check BEFORE claiming.
    # A failed verify returns blocked without consuming the plan, so the user can
    # retry with the correct code on the same plan_id.
    if registered_sensitivity == SensitivityLevel.L3_CRITICAL:
        verify_hash = str(plan_dict.get("verify_hash") or "")
        if action.adapter == "ui":
            # L3 PAGE step (owner decision 2026-11-29): confirmed by typing the fixed code
            # UI_L3_CODE in every environment — no host delivers a code on this path. Same
            # verify-before-claim order and attempt cap as a real challenge.
            if not FixedCodeVerifier(UI_L3_CODE).verify(code or ""):
                try:
                    attempts = await store.record_verify_failure(plan_id, session_ref)
                except PlanNotFound:
                    return AgentResult(status=STATUS_REFUSED, refusal_code="plan_not_found")
                if attempts >= cfg.verify_max_attempts:
                    try:
                        await store.claim_plan(plan_id, session_ref)  # burn: single-use consumed
                    except (PlanNotFound, PlanConflict):
                        pass
                    return AgentResult(status=STATUS_BLOCKED, refusal_code="verification_locked")
                return AgentResult(status=STATUS_BLOCKED, refusal_code="verification_failed")
        elif verify_hash:
            # REAL second factor: a one-time challenge was minted for this plan and
            # delivered out-of-band by the host (app.py X-Copilot-Challenge). Compare
            # against the stored digest; count failures; burn the plan at the cap so
            # a 6-digit code can't be brute-forced online. In dev mode the static dev
            # code is also accepted (local testing without a delivery channel).
            challenge_ok = ChallengeVerifier(verify_hash, session_ref, cfg.verify_pepper).verify(code or "")
            dev_ok = cfg.dev_mode and DevStubVerifier(cfg.dev_verify_code).verify(code or "")
            if not (challenge_ok or dev_ok):
                try:
                    attempts = await store.record_verify_failure(plan_id, session_ref)
                except PlanNotFound:
                    return AgentResult(status=STATUS_REFUSED, refusal_code="plan_not_found")
                if attempts >= cfg.verify_max_attempts:
                    try:
                        await store.claim_plan(plan_id, session_ref)  # burn: single-use consumed
                    except (PlanNotFound, PlanConflict):
                        pass
                    return AgentResult(status=STATUS_BLOCKED, refusal_code="verification_locked")
                return AgentResult(status=STATUS_BLOCKED, refusal_code="verification_failed")
        else:
            if not cfg.dev_mode:
                # No challenge was issued for this plan (dispatch mode / streaming
                # chat) and the dev stub is not allowed outside dev mode: hard-refuse.
                return AgentResult(status=STATUS_BLOCKED, refusal_code="verification_unavailable")
            verifier = DevStubVerifier(cfg.dev_verify_code)
            try:
                enforce_verification(registered_sensitivity, code, verifier)
            except VerificationError:
                return AgentResult(status=STATUS_BLOCKED, refusal_code="verification_failed")

    # Step 3: Atomic single-use claim — second claim raises PlanConflict.
    try:
        plan_dict = await store.claim_plan(plan_id, session_ref)
    except PlanNotFound:
        return AgentResult(status=STATUS_REFUSED, refusal_code="plan_not_found")
    except PlanConflict:
        return AgentResult(status=STATUS_REFUSED, refusal_code="plan_not_pending")

    # Step 4: Re-derive the HTTPCall from (action_name, args) — never trust stored values.
    ctx = ActionBuildCtx(session_ref=session_ref, user_ref=user_ref)

    # DOM-agent step: every gate above ran (ownership, level re-derive, claim). The WIDGET performs
    # it in the user's page — no HTTP in any execution mode.
    if action.adapter == "ui":
        try:
            validate_ui_args(action, action_args)
        except ActionError:
            return AgentResult(status=STATUS_REFUSED, refusal_code="action_build_error")
        return AgentResult(
            status=STATUS_EXECUTE,
            tool_name=action_name,
            tool_args=dict(action_args),
            plan_id=plan_id,
        )

    # host_delegated (ADR-0005 Option A): every gate above already ran (ownership,
    # level non-downgrade, role gate, L3 second factor, atomic single-use claim).
    # Validate the args through the same build path, discard the HTTPCall, and
    # return the descriptor — the HOST backend executes the tool in-process.
    # resolve blocks are skipped: the host's tool functions own id resolution.
    if cfg.execution_mode == "host_delegated":
        try:
            action.build(action_args, ctx)
        except ActionError:
            return AgentResult(status=STATUS_REFUSED, refusal_code="action_build_error")
        return AgentResult(
            status=STATUS_EXECUTE,
            tool_name=action_name,
            tool_args=dict(action_args),
            plan_id=plan_id,
        )

    adapter = get_adapter("api")

    # Server-side resolve (e.g. game title → id) before building, using the same
    # forwarded token so the lookup only sees what the user may see.
    try:
        action_args = await resolve_action_args(action, action_args, ctx, adapter, bearer)
    except ActionError:
        return AgentResult(status=STATUS_REFUSED, refusal_code="resolve_failed")

    try:
        call = action.build(action_args, ctx)
    except ActionError:
        return AgentResult(status=STATUS_REFUSED, refusal_code="action_build_error")

    # Step 5: Execute via the shared API adapter. Forward the verified user JWT so
    # the host API authenticates the call as the user (None → anonymous).
    try:
        exec_dict = await adapter.execute(call, bearer=bearer)
    except Exception:
        return AgentResult(status=STATUS_REFUSED, refusal_code="execution_failed")

    ok = exec_dict.get("ok", False)
    step = StepResult(
        action=action_name,
        status_code=exec_dict.get("status_code", 0),
        ok=ok,
        result=exec_dict.get("body"),
        error="" if ok else error_summary(exec_dict.get("body")),
    )
    # Optional presentation-only narration (fail-open; see narrate.py guardrails).
    answer = ""
    if cfg.narrate_results and ok and exec_dict.get("body") is not None:
        answer = await narrate_result(
            action_name,
            action_args,
            exec_dict["body"],
            max_tokens=cfg.narrate_max_tokens,
        )
    return AgentResult(
        status=STATUS_EXECUTED,
        answer=answer,
        result=ExecutionResult(steps=[step]),
    )


async def run_revise(
    plan_id: str,
    new_args: dict[str, Any],
    host_context: dict[str, str],
    store: Any,
    correlation_id: str,
    roles: "tuple[str, ...] | None" = None,
    verify_hash: str = "",
    tools: "dict[str, Any] | None" = None,
    policy: Any = None,
) -> AgentResult:
    """Revise pipeline: a user edit NEVER mutates the pending plan.

    The edited args become a brand-new plan through the same validation the LLM's
    args went through, and the original plan is consumed. Order of operations is
    the security design:

    1. Ownership read + role gate on a fresh host_context (same as run_confirm).
    2. Validate the EDITED args first (required check + action.build allow-list /
       IDOR rejection) with NO side effects — an invalid edit refuses and leaves
       the original card usable.
    3. Atomically claim the OLD plan (single-use: a revise consumes it exactly
       like a confirm would, so edit-vs-confirm races resolve to one winner).
    4. Persist the replacement as a NEW pending row with a fresh TTL, sensitivity
       read from the registry (level non-downgrade by construction — the stored
       int is never reused).
    5. Return a fresh needs_confirmation / needs_verification card. No code is
       required to revise an L3 plan; the REPLACEMENT still demands the second
       factor at its own confirm.
    """
    cfg = load_config()
    session_ref = host_context.get("session_ref", "")
    user_ref = host_context.get("user_ref", "")

    try:
        plan_dict = await store.get_plan(plan_id, session_ref)
    except PlanNotFound:
        return AgentResult(status=STATUS_REFUSED, refusal_code="plan_not_found")

    action_name: str = plan_dict.get("action_name", "")
    action, host_scoped, refusal = _plan_action(plan_dict, tools, policy)
    if action is None:
        return AgentResult(status=STATUS_REFUSED, refusal_code=refusal or "unknown_action")
    if action.adapter == "ui":
        return AgentResult(status=STATUS_REFUSED, refusal_code="ui_revise_unsupported")
    # The replacement plan keeps a host spec snapshot: the fresh one when the host sent its
    # catalog with this request, else the one the original plan was made with.
    tool_snapshot = (tools_specs_for(tools, action_name) if tools is not None else None) or plan_dict.get("tool_spec")

    registered_sensitivity = action.sensitivity

    if not host_scoped and action.allowed_roles and roles is not None:
        if not (set(roles) & set(action.allowed_roles)):
            return AgentResult(status=STATUS_REFUSED, refusal_code="role_not_permitted")

    # Step 2: validate the edit BEFORE any side effect (mirrors plan_node).
    for spec in action.args:
        if spec.required and spec.name not in new_args:
            return AgentResult(status=STATUS_REFUSED, refusal_code="invalid_args")
    ctx = ActionBuildCtx(session_ref=session_ref, user_ref=user_ref)
    try:
        action.build(new_args, ctx)
    except ActionError:
        return AgentResult(status=STATUS_REFUSED, refusal_code="invalid_args")

    # Step 3: consume the original atomically.
    try:
        await store.claim_plan(plan_id, session_ref)
    except PlanNotFound:
        return AgentResult(status=STATUS_REFUSED, refusal_code="plan_not_found")
    except PlanConflict:
        return AgentResult(status=STATUS_REFUSED, refusal_code="plan_not_pending")

    # Step 4: the replacement plan — a first-class pending row.
    new_plan_id = await store.create_plan(
        action_name=action_name,
        action_args=dict(new_args),
        sensitivity_level=int(registered_sensitivity),
        session_ref=session_ref,
        correlation_id=correlation_id,
        ttl_seconds=cfg.plan_ttl_seconds,
        # A replacement L3 plan gets its OWN fresh challenge (the old code dies with the
        # old plan); the app seam mints it and hands it to the host. Ignored for L1/L2.
        verify_hash=verify_hash if registered_sensitivity == SensitivityLevel.L3_CRITICAL else "",
        tool_spec=tool_snapshot,
    )

    client_plan: dict[str, Any] = {
        "action_name": action_name,
        "action_args": dict(new_args),
        "sensitivity": int(registered_sensitivity),
        "plan_id": new_plan_id,
        "editable_args": editable_arg_specs(action),
        "revised_from": plan_id,
    }
    if registered_sensitivity == SensitivityLevel.L3_CRITICAL:
        client_plan["consequences"] = action.consequences(new_args, ctx)
        client_plan["verification_required"] = True
        return AgentResult(status=STATUS_NEEDS_VERIFICATION, plan=client_plan)
    return AgentResult(status=STATUS_NEEDS_CONFIRMATION, plan=client_plan)
