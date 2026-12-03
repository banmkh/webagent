"""Plan node: validates args, builds HTTPCall, reads sensitivity from registry.

plan_node NEVER dispatches. It only builds and stores the plan.
Sensitivity is always read from get_action().sensitivity — the LLM output is ignored.
Identifiers come from ActionBuildCtx (built from host_context), never from LLM args.
"""

from copilot import ui_agent
from copilot.actions import ActionBuildCtx, ActionError, lookup_action
from copilot.chain import ChainRefError, resolve_result_refs
from copilot.nodes.explore import explore_fallback
from copilot.result import STATUS_DONE, STATUS_NEEDS_CLARIFICATION, STATUS_REFUSED
from copilot.site_profile import site_profile
from copilot.ui_origin import guide_for
from copilot.state import CopilotState


# A model mistake gets ONE more try in the same request, told what was wrong — seen live on a
# contest site: the model "clicked" a search text field, and the whole turn ended as refused.
# Level and sensitive-field refusals are never retried; a refused step is never executed.
# ui_cross_origin is retried too: the refused link still never opens — the model is only told it
# leaves the site and may pick a step on this site or answer (seen live: a contest site's problem
# page ended the turn on a refusal after the search had already worked).
_RETRY_CODES = {"ui_invalid_step", "ui_unknown_element", "ui_cross_origin"}
_RETRY_HINTS = {
    "disabled": "that control is disabled",
    "tool_element_mismatch": "that tool does not fit that element (ui_fill types into text fields, "
                             "ui_click presses buttons and links, ui_select picks a dropdown option)",
    "option_missing": "that dropdown has no option with that text; pick an option exactly as the snapshot "
                      "lists it, or, if none means what the user wants, use another control or open the "
                      "section that lists those items",
    "R1": "that ref is not on the current page; use only refs from the latest snapshot",
    "value_too_long": "the value is too long",
    "duplicate_target": "one ui_fill may set each ref only once, so the two values cannot both go into that "
                        "field; a range has two controls (from / to), each with its own ref. If the page has "
                        "none, skip that constraint and say so at the end",
    "no_step": "you named no step. \"This page does not list it\" is not a reason to give up: moving to the right "
               "section IS the first step. Answer category \"action\", action_name \"ui_click\", with the ref of the "
               "menu or section link that lists what the user wants (or a filter / search box here). Only if the "
               "message is unclear or has nothing to do with this site, answer \"outlier\" again",
    "already_sorted": "the list was just sorted by that column (the arrow next to its name: ▾ ▼ ↓ = highest first, "
                      "▴ ▲ ↑ = lowest first) and a second click REVERSES the order. If the user's order is the one "
                      "shown, finish with \"done\"; click it again only to reverse it",
    "arg_keys": "its arguments do not fit that tool. ui_click takes only a target and also ticks a checkbox or opens "
                "a tab; ui_select takes a target and a value and works only on a [select] element; ui_fill takes "
                "fields. If the page already shows what the user asked for, answer \"done\" instead",
    "single_choice": "that dropdown holds only one option at a time; choose one",
    "just_done": "that control was just clicked and it worked; do not click it again. If the page now shows what the user "
                 "asked for, answer \"done\" with the information itself; otherwise pick a DIFFERENT control that leads "
                 "further (a link in the section that opened, a tab, a filter, the search box)",
    "slider_value": "a slider takes one plain number, e.g. \"2\"",
    "R3": "that link or form leaves this website, which is not allowed; use this site's own links, "
          "or answer from what the page already shows",
}


def _retry_after_mistake(state: CopilotState, action_name: str, action_args: object, refusal) -> CopilotState | None:
    snapshot = state.get("dom_snapshot") or {}
    if snapshot.get("v") != 2 or refusal.code not in _RETRY_CODES or state.get("ui_retried"):
        return None
    hint = _RETRY_HINTS.get(refusal.reason, "the step was malformed")
    target = action_args.get("target", "") if isinstance(action_args, dict) else ""
    if refusal.reason == "tool_element_mismatch":
        # Refs only (labels are page text): the model repeated the same wrong ref when just told "no".
        fits = ui_agent.refs_for(action_name, snapshot)
        if fits:
            hint += f". On this page {action_name} fits: {', '.join(fits)}"
    if refusal.reason == "R3" and state.get("ui_explore"):
        hint = "that link leaves this website, which is not allowed; pick ANOTHER link, menu item or search box of this site"
    if refusal.reason == "option_missing" and isinstance(action_args, dict):
        tried = " ".join(str(action_args.get("value", "")).split())[:60].replace('"', "'")
        hint = (f'"{tried}" is not an option of that dropdown, so do not choose it again. If one of its listed '
                "options means the same, copy that option's text. Otherwise the dropdown is for other things: "
                "ui_click the menu or section link that lists what the user wants, and filter there")
    failed = {
        "plan_id": "", "tool_name": action_name or "ui_step", "args": {}, "ok": False, "source": "server",
        "step": (f"{action_name} {target}".strip() or "the step") + f" was NOT executed: {hint}. Pick a different step",
        "output": {"outcome": "not executed"},
    }
    return {
        **state,
        "ui_retried": True,
        "ui_retry": True,
        "ui_retry_hint": f"{action_name} {target}: {hint}".lstrip(" :"),
        "category": "",
        "status": "",
        "tool_results": [*(state.get("tool_results") or []), failed],
    }


def _click_again_retry(state: CopilotState, action_name: str, action_args: object) -> CopilotState | None:
    """The model asked for the click it just made: ask once for something else before stopping
    (WebVoyager 2026-12-03: a section was opened, clicked again, and the request ended there)."""
    if action_name != "ui_click":
        return None
    return _retry_after_mistake(state, action_name, action_args, ui_agent.UiRefusal("ui_invalid_step", "just_done"))


def _is_cycle(state: CopilotState, action_name: str, spec: dict) -> bool:
    """Extension (v2): the planned click repeats the step two back (same page, same control) with a
    different step in between — the A→B→A→B loop seen live (category → item → category → item).
    Consecutive repeats are the identical-step guard's job. A counted request does not lift it:
    "open 3 items" goes list → item 1 → list → item 2, a different control each time."""
    snapshot = state.get("dom_snapshot") or {}
    prior = state.get("ui_prior_steps") or []
    if snapshot.get("v") != 2 or action_name != "ui_click" or len(prior) < 2:
        return False
    here = {"tool": action_name, "route": spec.get("page_route", ""),
            "controls": [ui_agent.control_key(e) for e in spec.get("elements", [])]}
    if prior[-2] == here and prior[-1] != here:
        return True
    # Browsing loop with a different item each time (list → item A → "Men" → item B → "Men" …):
    # the same control clicked twice already in this turn, now a third time, without a count.
    if ui_agent.asks_repetition(state.get("message", "")):
        return False
    return sum(1 for p in prior if p["tool"] == "ui_click" and p["controls"] == here["controls"]) >= 2


def _ui_stop(state: CopilotState, text: str) -> CopilotState:
    """End the loop after a repeat or a cycle. On an extension (v2) page with text, answer the
    request from what the page shows now (one generate call; the items the user asked for are
    usually on it) and keep ``text`` as the fallback; otherwise stop with ``text``."""
    from copilot.ui_page_model import has_page_text

    snapshot = state.get("dom_snapshot") or {}
    if snapshot.get("v") == 2 and has_page_text(snapshot):
        msg = state.get("message", "")
        # Server-described steps (from the stored plans), so the reply can say what was done.
        done = "; ".join(r["step"] for r in state.get("tool_results") or [] if r.get("step") and r.get("ok", True))
        query = f"Request: {msg[:200]}"
        if done:
            query = f"Say briefly what was done and what this page now shows. {query} | Done: {done}"[:500]
        return {
            **state,
            "category": "question",
            "status": "",
            "ui_page_answer": True,
            "ui_stop_text": text,
            "answer_plan": {"standalone_query": query, "steps": []},
        }
    return {**state, "category": "done", "status": STATUS_DONE, "answer": text}


def _ui_plan_state(state: CopilotState, action_name: str, bound) -> CopilotState:
    plan: dict = {
        "action_name": action_name,
        "action_args": bound.args,
        "sensitivity": int(bound.action.sensitivity),
        "adapter": "ui",
        "consequences": bound.consequences,
        "ui": bound.client_view,
    }
    return {
        **state,
        "plan": plan,
        "ui_action": bound.action,
        "tool_specs": {**(state.get("tool_specs") or {}), action_name: bound.action.spec},
    }


def _submit_instead_of_refill(action_name, bound, snapshot, policy, user_texts):
    """A repeated ui_fill, or a repeated tick / dropdown choice in a GET form (a filter) →
    the bound click on that form's submit control; else None (then the identical-step guard stops
    as before). Toggles in POST forms are left alone: their submit (e.g. "add to cart") is a new
    action the user may not have asked for. Extension (Page Model v2) only."""
    if snapshot.get("v") != 2:
        return None
    if action_name == "ui_fill":
        refs = [f["target"] for f in bound.args.get("fields", [])]
    elif action_name in ("ui_click", "ui_select"):
        el = snapshot["elements"].get(bound.args.get("target", ""), {})
        if not (ui_agent._is_choice(action_name, el) and el.get("in_form") and str(el.get("form_method", "")).lower() == "get"):
            return None
        refs = [bound.args["target"]]
    else:
        return None
    return _bind_click(ui_agent.submit_after_fill(refs, snapshot), snapshot, policy, user_texts)


def _same_choice_again(last, action_name, bound, snapshot) -> bool:
    """Extension (v2): the same option chosen again in the same dropdown. The fingerprint check misses
    it when a widget draws the select, because its label then shows the new value."""
    return bool(
        last and snapshot.get("v") == 2 and action_name == last.get("tool") == "ui_select"
        and last.get("route") == snapshot.get("route")
        # A part of what was chosen in a multi-choice list is a repeat too; setting it would drop the rest.
        and set(ui_agent._as_list(bound.args.get("value"))) <= set(ui_agent._as_list((last.get("args") or {}).get("value")))
        and last.get("elements") and ui_agent.same_control(last["elements"][0], bound.action.spec["elements"][0])
    )


def _bind_click(ref, snapshot, policy, user_texts):
    if ref is None:
        return None
    try:
        return ui_agent.bind_step(
            "ui_click", {"target": ref}, snapshot,
            guide_for(snapshot.get("origin", ""), policy, site_profile().ui_guide), user_texts,
        )
    except ui_agent.UiRefusal:
        return None


def plan_node(state: CopilotState) -> CopilotState:
    """Build the plan. While exploring for an answer (nodes/explore.py) accept only an L1 page step, or
    typing words the user did not write (L2: the card shows them first, as in any request)."""
    out = _build_plan(state)
    if not state.get("ui_explore") or out.get("ui_retry"):
        return out
    plan = out.get("plan") or {}
    if plan.get("adapter") == "ui" and not out.get("ui_page_answer"):
        typing = plan.get("action_name") == "ui_fill" and (plan.get("ui") or {}).get("reason") == "value_not_from_user"
        if plan.get("sensitivity") == 1 or plan.get("sensitivity") == 2 and typing:
            return out
    return explore_fallback(state)


def _build_plan(state: CopilotState) -> CopilotState:
    """Build a server-authoritative plan. Never dispatches.

    On missing required arg → needs_clarification.
    On unknown action → refused.
    On _validate_args rejection → needs_clarification.
    """
    # A retry consumed by classify must not route there again (only _retry_after_mistake sets it).
    state = {**state, "ui_retry": False}
    action_name = state.get("action_name", "")
    action_args = state.get("action_args", {})
    host_context = state.get("host_context", {})

    # Auth gate: action features require an authenticated caller. Refuse only when
    # auth was evaluated and the caller is a GUEST (explicitly False). `authenticated`
    # is set by the HTTP layer (the auth boundary) — True when a valid host-signed
    # JWT verified OR auth is not configured (open dev), False for a guest under
    # enforced auth. It is absent in direct-graph unit tests, which are not the
    # boundary. Verified server-side (auth.py); the LLM/classify never sets it.
    if state.get("authenticated") is False:
        return {
            **state,
            "status": STATUS_REFUSED,
            "refusal_code": "authentication_required",
        }

    # DOM-agent: a ui_* tool on a request that carried a snapshot is bound to THIS snapshot and
    # frozen. The level comes from the element's structure (ui_agent.evaluate_element), never from
    # the LLM; $result refs are not resolved (widget results are untrusted and unreferenceable).
    if state.get("dom_snapshot") is not None and action_name in ui_agent.UI_TOOL_NAMES:
        policy = state.get("ui_policy")
        if policy is not None and getattr(policy, "mode", "") == "extension":
            # Extension S3: a fill value counts as "from the user" only if it is in the LATEST
            # message — earlier turns may hold text the page injected via a previous answer.
            user_texts = [state.get("message", "")]
        else:
            user_texts = [state.get("message", "")] + [
                t["text"] for t in state.get("history") or [] if t.get("role") == "user"
            ]
        snapshot = state["dom_snapshot"]
        action_name, action_args = ui_agent.fit_tool(action_name, action_args, snapshot)
        state = {**state, "action_name": action_name, "action_args": action_args}
        action_args = ui_agent.merge_choices(state.get("ui_last_step"), action_name, action_args, snapshot)
        try:
            bound = ui_agent.bind_step(
                action_name, action_args, snapshot,
                guide_for(snapshot.get("origin", ""), policy, site_profile().ui_guide), user_texts,
            )
        except ui_agent.UiRefusal as refusal:
            retry = _retry_after_mistake(state, action_name, action_args, refusal)
            if retry is not None:
                return retry
            done = [r["step"] for r in state.get("tool_results") or [] if r.get("step") and r.get("ok", True)]
            if snapshot.get("v") == 2 and refusal.code in _RETRY_CODES and done:
                # Wrong twice after real steps: say what was done and what the page shows, instead of
                # ending a half-finished request on an error line.
                return _ui_stop(state, "Done so far: " + "; ".join(done[-5:]) + ". Tell me what to do next.")
            return {**state, "status": STATUS_REFUSED, "refusal_code": refusal.code}
        # Never end the user's session unless they asked: seen live right after a log-in hand-off,
        # when the model clicked "Đăng xuất" on the page the user had just signed in to.
        if action_name == "ui_click" and not ui_agent.asks_logout(state.get("message", "")):
            target = snapshot["elements"].get(bound.args.get("target", ""))
            if target is not None and ui_agent.is_logout_control(target):
                return {
                    **state,
                    "category": "done",
                    "status": STATUS_DONE,
                    "answer": f'Stopped before clicking "{target["label"]}": you did not ask to sign out.',
                }
        last = state.get("ui_last_step")
        if action_name == "ui_click":
            # A link would reload the page and drop the filter the last step set: apply it first.
            planned = snapshot["elements"].get(bound.args.get("target", ""), {})
            apply = _bind_click(ui_agent.pending_filter_apply(last, planned, snapshot), snapshot, policy, user_texts)
            if apply is not None:
                return _ui_plan_state({**state, "chain": True}, "ui_click", apply)
            if ui_agent.reverses_sort(last, planned, snapshot):
                # Asked once more, not refused: the user may want the other order.
                retry = _retry_after_mistake(
                    state, action_name, action_args, ui_agent.UiRefusal("ui_invalid_step", "already_sorted"))
                if retry is not None:
                    return retry
        if _same_choice_again(last, action_name, bound, snapshot) or last and {k: last.get(k) for k in ("tool", "fingerprints", "args")} == {
            "tool": action_name,
            "fingerprints": [e["fingerprint"] for e in bound.action.spec["elements"]],
            "args": bound.args,
        }:
            # The model asked to re-fill fields it just filled: the next step of a fill is
            # submitting its form, so plan that (bound like any step) instead of stopping.
            submit = _submit_instead_of_refill(action_name, bound, snapshot, policy, user_texts)
            if submit is not None:
                return _ui_plan_state(state, "ui_click", submit)
            retry = _click_again_retry(state, action_name, action_args)
            if retry is not None:
                return retry
            verb = {"ui_click": "clicked", "ui_fill": "filled", "ui_select": "selected"}[action_name]
            label = bound.action.spec["elements"][0]["label"]
            return _ui_stop(state, f'That step was just completed ({verb} "{label}"); stopping so it isn\'t repeated.')
        if ui_agent.is_navigation_repeat(last, action_name, bound.action.spec, state.get("message", "")):
            retry = _click_again_retry(state, action_name, action_args)
            if retry is not None:
                return retry
            label = bound.action.spec["elements"][0]["label"]
            return _ui_stop(state, f'Done: clicked "{label}" and the page changed; stopping instead of clicking it again.')
        if _is_cycle(state, action_name, bound.action.spec):
            label = bound.action.spec["elements"][0]["label"]
            return _ui_stop(state, f'Stopped before clicking "{label}" again: I was going back and forth between the same pages.')
        return _ui_plan_state(state, action_name, bound)

    if not action_name:  # classify lets this through once, for the retry
        retry = _retry_after_mistake(state, "", {}, ui_agent.UiRefusal("ui_invalid_step", "no_step"))
        if retry is not None:
            return retry

    scoped_tools = state.get("tools")
    action = lookup_action(action_name, scoped_tools)
    if action is None:
        return {
            **state,
            "status": STATUS_REFUSED,
            "refusal_code": "unknown_action",
        }

    # Role gate (server-authoritative): the manifest declares each action's
    # allowed roles; the caller's roles come ONLY from the verified JWT claims
    # (auth_roles, set at the auth boundary — the LLM never sets them). Enforced
    # only for a VERIFIED caller (auth_user_ref non-empty): open/dev deployments
    # without an auth key have no verified roles and skip the gate, mirroring the
    # opt-in auth model.
    # Host-scoped catalog: the host already filtered tools for this user, so its list IS
    # the permission; the planner's role gate only applies to the static registry.
    if scoped_tools is None and action.allowed_roles and state.get("auth_user_ref"):
        user_roles = set(state.get("auth_roles") or [])
        if not (user_roles & set(action.allowed_roles)):
            return {
                **state,
                "status": STATUS_REFUSED,
                "refusal_code": "role_not_permitted",
            }

    # Slice B: "$result:<i>.<field>" values copy an executed tool's output VERBATIM
    # (only values are rewritten — never keys — and the result still goes through the
    # allow-list/IDOR build below like any other arg). Unresolvable → clarification.
    try:
        action_args = resolve_result_refs(action_args, state.get("tool_results") or [])
    except ChainRefError as exc:
        return {
            **state,
            "status": STATUS_NEEDS_CLARIFICATION,
            "question": f"I couldn't reuse an earlier result ({exc}). Could you restate what to use?",
        }

    # Check required args before attempting build.
    for spec in action.args:
        if spec.required and spec.name not in action_args:
            return {
                **state,
                "status": STATUS_NEEDS_CLARIFICATION,
                "question": f"Could you provide the {spec.name!r} for this action?",
            }

    # Identifiers come only from host_context (verified server-side), never from LLM args.
    ctx = ActionBuildCtx(
        session_ref=host_context.get("session_ref", ""),
        user_ref=host_context.get("user_ref", ""),
    )

    # Validate the build now (catches IDOR keys, missing fields, bad types).
    # The resulting HTTPCall is intentionally discarded — execute_node re-derives
    # it at dispatch time from (action_name, action_args) via the same get_action().build.
    # Storing method/path/body here would create a stale second source of truth.
    try:
        action.build(action_args, ctx)
    except ActionError as exc:
        return {
            **state,
            "status": STATUS_NEEDS_CLARIFICATION,
            "question": str(exc),
        }

    # Server-authoritative sensitivity — never read from LLM output.
    sensitivity = action.sensitivity
    consequences = action.consequences(action_args, ctx)

    plan: dict = {
        "action_name": action_name,
        "action_args": dict(action_args),
        "sensitivity": int(sensitivity),
        "adapter": action.adapter,
        "consequences": consequences,
    }

    return {**state, "plan": plan}
