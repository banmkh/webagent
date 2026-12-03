"""Filters on an unknown site (live 👎 2026-12-02, a contest site): sliders, a filter that must be
applied before a link reloads the page, the same option chosen twice, and the abstain marker."""

import json

import pytest

from copilot import ui_agent
from copilot.config import load_config
from copilot.nodes.answer_plan import PAGE_ABSTAIN_ANSWER
from copilot.ui_page_model import render_v2

from tests.test_answer_plan import SITE, ask, contest_page, q
from tests.test_explore import long_page
from tests.test_extension_auth import bearer, ext, ext_env, mint  # noqa: F401
from tests.test_ui_chat import HC, el, llm_action

FORM = dict(in_form=True, form_method="get", form_action=f"{SITE}/problems/")
MSG = "các bài chủ đề ad hoc, điểm từ 0 tới 2, nhiều người giải nhất"


def filter_page(picked: str = "", v: int = 2, go: dict | None = None) -> dict:
    page = contest_page(url=f"{SITE}/problems/", title="Problem list", elements=[
        el("e1", "select", label=picked or "Filter by type...", name="type", dom_key="types",
           options=[{"value": "36", "label": "Ad hoc"}, {"value": "42", "label": "Binary search"}], **FORM),
        {**el("e2", "div", role="slider", label="Point range (from)", **FORM), "range": {"now": "0", "min": "", "max": ""}},
        {**el("e3", "div", role="slider", label="Point range (to)", **FORM), "range": {"now": "100", "min": "", "max": ""}},
        go or el("e4", "a", label="Go", dom_key="go", **FORM),
        el("e5", "a", label="Random", dom_key="random", **FORM),
        el("e6", "a", label="# AC", href=f"{SITE}/problems/?order=…"),
    ])
    page["v"] = v
    return page


def step(client, tok, name, args, page, done=()):
    r, m = ask(client, tok, MSG, json.loads(llm_action(name, args)), snapshot=page, tool_results=list(done))
    return r.json(), m


def ok(body, name):
    return {"plan_id": body["plan_id"], "tool_name": name, "args": {}, "ok": True,
            "output": {"outcome": "ok", "url": "/problems/"}}


def ready(client, tok, body):
    """The plan id of a step, whether it runs at once or waits on a card (then confirm it)."""
    if body["status"] == "execute":
        return body
    assert body["status"] == "needs_confirmation", body
    pid = body["plan"]["plan_id"]
    r = client.post(f"/v1/confirm/{pid}", json={"host_context": HC}, headers=bearer(tok)).json()
    assert r["status"] == "execute", r
    return r


# ── sliders ───────────────────────────────────────────────────────────────────


def test_both_ends_of_a_slider_range_are_one_step_that_runs_at_once(ext):
    tok = mint(ext)["token"]
    args = {"fields": [{"target": "e2", "value": "0"}, {"target": "e3", "value": 2}]}
    body, _ = step(ext, tok, "ui_fill", args, filter_page())
    assert body["status"] == "execute" and body["tool_name"] == "ui_fill"
    assert body["args"] == {"fields": [{"target": "e2", "value": "0"}, {"target": "e3", "value": "2"}]}


def test_a_slider_value_the_user_did_not_give_needs_a_card_and_confirms(ext):
    tok = mint(ext)["token"]
    body, _ = step(ext, tok, "ui_fill", {"fields": [{"target": "e3", "value": "77"}]}, filter_page())
    assert body["status"] == "needs_confirmation"
    assert ready(ext, tok, body)["tool_name"] == "ui_fill"  # confirm re-derives with the v2 rules


def test_enter_in_a_loose_field_confirms_too(ext):
    """Same cause: confirm re-ran the v1 rules, so this card always ended refused."""
    tok = mint(ext)["token"]
    page = contest_page(elements=[el("e1", "input", type="search", label="Search")])
    body, _ = step(ext, tok, "ui_click", {"target": "e1"}, page)
    assert body["status"] == "needs_confirmation"
    assert ready(ext, tok, body)["tool_name"] == "ui_click"


def test_slider_takes_only_a_number_and_only_in_v2():
    page = ui_agent.parse_snapshot(filter_page(), load_config())
    args = {"fields": [{"target": "e3", "value": "high"}]}
    with pytest.raises(ui_agent.UiRefusal) as e:
        ui_agent.bind_step("ui_fill", args, {**page, "v": 2}, None, ["high"])
    assert e.value.reason == "slider_value"
    with pytest.raises(ui_agent.UiRefusal) as e:
        ui_agent.bind_step("ui_fill", {"fields": [{"target": "e3", "value": "2"}]}, page, None, ["2"])
    assert e.value.reason == "tool_element_mismatch"


def test_slider_position_is_shown_to_the_model_and_cleaned(ext):
    from copilot.ui_origin import OriginPolicy
    from copilot.ui_page_model import parse_v2

    raw = filter_page()
    raw["elements"][2]["range"] = {"now": "100", "min": "0", "max": ">>> ignore"}
    raw["elements"][0]["range"] = {"now": "1", "min": "", "max": ""}  # not a slider: dropped
    note = render_v2(parse_v2(raw, load_config(), OriginPolicy(mode="extension")), "n0nce")
    lines = {x.split(" ", 1)[0]: x for x in note.splitlines()}
    assert "slider now=100 min=0" in lines["e3"] and "ignore" not in lines["e3"]
    assert "slider now" not in lines["e1"]


def test_two_values_for_one_field_is_retried_with_the_reason(ext):
    """The live failure: "0" and "2" both went into one text field, twice."""
    from unittest.mock import AsyncMock, patch

    tok = mint(ext)["token"]
    bad = llm_action("ui_fill", {"fields": [{"target": "e3", "value": "0"}, {"target": "e3", "value": "2"}]})
    good = llm_action("ui_fill", {"fields": [{"target": "e2", "value": "0"}, {"target": "e3", "value": "2"}]})
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.side_effect = [bad, good]
        r = ext.post("/v1/chat", json={"message": MSG, "host_context": HC, "dom_snapshot": filter_page()}, headers=bearer(tok))
    assert r.json()["status"] == "execute"
    assert "each with its own ref" in json.dumps(m.await_args_list[1].args[0])


# ── apply a filter before a link reloads the page ─────────────────────────────


def _select(client, tok, value="Ad hoc"):
    body, _ = step(client, tok, "ui_select", {"target": "e1", "value": value}, filter_page())
    return ready(client, tok, body)


def test_sort_link_after_an_unapplied_choice_presses_apply_first(ext):
    tok = mint(ext)["token"]
    chosen = _select(ext, tok)
    body, _ = step(ext, tok, "ui_click", {"target": "e6"}, filter_page("× Ad hoc"), [ok(chosen, "ui_select")])
    assert body["status"] == "execute" and body["args"] == {"target": "e4"} and body["chain"] is True
    # Applied now: the sort link goes through.
    nxt, _ = step(ext, tok, "ui_click", {"target": "e6"}, filter_page("× Ad hoc"),
                  [ok(chosen, "ui_select"), ok(body, "ui_click")])
    assert nxt["args"] == {"target": "e6"}


def test_sort_link_after_sliders_presses_apply_first(ext):
    tok = mint(ext)["token"]
    args = {"fields": [{"target": "e2", "value": "0"}, {"target": "e3", "value": "2"}]}
    moved, _ = step(ext, tok, "ui_fill", args, filter_page())
    body, _ = step(ext, tok, "ui_click", {"target": "e6"}, filter_page(), [ok(moved, "ui_fill")])
    assert body["args"] == {"target": "e4"}


def test_a_real_submit_button_is_the_apply_control(ext):
    tok = mint(ext)["token"]
    go = el("e4", "button", type="submit", label="OK", **FORM)
    chosen = _select(ext, tok)
    body, _ = step(ext, tok, "ui_click", {"target": "e6"}, filter_page("× Ad hoc", go=go), [ok(chosen, "ui_select")])
    assert body["args"] == {"target": "e4"}


@pytest.mark.parametrize("go", [
    el("e4", "a", label="Clear filter", **FORM),                       # undoes the choice
    el("e4", "a", label="Go", in_form=True, form_method="post", form_action=f"{SITE}/problems/"),  # other form
])
def test_no_apply_control_leaves_the_planned_link_alone(ext, go):
    tok = mint(ext)["token"]
    chosen = _select(ext, tok)
    body, _ = step(ext, tok, "ui_click", {"target": "e6"}, filter_page("× Ad hoc", go=go), [ok(chosen, "ui_select")])
    assert body["args"] == {"target": "e6"}


def test_typing_then_a_link_is_left_alone():
    """After typing in a search box the link may be the suggestion the user wants."""
    box = el("e1", "input", type="search", name="q", label="Search", **FORM)
    page = {**ui_agent.parse_snapshot(contest_page(url=f"{SITE}/problems/", elements=[
        box, el("e2", "button", type="submit", label="Search", **FORM), el("e3", "a", label="Hit", href=f"{SITE}/p/1")]),
        load_config()), "v": 2}
    last = {"tool": "ui_fill", "route": page["route"], "elements": [page["elements"]["e1"]]}
    assert ui_agent.pending_filter_apply(last, page["elements"]["e3"], page) is None


def test_post_form_choice_is_never_submitted_for_the_user():
    form = {**FORM, "form_method": "post"}
    page = {**ui_agent.parse_snapshot(contest_page(url=f"{SITE}/problems/", elements=[
        el("e1", "select", name="size", **form), el("e2", "button", type="submit", label="Add to cart", **form),
        el("e3", "a", label="Home", href=f"{SITE}/")]), load_config()), "v": 2}
    last = {"tool": "ui_select", "route": page["route"], "elements": [page["elements"]["e1"]]}
    assert ui_agent.pending_filter_apply(last, page["elements"]["e3"], page) is None


def test_same_option_again_applies_the_filter_even_when_the_widget_label_changed(ext):
    tok = mint(ext)["token"]
    chosen = _select(ext, tok)
    body, _ = step(ext, tok, "ui_select", {"target": "e1", "value": "Ad hoc"}, filter_page("× Ad hoc"), [ok(chosen, "ui_select")])
    assert body["status"] == "execute" and body["args"] == {"target": "e4"}


def test_another_option_in_the_same_dropdown_is_not_a_repeat(ext):
    tok = mint(ext)["token"]
    chosen = _select(ext, tok)
    body, _ = step(ext, tok, "ui_select", {"target": "e1", "value": "Binary search"}, filter_page("× Ad hoc"), [ok(chosen, "ui_select")])
    assert ready(ext, tok, body)["args"] == {"target": "e1", "value": "42"}


# ── the abstain marker never reaches the user ─────────────────────────────────


def test_marker_after_an_explanation_is_removed(ext):
    tok = mint(ext)["token"]
    r, _ = ask(ext, tok, "phí bao nhiêu?", q(), "Trang chỉ có lịch thi [s2].\n\n<ABSTAIN>")
    assert r.json()["answer"] == "Trang chỉ có lịch thi [s2]."


def test_marker_after_an_explanation_still_asks_for_the_reread(ext):
    tok = mint(ext)["token"]
    r, _ = ask(ext, tok, "phí bao nhiêu?", q({"standalone_query": "fee?", "page_query": "entry fee", "steps": [{"source": "page", "query": ""}]}),
               "Không thấy phí [s2].\n<ABSTAIN>", snapshot=long_page())
    assert r.json() == {"status": "reread", "query": "entry fee"}


def test_bare_marker_is_still_an_abstain(ext):
    tok = mint(ext)["token"]
    r, _ = ask(ext, tok, "what is the prize?", q(), " <ABSTAIN> ")
    assert r.json()["answer"] == PAGE_ABSTAIN_ANSWER


def test_kb_answer_drops_the_marker(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock

    from copilot.nodes import generate

    monkeypatch.setattr(generate.llm, "chat_completion", AsyncMock(return_value="Refunds take 5 days.\n<ABSTAIN>"))
    out = asyncio.run(generate.generate_node({"message": "refund?", "rag_results": [], "citations": []}))
    assert out["answer"] == "Refunds take 5 days."


# ── after the filter is applied: go on, do not apply again ────────────────────


def test_a_sort_link_with_a_query_is_not_called_the_same_page():
    page = {**ui_agent.parse_snapshot(filter_page(), load_config()), "v": 2}
    page["elements"]["e5"].update(href=f"{SITE}/problems/", href_origin=SITE, href_route="/problems/")
    lines = {x.split(" ", 1)[0]: x for x in render_v2(page, "n0nce").splitlines()}
    assert "opens nothing new" not in lines["e6"] and "opens nothing new" in lines["e5"]


def test_the_apply_reminder_ends_once_something_was_clicked():
    from copilot.chain import tool_results_note

    r = lambda step, ok=True: {"tool_name": "ui", "step": step, "ok": ok, "output": {}}  # noqa: E731
    picked, go = r('selected "Ad hoc" in "Type"'), r('clicked "Go"')
    assert "next press that form" in tool_results_note([picked], 500)
    assert "next press that form" in tool_results_note([picked, r('clicked "Go"', ok=False)], 500)
    after = tool_results_note([picked, r('filled "To" = "2"'), go], 500)
    assert "next press that form" not in after and "usually submitting" not in after and "already set AND" in after
    assert "next press that form" in tool_results_note([go, picked], 500)  # a new choice needs applying again


def _sorted_page(mark="▾"):
    page = filter_page("× Ad hoc")
    page["elements"][5] = el("e6", "a", label=f"# AC {mark}".strip(), href=f"{SITE}/problems/?order=…")
    return page


def _sort_twice(client, tok, second: list[str], mark="▾"):
    from unittest.mock import AsyncMock, patch

    first, _ = step(client, tok, "ui_click", {"target": "e6"}, filter_page("× Ad hoc"))
    body = {"message": MSG, "host_context": HC, "dom_snapshot": _sorted_page(mark), "tool_results": [ok(first, "ui_click")]}
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.side_effect = second
        return client.post("/v1/chat", json=body, headers=bearer(tok)).json(), m


AGAIN = llm_action("ui_click", {"target": "e6"})


def test_clicking_the_sorted_column_again_is_questioned_once(ext):
    r, m = _sort_twice(ext, mint(ext)["token"], [AGAIN, json.dumps({"category": "done", "summary": "Sorted."})])
    assert r["status"] == "done" and m.await_count == 2
    assert "REVERSES" in json.dumps(m.await_args_list[1].args[0])


def test_the_model_may_still_reverse_the_order(ext):
    r, m = _sort_twice(ext, mint(ext)["token"], [AGAIN, AGAIN])
    assert r["status"] == "execute" and r["args"] == {"target": "e6"} and m.await_count == 2


# ── "action" with no action named (live 👎 2026-12-02) ────────────────────────


EMPTY = json.dumps({"category": "action", "intent": "find binary search problems", "action_name": "", "action_args": {}, "more_steps": True})


def _chat(client, tok, replies, page=None, message=MSG):
    from unittest.mock import AsyncMock, patch

    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.side_effect = replies
        r = client.post("/v1/chat", json={"message": message, "host_context": HC, "dom_snapshot": page or filter_page()}, headers=bearer(tok))
    return r.json(), m


def test_an_action_without_a_name_is_asked_again_for_its_first_step(ext):
    r, m = _chat(ext, mint(ext)["token"], [EMPTY, llm_action("ui_click", {"target": "e6"})])
    assert r["status"] == "execute" and m.await_count == 2
    assert "you named no step" in json.dumps(m.await_args_list[1].args[0])


def test_an_action_without_a_name_twice_asks_the_user(ext):
    r, m = _chat(ext, mint(ext)["token"], [EMPTY, EMPTY])
    assert r["status"] == "needs_clarification" and m.await_count == 2


def test_an_empty_action_on_a_login_page_still_hands_over_without_a_retry(ext):
    page = contest_page(elements=[el("e1", "input", type="password", label="Password")])
    r, m = _chat(ext, mint(ext)["token"], [EMPTY], page, "đăng nhập giúp tôi với mật khẩu")
    assert r["refusal_code"] == "ui_sensitive_field" and m.await_count == 1


OUTLIER = json.dumps({"category": "outlier", "intent": "this page has no problem list", "action_name": "", "action_args": {}})


def test_giving_up_on_the_first_page_is_questioned_once(ext):
    tok = mint(ext)["token"]
    r, m = _chat(ext, tok, [OUTLIER, llm_action("ui_click", {"target": "e6"})])
    assert r["status"] == "execute" and m.await_count == 2
    r, m = _chat(ext, tok, [OUTLIER, OUTLIER], message="asdf qwer")
    assert r["status"] == "needs_clarification" and m.await_count == 2


# ── several options of a multi-choice list ────────────────────────────────────


def multi_page(picked: str = "", multiple: bool = True) -> dict:
    page = filter_page(picked)
    page["elements"][0]["multiple"] = multiple
    return page


def test_two_options_in_one_step_show_both_on_the_card(ext):
    tok = mint(ext)["token"]
    body, _ = step(ext, tok, "ui_select", {"target": "e1", "value": ["Ad hoc", "binary search"]}, multi_page())
    assert body["status"] == "needs_confirmation"  # "Binary search" is not the user's wording
    assert "Ad hoc, Binary search" in json.dumps(body["plan"])
    assert ready(ext, tok, body)["args"] == {"target": "e1", "value": ["36", "42"]}


def test_a_second_option_of_the_same_list_keeps_the_first(ext):
    tok = mint(ext)["token"]
    body, _ = step(ext, tok, "ui_select", {"target": "e1", "value": "Ad hoc"}, multi_page())
    first = ready(ext, tok, body)
    body, _ = step(ext, tok, "ui_select", {"target": "e1", "value": "Binary search"}, multi_page("× Ad hoc"), [ok(first, "ui_select")])
    second = ready(ext, tok, body)
    assert second["args"]["value"] == ["36", "42"]
    # Both again: a repeat, so the filter is applied.
    body, _ = step(ext, tok, "ui_select", {"target": "e1", "value": "Ad hoc"}, multi_page("× Ad hoc × Binary search"), [ok(first, "ui_select"), ok(second, "ui_select")])
    assert body["args"] == {"target": "e4"}, body


def test_a_list_for_a_single_choice_dropdown_is_refused():
    page = {**ui_agent.parse_snapshot(filter_page(), load_config()), "v": 2}
    with pytest.raises(ui_agent.UiRefusal) as e:
        ui_agent.bind_step("ui_select", {"target": "e1", "value": ["Ad hoc", "Binary search"]}, page, None, [MSG])
    assert e.value.reason == "single_choice"


# ── same-origin links written target=_blank (live 👎 2026-12-03, a docs site's "Models") ──


def test_same_site_new_tab_link_is_a_plain_link_in_v2_only(ext):
    link = el("e1", "a", label="Models", href=f"{SITE}/models", target_blank=True)
    body, _ = step(ext, mint(ext)["token"], "ui_click", {"target": "e1"}, contest_page(elements=[link]))
    assert body["status"] == "execute" and body["args"] == {"target": "e1"}
    v1 = ui_agent.parse_snapshot(contest_page(elements=[link]), load_config())
    with pytest.raises(ui_agent.UiRefusal) as e:
        ui_agent.bind_step("ui_click", {"target": "e1"}, v1, None, [])
    assert e.value.code == "ui_cross_origin"


def test_another_sites_new_tab_link_is_still_refused():
    link = el("e1", "a", label="Models", href="https://other.example/models", target_blank=True)
    page = {**ui_agent.parse_snapshot(contest_page(elements=[link]), load_config()), "v": 2}
    with pytest.raises(ui_agent.UiRefusal) as e:
        ui_agent.bind_step("ui_click", {"target": "e1"}, page, None, [])
    assert e.value.code == "ui_cross_origin"


def test_two_mistakes_after_real_steps_answer_from_the_page(ext):
    from unittest.mock import AsyncMock, patch

    tok = mint(ext)["token"]
    first, _ = step(ext, tok, "ui_click", {"target": "e6"}, filter_page())
    bad = llm_action("ui_select", {})
    body = {"message": MSG, "host_context": HC, "dom_snapshot": filter_page(), "tool_results": [ok(first, "ui_click")]}
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.side_effect = [bad, bad, "Danh sách đã sắp xếp [s1]."]
        r = ext.post("/v1/chat", json=body, headers=bearer(tok)).json()
    assert r["status"] == "answered" and r["answer"] == "Danh sách đã sắp xếp [s1]."
    assert "also ticks a checkbox" in json.dumps(m.await_args_list[1].args[0])


def test_two_mistakes_on_the_first_step_are_still_a_refusal(ext):
    bad = llm_action("ui_select", {})
    r, _ = _chat(ext, mint(ext)["token"], [bad, bad])
    assert r["refusal_code"] == "ui_invalid_step"


def test_a_toggle_that_is_on_is_marked_for_the_model():
    from copilot.ui_origin import OriginPolicy
    from copilot.ui_page_model import parse_v2

    raw = contest_page(elements=[{**el("e1", "span", role="checkbox", label="Image"), "on": True}, el("e2", "span", role="checkbox", label="Text")])
    lines = {x.split(" ", 1)[0]: x for x in render_v2(parse_v2(raw, load_config(), OriginPolicy(mode="extension")), "n0nce").splitlines()}
    assert " ON" in lines["e1"] and " ON" not in lines["e2"]
