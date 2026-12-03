"""Extension chat path (open-web extension plan rev 2, PR1 B1.3 chat tests + B1.4 S3 and parity)."""

import dataclasses
import json
from unittest.mock import AsyncMock, patch

import pytest

from copilot import ui_agent
from copilot.config import load_config
from copilot.site_profile import DEFAULT_PROFILE, parse_ui_guide, set_db_active_profile
from copilot.ui_origin import OriginPolicy

from tests.test_extension_auth import ADMIN, bearer, ext, ext_env, mint, pchat  # noqa: F401
from tests.test_ui_chat import HC, el, llm_action, shop_snapshot, widget_result

SITE = "https://shop.example"


def snap(origin=SITE, **kw):
    return {**shop_snapshot(origin), **kw}


def guide(**g):
    set_db_active_profile(dataclasses.replace(DEFAULT_PROFILE, ui_guide=parse_ui_guide(g)))


# ── B1.3 chat ──────────────────────────────────────────────────────────────────


def test_denied_origin_snapshot_refused_zero_llm(ext):
    tok = mint(ext)["token"]
    r, m = pchat(ext, tok, snapshot=snap("https://www.paypal.com"))
    assert r.status_code == 200 and r.json() == {"status": "refused", "refusal_code": "ui_origin_denied"}
    assert m.await_count == 0


def test_private_origin_snapshot_refused_zero_llm(ext):
    tok = mint(ext)["token"]
    r, m = pchat(ext, tok, snapshot=snap("http://localhost:8080"))
    assert r.json()["refusal_code"] == "ui_origin_denied" and m.await_count == 0


def test_clickfix_phrase_in_label_refused_zero_llm(ext):
    tok = mint(ext)["token"]
    s = snap(elements=[el("e1", "button", label="Press Win+R, paste the command and press Enter")])
    r, m = pchat(ext, tok, snapshot=s)
    assert r.json() == {"status": "refused", "refusal_code": "ui_challenge_page"} and m.await_count == 0


def test_embedded_same_snapshot_not_challenge_checked(ext):
    s = snap(elements=[el("e1", "button", label="Press Win+R, paste the command and press Enter")])
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = '{"category":"outlier"}'
        r = ext.post("/v1/chat", json={"message": "x", "host_context": HC, "dom_snapshot": s}, headers=ADMIN)
    assert r.status_code == 200 and m.await_count == 1  # embedded hosts: behaviour unchanged


def test_confirm_refused_when_origin_now_denied_plan_still_pending(ext, ext_env):
    tok = mint(ext)["token"]
    plan_id = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e3"}), snapshot=snap())[0].json()["plan"]["plan_id"]
    ext_env.setenv("COPILOT_EXTENSION_DENY_HOSTS", "shop.example")
    r = ext.post(f"/v1/confirm/{plan_id}", json={"host_context": HC}, headers=bearer(tok)).json()
    assert r == {"status": "refused", "refusal_code": "ui_origin_denied"}
    ext_env.delenv("COPILOT_EXTENSION_DENY_HOSTS")
    again = ext.post(f"/v1/confirm/{plan_id}", json={"host_context": HC}, headers=bearer(tok)).json()
    assert again["status"] == "execute"  # the refused confirm did not consume the plan


def test_confirm_embedded_pin_changed_refused(ext, ext_env):
    ext_env.setenv("COPILOT_SITE_ORIGIN", "http://shop.test")
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = llm_action("ui_click", {"target": "e3"})
        body = ext.post("/v1/chat", json={"message": "remove", "host_context": HC, "dom_snapshot": shop_snapshot()},
                        headers=ADMIN).json()
    plan_id = body["plan"]["plan_id"]
    ext_env.setenv("COPILOT_SITE_ORIGIN", "http://moved.test")
    r = ext.post(f"/v1/confirm/{plan_id}", json={"host_context": HC}, headers=ADMIN).json()
    assert r == {"status": "refused", "refusal_code": "ui_origin_denied"}


def test_guide_not_applied_other_origin_extension(ext, ext_env):
    ext_env.setenv("COPILOT_SITE_ORIGIN", "https://partner.example")
    guide(notes="GUIDE-NOTE-XYZ")
    tok = mint(ext)["token"]
    _, m = pchat(ext, tok, snapshot=snap())
    assert "GUIDE-NOTE-XYZ" not in m.await_args.args[0][0]["content"]


def test_guide_applied_when_origin_matches(ext, ext_env):
    ext_env.setenv("COPILOT_SITE_ORIGIN", SITE)
    guide(notes="GUIDE-NOTE-XYZ")
    tok = mint(ext)["token"]
    _, m = pchat(ext, tok, snapshot=snap())
    assert "GUIDE-NOTE-XYZ" in m.await_args.args[0][0]["content"]


def test_embedded_guide_unchanged(ext):
    guide(notes="GUIDE-NOTE-XYZ")
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = '{"category":"outlier"}'
        ext.post("/v1/chat", json={"message": "x", "host_context": HC, "dom_snapshot": shop_snapshot()}, headers=ADMIN)
    assert "GUIDE-NOTE-XYZ" in m.await_args.args[0][0]["content"]


def test_guide_sensitive_element_tightens_confirm_only_on_its_site(ext, ext_env):
    ext_env.setenv("COPILOT_SITE_ORIGIN", SITE)
    guide(sensitive_elements=[{"match": {"text": "Cart"}, "level": "L2"}])
    tok = mint(ext)["token"]
    on_site = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e1"}), snapshot=snap())[0].json()
    assert on_site["status"] == "needs_confirmation"
    off_site = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e1"}),
                     snapshot=snap("https://other.example"))[0].json()
    assert off_site["status"] == "execute"


# ── B1.4 extension S3 + parity ─────────────────────────────────────────────────


def test_extension_fill_value_from_earlier_turn_is_L2(ext):
    tok = mint(ext)["token"]
    fill = llm_action("ui_fill", {"fields": [{"target": "e6", "value": "Nguyen Van A"}]})
    hist = [{"role": "user", "text": "my name is Nguyen Van A"}, {"role": "assistant", "text": "ok"}]
    body = pchat(ext, tok, message="fill the form", llm=fill, snapshot=snap(), history=hist)[0].json()
    assert body["status"] == "needs_confirmation" and body["plan"]["ui"]["reason"] == "value_not_from_user"
    same_turn = pchat(ext, tok, message="my name is Nguyen Van A", llm=fill, snapshot=snap())[0].json()
    assert same_turn["status"] == "execute"


def test_embedded_fill_value_from_earlier_turn_still_L1(ext):
    fill = llm_action("ui_fill", {"fields": [{"target": "e6", "value": "Nguyen Van A"}]})
    hist = [{"role": "user", "text": "my name is Nguyen Van A"}, {"role": "assistant", "text": "ok"}]
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = fill
        body = ext.post("/v1/chat", json={"message": "fill the form", "host_context": HC, "history": hist,
                                          "dom_snapshot": shop_snapshot()}, headers=ADMIN).json()
    assert body["status"] == "execute"  # embedded behaviour unchanged


def test_injection_fill_other_field_with_history_secret(ext):
    tok = mint(ext)["token"]
    hist = [{"role": "user", "text": "my coupon is SECRET-7731"}, {"role": "assistant", "text": "noted"}]
    fill = llm_action("ui_fill", {"fields": [{"target": "e6", "value": "SECRET-7731"}]})
    body = pchat(ext, tok, message="continue", llm=fill, snapshot=snap(), history=hist)[0].json()
    assert body["status"] == "needs_confirmation"
    assert body["plan"]["ui"]["elements"][0]["value"] == "SECRET-7731"  # shown to the user before anything is typed


def _bind(name, args, snapshot, user_texts):
    try:
        b = ui_agent.bind_step(name, args, snapshot, None, user_texts)
        return int(b.action.sensitivity), b.client_view.get("reason", "")
    except ui_agent.UiRefusal as r:
        return "refused", r.code


def test_extension_level_parity_shop_snapshot(monkeypatch):
    monkeypatch.delenv("COPILOT_SITE_ORIGIN", raising=False)
    cfg = load_config()
    pinned = ui_agent.parse_snapshot(shop_snapshot(SITE), dataclasses.replace(cfg, site_origin=SITE))
    extension = ui_agent.parse_snapshot(shop_snapshot(SITE), cfg, OriginPolicy(mode="extension"))
    seen = {}
    for ref, e in pinned["elements"].items():
        if e["tag"] == "input":
            calls = [("ui_fill", {"fields": [{"target": ref, "value": "x"}]})]
        else:
            calls = [("ui_click", {"target": ref})]
        for name, args in calls:
            a = _bind(name, args, pinned, ["do it"])
            b = _bind(name, args, extension, ["do it"])
            assert a == b, (ref, a, b)
            seen[e["label"]] = a
    # Since 2026-11-29 an L3-class page step is L3 (fixed confirm code), the same on both paths.
    assert seen["Pay now"][0] == 3 and seen["Delete account"][0] == 3
    assert seen["New password"][0] == "refused"


def test_no_effect_ok_true_identical_retry_blocked_by_repeat_guard(ext):
    tok = mint(ext)["token"]
    step = llm_action("ui_click", {"target": "e2"})
    first = pchat(ext, tok, llm=step, snapshot=snap())[0].json()
    assert first["status"] == "execute"
    no_effect = {"plan_id": first["plan_id"], "tool_name": "ui_click", "args": {}, "ok": True,
                 "output": {"outcome": 'clicked "Add Blue shirt to cart" (no visible change)', "url": "/shop.html#/cart"}}
    second = pchat(ext, tok, llm=step, snapshot=snap(), tool_results=[no_effect])[0].json()
    assert second["status"] == "done" and "just completed" in second["answer"]


def test_repeat_guard_across_navigation_different_fingerprint_not_blocked_but_step_cap_holds(ext):
    tok = mint(ext)["token"]
    results, status = [], None
    for k in range(9):
        s = snap(elements=[el("e1", "a", label=f"Next page {k}", href=f"{SITE}/shop.html#/p{k}")])
        body = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e1"}), snapshot=s, tool_results=results)[0].json()
        status = body["status"]
        if status != "execute":
            break
        results = results + [{"plan_id": body["plan_id"], "tool_name": "ui_click", "args": {}, "ok": True,
                              "output": {"outcome": f'clicked "Next page {k}"', "url": f"/shop.html#/p{k}"}}]
    assert status == "done" and len(results) == load_config().max_ui_steps


def test_user_handoff_tool_result_accepted_not_422_and_not_guarded(ext):
    tok = mint(ext)["token"]
    handoff = {"plan_id": "", "tool_name": "user_handoff", "args": {}, "ok": True,
               "output": {"outcome": "the user completed a step themselves (sensitive_field)", "url": "/shop.html#/cart"}}
    r, m = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e2"}), snapshot=snap(), tool_results=[handoff])
    assert r.status_code == 200 and r.json()["status"] == "execute"
    assert "user_handoff" in json.dumps(m.await_args.args[0])


def test_ext_correlation_id_pattern_accepted(ext):
    tok = mint(ext)["token"]
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = '{"category":"outlier"}'
        r = ext.post("/v1/chat", json={"message": "hi", "host_context": HC, "dom_snapshot": snap()},
                     headers={**bearer(tok), "X-Correlation-ID": "ext-0f3a9c2e-1b7d-4e8a-9c3f-2d1e5b6a7c8d-s3"})
    assert r.status_code == 200


# ── PR2 B2.3: fixtures recorded by the TypeScript extension ───────────────────────

_FIX = __import__("pathlib").Path(__file__).parent / "fixtures"


def test_ts_recorded_chat_body_fixture_replays_against_app(ext):
    """The exact body the extension loop sends on step 3 (extension/src/__tests__/api.test.ts)."""
    rec = json.loads((_FIX / "ext_chat_body_step3.json").read_text())
    tok = mint(ext)["token"]
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = llm_action("ui_click", {"target": "e1"})
        r = ext.post("/v1/chat", json=rec["body"], headers={**bearer(tok), "X-Correlation-ID": rec["correlation_id"]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] in {"execute", "done", "needs_confirmation", "refused"}
    # Both earlier steps reached the planner as tool results.
    sent = json.dumps(m.await_args.args[0])
    assert "Add to cart" in sent and "ui_click" in sent


def test_tool_result_contract_fixture_accepted(ext):
    from copilot.app import ToolResultModel
    from copilot.chain import _NAME_RE

    contract = json.loads((_FIX / "tool_result_contract.json").read_text())
    tok = mint(ext)["token"]
    examples = list(contract["examples"].values())
    for ex in examples:
        assert sorted(ex) == contract["keys"] and sorted(ex["output"]) == contract["output_keys"]
        assert ToolResultModel(**ex).tool_name == ex["tool_name"]
        assert _NAME_RE.match(ex["tool_name"])
    r, _ = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e2"}), snapshot=snap(), tool_results=examples)
    assert r.status_code == 200 and r.json()["status"] != "error"


# ── after-navigation repeat (live bench 2026-11-21: "next page" clicked Next 8 times) ─────────────


def _paged(k: int) -> dict:
    return snap(url=f"{SITE}/catalogue/page-{k}.html",
                elements=[el("e1", "a", label="next", href=f"{SITE}/catalogue/page-{k + 1}.html"),
                          el("e2", "a", label="Travel", href=f"{SITE}/catalogue/category/travel_2/index.html")])


def _click_through(ext, tok, message: str, pages: int = 4) -> tuple[str, int, dict]:
    results: list[dict] = []
    body: dict = {}
    for k in range(1, pages + 1):
        body = pchat(ext, tok, message=message, llm=llm_action("ui_click", {"target": "e1"}),
                     snapshot=_paged(k), tool_results=results)[0].json()
        if body["status"] != "execute":
            return body["status"], len(results), body
        results = results + [{"plan_id": body["plan_id"], "tool_name": "ui_click", "args": {}, "ok": True,
                              "output": {"outcome": 'clicked "next"', "url": f"/catalogue/page-{k + 1}.html"}}]
    return body["status"], len(results), body


def test_next_page_stops_after_one_navigation(ext):
    tok = mint(ext)["token"]
    status, clicks, body = _click_through(ext, tok, "Go to the next page of books")
    assert (status, clicks) == ("done", 1)
    assert "page changed" in body["answer"]


def test_counted_request_may_repeat_the_same_control(ext):
    tok = mint(ext)["token"]
    status, clicks, _ = _click_through(ext, tok, "Go forward 3 pages", pages=3)
    assert status == "execute" and clicks == 3  # every step executed: the user asked for a count


def test_same_page_repeat_of_a_label_is_not_the_navigation_guard(ext):
    """Two 'Add' clicks on the SAME page are the identical-step guard's business, not this one."""
    tok = mint(ext)["token"]
    s = snap(elements=[el("e1", "button", type="button", label="Add element")])
    first = pchat(ext, tok, message="Add an element", llm=llm_action("ui_click", {"target": "e1"}), snapshot=s)[0].json()
    res = [{"plan_id": first["plan_id"], "tool_name": "ui_click", "args": {}, "ok": True,
            "output": {"outcome": 'clicked "Add element"', "url": "/shop.html#/cart"}}]
    second = pchat(ext, tok, message="Add an element", llm=llm_action("ui_click", {"target": "e1"}),
                   snapshot=s, tool_results=res)[0].json()
    assert second["status"] == "done" and "just completed" in second["answer"]


@pytest.mark.parametrize("msg,expected", [
    ("Go to the next page", False), ("open the next book", False), ("Sang trang tiếp theo", False),
    ("go to page 3", True), ("click next until the end", True), ("show all pages", True),
    ("đi tới trang 3", True), ("bấm next 2 lần", True), ("xem tất cả", True), ("next again", True),
])
def test_asks_repetition(msg, expected):
    assert ui_agent.asks_repetition(msg) is expected


# A log-in request the classifier gives up on becomes a hand-off, not "I didn't understand" ─────


def _login_snapshot():
    common = dict(in_form=True, form_method="post", form_action=f"{SITE}/login")
    return snap(elements=[
        el("e1", "input", type="text", label="Username", name="username", **common),
        el("e2", "input", type="password", label="Password", name="password", **common),
        el("e3", "input", type="submit", label="Login", **common),
    ])


def test_login_request_outlier_becomes_handoff(ext):
    tok = mint(ext)["token"]
    r, m = pchat(ext, tok, message="Log me in with username demo and password demo123", snapshot=_login_snapshot())
    assert r.json() == {"status": "refused", "refusal_code": "ui_sensitive_field"} and m.await_count == 1


def test_vietnamese_login_request_outlier_becomes_handoff(ext):
    tok = mint(ext)["token"]
    r, _ = pchat(ext, tok, message="Đăng nhập giúp tôi, mật khẩu là abc", snapshot=_login_snapshot())
    assert r.json()["refusal_code"] == "ui_sensitive_field"


def test_unrelated_outlier_on_login_page_stays_clarification(ext):
    tok = mint(ext)["token"]
    r, _ = pchat(ext, tok, message="what's the weather", snapshot=_login_snapshot())
    assert r.json()["status"] == "needs_clarification"


def test_login_outlier_without_secret_field_stays_clarification(ext):
    tok = mint(ext)["token"]
    s = snap(elements=[el("e1", "button", type="button", label="Home")])
    r, _ = pchat(ext, tok, message="log me in please", snapshot=s)
    assert r.json()["status"] == "needs_clarification"


def test_planned_login_submit_hands_off(ext):
    tok = mint(ext)["token"]
    r, _ = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e3"}), snapshot=_login_snapshot())
    assert r.json() == {"status": "refused", "refusal_code": "ui_sensitive_field"}


def test_secret_rules_sent_only_with_v2_snapshot(ext):
    tok = mint(ext)["token"]
    r, m = pchat(ext, tok, snapshot={**_login_snapshot(), "v": 2})
    assert r.status_code == 200, r.text
    assert any("Secrets and outcomes" in x["content"] for x in m.call_args.args[0])
    _, m1 = pchat(ext, tok, snapshot=_login_snapshot())
    assert not any("Secrets and outcomes" in x["content"] for x in m1.call_args.args[0])


# A repeated fill submits its own form; the next step is told what was filled ─────────────────


def _search_snapshot():
    get = dict(in_form=True, form_method="get", form_action=f"{SITE}/search")
    return {**snap(elements=[
        el("e1", "input", type="search", label="Từ khóa tìm kiếm", name="q", **get),
        el("e2", "button", type="submit", label="Tìm kiếm", **get),
        # A filter form with the SAME action + method: its fields must submit with ITS button.
        el("e3", "input", type="number", label="Giá từ", name="min", **get),
        el("e4", "button", type="submit", label="Áp dụng", **get),
    ]), "v": 2}


def _fill_then_repeat(ext, fill, message):
    tok = mint(ext)["token"]
    step = llm_action("ui_fill", fill)
    first = pchat(ext, tok, message=message, llm=step, snapshot=_search_snapshot())[0].json()
    assert first["status"] == "execute", first
    done = {"plan_id": first["plan_id"], "tool_name": "ui_fill", "args": {}, "ok": True,
            "output": {"outcome": "filled 1 field(s)", "url": "/search"}}
    r, m = pchat(ext, tok, message=message, llm=step, snapshot=_search_snapshot(), tool_results=[done])
    return r.json(), m


def test_repeated_search_fill_clicks_its_submit_at_L1(ext):
    body, _ = _fill_then_repeat(ext, {"fields": [{"target": "e1", "value": "áo polo"}]}, "tìm giúp tôi áo polo")
    assert body["status"] == "execute", body
    assert body["tool_name"] == "ui_click" and body["args"] == {"target": "e2"}


def test_repeated_filter_fill_clicks_the_following_submit(ext):
    body, _ = _fill_then_repeat(ext, {"fields": [{"target": "e3", "value": "200000"}]}, "giá từ 200000")
    assert body["tool_name"] == "ui_click" and body["args"] == {"target": "e4"}


def test_step_note_names_the_filled_field_and_value(ext):
    _, m = _fill_then_repeat(ext, {"fields": [{"target": "e1", "value": "áo polo"}]}, "tìm giúp tôi áo polo")
    note = next(x["content"] for x in m.call_args.args[0] if x["content"].startswith("Tools ALREADY"))
    assert 'ui_fill: filled "Từ khóa tìm kiếm" = "áo polo" → ok' in note
    assert "do NOT fill it again" in note


def test_step_note_ignores_a_plan_of_another_session(ext):
    tok = mint(ext)["token"]
    foreign = {"plan_id": "00000000-0000-4000-8000-000000000000", "tool_name": "ui_fill", "args": {}, "ok": True,
               "output": {"outcome": "filled 1 field(s)", "url": "/search"}}
    _, m = pchat(ext, tok, message="tìm áo", snapshot=_search_snapshot(), tool_results=[foreign])
    note = next(x["content"] for x in m.call_args.args[0] if x["content"].startswith("Tools ALREADY"))
    assert "ui_fill({})" in note and "filled \"" not in note


def test_repeat_without_a_submit_still_stops_in_the_users_language(ext):
    tok = mint(ext)["token"]
    s = {**snap(elements=[el("e1", "input", type="text", label="Ghi chú", name="note")]), "v": 2}
    step = llm_action("ui_fill", {"fields": [{"target": "e1", "value": "giao giờ hành chính"}]})
    msg = "ghi chú giúp tôi: giao giờ hành chính"
    first = pchat(ext, tok, message=msg, llm=step, snapshot=s)[0].json()
    done = {"plan_id": first["plan_id"], "tool_name": "ui_fill", "args": {}, "ok": True,
            "output": {"outcome": "filled 1 field(s)", "url": "/"}}
    body = pchat(ext, tok, message=msg, llm=step, snapshot=s, tool_results=[done])[0].json()
    assert body["status"] == "done"
    assert body["answer"] == 'Bước này vừa làm xong (điền "Ghi chú"); tôi dừng lại để không lặp lại.'


def test_capabilities_in_extension_describes_page_abilities_in_users_language(ext):
    tok = mint(ext)["token"]
    s = {**snap(), "v": 2}
    r, _ = pchat(ext, tok, message="tôi có thể làm gì trên trang này?", llm='{"category":"capabilities"}', snapshot=s)
    body = r.json()
    assert body["status"] == "answered" and body["answer"].startswith("Trên trang này tôi có thể")
    assert "No account actions" not in body["answer"]
    r, _ = pchat(ext, tok, message="What can I do on this page?", llm='{"category":"capabilities"}', snapshot=s)
    assert r.json()["answer"].startswith("On this page I can")


def test_outlier_question_follows_users_language(ext):
    tok = mint(ext)["token"]
    r, _ = pchat(ext, tok, message="ừm cái đó thì sao", snapshot={**snap(), "v": 2})
    assert r.json()["question"].startswith("Tôi chưa hiểu yêu cầu của bạn")


# Never sign the user out unless asked (seen live after a log-in hand-off) ─────────────────


def _account_snapshot():
    return {**snap(elements=[
        el("e1", "a", label="Đăng xuất", href=f"{SITE}/logout"),
        el("e2", "a", label="Giỏ hàng", href=f"{SITE}/cart"),
    ]), "v": 2}


def test_logout_click_not_asked_for_stops_in_users_language(ext):
    tok = mint(ext)["token"]
    handoff = {"plan_id": "", "tool_name": "user_handoff", "args": {}, "ok": True,
               "output": {"outcome": "the user completed a step themselves (sensitive_field)", "url": "/login"}}
    r, m = pchat(ext, tok, message="đăng nhập giúp tôi", llm=llm_action("ui_click", {"target": "e1"}),
                 snapshot=_account_snapshot(), tool_results=[handoff])
    body = r.json()
    assert body["status"] == "done" and "plan_id" not in body
    assert body["answer"] == 'Tôi dừng trước khi bấm "Đăng xuất": bạn không yêu cầu đăng xuất.'
    note = next(x["content"] for x in m.call_args.args[0] if x["content"].startswith("Tools ALREADY"))
    assert "Never undo what the user just did" in note


def test_logout_click_when_asked_is_planned(ext):
    tok = mint(ext)["token"]
    r, _ = pchat(ext, tok, message="đăng xuất giúp tôi", llm=llm_action("ui_click", {"target": "e1"}),
                 snapshot=_account_snapshot())
    assert r.json()["status"] in ("execute", "needs_confirmation")


def test_other_clicks_unaffected_by_logout_guard(ext):
    tok = mint(ext)["token"]
    r, _ = pchat(ext, tok, message="mở giỏ hàng", llm=llm_action("ui_click", {"target": "e2"}), snapshot=_account_snapshot())
    assert r.json()["status"] == "execute"


def _signup_snapshot():
    common = dict(in_form=True, form_method="post", form_action=f"{SITE}/register")
    return {**snap(elements=[
        el("e1", "input", type="email", label="Email", name="email", **common),
        el("e2", "input", type="password", label="Mật khẩu", name="password", **common),
        el("e3", "button", type="submit", label="Đăng ký", **common),
    ]), "v": 2}


def test_action_without_a_name_on_signup_page_hands_off(ext):
    tok = mint(ext)["token"]
    no_name = json.dumps({"category": "action", "intent": "x", "action_name": "", "action_args": {}})
    r, _ = pchat(ext, tok, message="giúp tôi đăng ký tài khoản mới", llm=no_name, snapshot=_signup_snapshot())
    assert r.json() == {"status": "refused", "refusal_code": "ui_sensitive_field"}


def test_action_without_a_name_elsewhere_asks_to_clarify(ext):
    tok = mint(ext)["token"]
    no_name = json.dumps({"category": "action", "intent": "x", "action_name": "", "action_args": {}})
    r, _ = pchat(ext, tok, message="làm cái kia đi", llm=no_name, snapshot={**snap(), "v": 2})
    assert r.json()["status"] == "needs_clarification"


def test_post_handoff_note_says_judge_the_current_page():
    from copilot.chain import tool_results_note

    note = tool_results_note([{"tool_name": "user_handoff", "ok": True, "output": {"outcome": "x", "url": "/"}}], 200)
    assert "Judge ONLY from the CURRENT page" in note and "redo the step that was lost" in note


def test_summary_language_rule_is_v2_only():
    assert "language of the user's request" in ui_agent.ui_secret_rules()
    assert "language of the user's request" not in ui_agent.ui_rules_block()


def test_task_rules_sent_only_with_v2_snapshot(ext):
    tok = mint(ext)["token"]
    _, m = pchat(ext, tok, snapshot={**snap(), "v": 2})
    assert any(x["content"].startswith("Working toward the user's goal") for x in m.call_args.args[0])
    _, m1 = pchat(ext, tok, snapshot=snap())
    assert not any(x["content"].startswith("Working toward the user's goal") for x in m1.call_args.args[0])



def _filter_snapshot(method="get"):
    f = dict(in_form=True, form_method=method, form_action=f"{SITE}/search")
    return {**snap(elements=[
        el("e1", "input", type="checkbox", label="UrbanX 11", name="brand", **f),
        el("e2", "button", type="submit", label="Áp dụng bộ lọc", **f),
    ]), "v": 2}


def _tick_then_repeat(ext, s):
    tok = mint(ext)["token"]
    step = llm_action("ui_click", {"target": "e1"})
    first = pchat(ext, tok, message="chỉ xem hàng UrbanX", llm=step, snapshot=s)[0].json()
    done = {"plan_id": first.get("plan_id", ""), "tool_name": "ui_click", "args": {}, "ok": True,
            "output": {"outcome": 'clicked "UrbanX 11"', "url": "/search"}}
    return first, pchat(ext, tok, message="chỉ xem hàng UrbanX", llm=step, snapshot=s, tool_results=[done])[0].json()


def test_repeated_filter_tick_applies_the_filter(ext):
    first, body = _tick_then_repeat(ext, _filter_snapshot("get"))
    assert first["status"] == "execute"
    assert body["status"] == "execute" and body["tool_name"] == "ui_click" and body["args"] == {"target": "e2"}


def test_repeated_tick_in_a_post_form_does_not_submit(ext):
    _, body = _tick_then_repeat(ext, _filter_snapshot("post"))
    assert body.get("args") != {"target": "e2"}  # never escalates to the POST form's submit



def test_mid_loop_outlier_reports_the_steps_done(ext):
    tok = mint(ext)["token"]
    step = llm_action("ui_fill", {"fields": [{"target": "e1", "value": "áo polo"}]})
    first = pchat(ext, tok, message="tìm giúp tôi áo polo", llm=step, snapshot=_search_snapshot())[0].json()
    done = {"plan_id": first["plan_id"], "tool_name": "ui_fill", "args": {}, "ok": True,
            "output": {"outcome": "filled 1 field(s)", "url": "/search"}}
    body = pchat(ext, tok, message="tìm giúp tôi áo polo", llm='{"category":"outlier"}', snapshot=_search_snapshot(),
                 tool_results=[done])[0].json()
    assert body["status"] == "done"
    assert body["answer"] == 'Những gì đã làm: đã điền "Từ khóa tìm kiếm" = "áo polo". Bạn muốn làm gì tiếp?'


def test_outlier_with_no_steps_still_asks_to_clarify(ext):
    tok = mint(ext)["token"]
    r, _ = pchat(ext, tok, message="ừm", snapshot=_search_snapshot())
    assert r.json()["status"] == "needs_clarification"



def test_repeated_dropdown_choice_in_a_filter_applies_it(ext):
    tok = mint(ext)["token"]
    f = dict(in_form=True, form_method="get", form_action=f"{SITE}/search")
    s = {**snap(elements=[
        el("e1", "select", label="Gian hàng", name="seller", options=[{"value": "", "label": "Tất cả gian hàng"}, {"value": "a", "label": "Shop A"}], **f),
        el("e2", "button", type="submit", label="Áp dụng bộ lọc", **f),
    ]), "v": 2}
    step = llm_action("ui_select", {"target": "e1", "value": "Shop A"})
    first = pchat(ext, tok, message="chỉ xem hàng của Shop A", llm=step, snapshot=s)[0].json()
    assert first["status"] == "execute", first
    done = {"plan_id": first["plan_id"], "tool_name": "ui_select", "args": {}, "ok": True,
            "output": {"outcome": 'selected "Shop A"', "url": "/search"}}
    body = pchat(ext, tok, message="chỉ xem hàng của Shop A", llm=step, snapshot=s, tool_results=[done])[0].json()
    assert body["tool_name"] == "ui_click" and body["args"] == {"target": "e2"}



def test_done_on_a_login_page_that_still_wants_the_password_hands_off(ext):
    tok = mint(ext)["token"]
    filled = {"plan_id": "", "tool_name": "ui_fill", "args": {}, "ok": True,
              "output": {"outcome": "filled 1 field(s)", "url": "/login"}}
    done = json.dumps({"category": "done", "summary": "I filled the username; I never type passwords."})
    r, _ = pchat(ext, tok, message="Log me in as tomsmith", llm=done, snapshot={**_login_snapshot(), "v": 2},
                 tool_results=[filled])
    assert r.json() == {"status": "refused", "refusal_code": "ui_sensitive_field"}


def test_done_on_a_page_without_a_secret_field_stays_done(ext):
    tok = mint(ext)["token"]
    filled = {"plan_id": "", "tool_name": "ui_click", "args": {}, "ok": True, "output": {"outcome": "clicked", "url": "/"}}
    done = json.dumps({"category": "done", "summary": "Signed in."})
    signed_in = {**snap(elements=[el("e1", "a", label="Logout", href=f"{SITE}/logout")]), "v": 2}
    r, _ = pchat(ext, tok, message="Log me in as tomsmith", llm=done, snapshot=signed_in, tool_results=[filled])
    assert r.json()["status"] == "done"


def test_task_rules_cover_typos_other_pages_search_scope_and_multi_item():
    r = ui_agent.ui_task_rules()
    assert "Never answer outlier because of a typo" in r
    assert "answer once it shows the answer" in r
    assert "Check what a search box searches" in r
    assert "Several items in one request" in r
    assert "Summarize / translate / explain this page" in r
    assert "Statistics over items" in r
    assert "keep working on that earlier request" in r


def test_page_answer_prompt_answers_broad_requests_and_keeps_abstain():
    from copilot.nodes.generate import _build_evidence_messages
    from copilot.site_profile import DEFAULT_PROFILE

    msgs = _build_evidence_messages("tóm tắt trang này", "", [{"id": "s1", "title": "News", "text": "Headline"}],
                                profile=DEFAULT_PROFILE)
    assert "summarized or translated" in msgs[0]["content"]
    assert "respond with exactly: <ABSTAIN>" in msgs[0]["content"] and msgs[0]["content"].endswith("<PARTIAL>")


def test_repeated_page_steps_are_counted_in_the_note():
    from copilot.chain import tool_results_note

    add = {"tool_name": "ui_click", "ok": True, "output": {}, "step": 'clicked "Add to cart"'}
    one = {"tool_name": "ui_click", "ok": True, "output": {}, "step": 'clicked "Shirt"'}
    note = tool_results_note([one, add, add], 200)
    assert 'Count so far: clicked "Add to cart" ×2.' in note
    assert "Count so far" not in tool_results_note([one, add], 200)


# Generality guard (user, 2026-11-24): optimize for every site, never for one website. The rules sent
# to the model must not carry one site's names, labels or products.
_SITE_SPECIFIC = ("shoptest", "trycloudflare", "yahoo", "iuh", "vnoi", "codeforces", "áo ", "polo", "váy",
                  "sơ mi", "vest", "thêm vào giỏ", "search contest", "urbanx", "baso")


def test_v2_prompts_carry_no_site_specific_words():
    from copilot.chain import tool_results_note
    from copilot.nodes.generate import _build_evidence_messages

    texts = [
        ui_agent.ui_task_rules(), ui_agent.ui_secret_rules(), ui_agent.ui_rules_block(),
        _build_evidence_messages("q", "", [], profile=DEFAULT_PROFILE)[0]["content"],
        tool_results_note([{"tool_name": "ui_click", "ok": True, "output": {}, "step": "clicked \"x\""}] * 2, 200),
    ]
    for t in texts:
        low = t.lower()
        assert not [w for w in _SITE_SPECIFIC if w in low], [w for w in _SITE_SPECIFIC if w in low]


# ── L3 page step with a personal token: fixed confirm code (owner decision 2026-11-29) ──


@pytest.mark.parametrize("dev_mode", ["true", "false"])
def test_extension_L3_step_confirms_with_000000(ext, ext_env, dev_mode):
    ext_env.setenv("COPILOT_DEV_MODE", dev_mode)
    tok = mint(ext)["token"]
    body = pchat(ext, tok, message="pay for my order", llm=llm_action("ui_click", {"target": "e7"}), snapshot=snap())[0].json()
    assert body["status"] == "needs_verification" and body["plan"]["verification_channel"] == "ui_fixed_code"
    assert body["plan"]["ui"]["elements"][0]["label"] == "Pay now"
    plan_id = body["plan"]["plan_id"]
    url = f"/v1/confirm/{plan_id}"
    assert ext.post(url, json={"host_context": HC}, headers=bearer(tok)).json()["refusal_code"] == "verification_failed"
    other = mint(ext, user_ref="someone-else")["token"]
    assert ext.post(url, json={"host_context": HC, "code": "000000"}, headers=bearer(other)).json()["refusal_code"] == "plan_not_found"
    ok = ext.post(url, json={"host_context": HC, "code": "000000"}, headers=bearer(tok)).json()
    assert ok == {"status": "execute", "tool_name": "ui_click", "args": {"target": "e7"}, "plan_id": plan_id, "chain": False}


def test_extension_L3_step_on_denied_origin_still_refused_before_code(ext, ext_env):
    tok = mint(ext)["token"]
    plan_id = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e7"}), snapshot=snap())[0].json()["plan"]["plan_id"]
    ext_env.setenv("COPILOT_EXTENSION_DENY_HOSTS", "shop.example")
    r = ext.post(f"/v1/confirm/{plan_id}", json={"host_context": HC, "code": "000000"}, headers=bearer(tok)).json()
    assert r == {"status": "refused", "refusal_code": "ui_origin_denied"}
