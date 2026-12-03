"""Keep going when the page does not (fully) answer: nodes/explore.py (WebVoyager failures, 2026-12-03)."""

import json
from unittest.mock import AsyncMock, patch

import pytest

from copilot.i18n import localize
from copilot.nodes.answer_plan import PAGE_ABSTAIN_ANSWER
from copilot.nodes.explore import EXPLORE_MAX

from tests.test_answer_plan import SITE, _no_kb, contest_page, q  # noqa: F401
from tests.test_extension_auth import bearer, ext, ext_env, mint  # noqa: F401
from tests.test_ui_chat import HC, el, llm_action

OPEN = llm_action("ui_click", {"target": "e1"})
Q = json.dumps(q())


def chat(client, message, replies, page=None, results=()):
    tok = mint(client)["token"]
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.side_effect = replies
        r = client.post("/v1/chat", headers=bearer(tok), json={
            "message": message, "host_context": HC, "dom_snapshot": page or contest_page(), "tool_results": list(results)})
    assert r.status_code == 200, r.text
    return r.json(), m


def long_page():
    """A page whose text was cut to fit: only then can a second read bring something new."""
    return contest_page(main_text=[{"id": "s1", "heading": "", "text": "A contest."}, {"id": "s2", "heading": "Schedule", "text": "Starts 10/02/2026 …"}])


def moved(n=1, **output):
    return [{"plan_id": "", "tool_name": "ui_click", "args": {}, "ok": True,
             "output": {"outcome": "clicked", "url": f"/p{i}", **output}} for i in range(n)]


def test_not_on_this_page_opens_the_link_that_leads_to_it(ext):
    body, m = chat(ext, "how many problems are there?", [Q, "<ABSTAIN>", OPEN])
    assert body["status"] == "execute" and body["args"] == {"target": "e1"} and body["explore"] is True
    assert "found" not in body and m.await_count == 3


def test_half_an_answer_travels_with_the_step(ext):
    body, _ = chat(ext, "when does it start and how many problems?", [Q, "It starts on 10/02/2026 [s2].\n<PARTIAL>", OPEN])
    assert body["status"] == "execute" and body["found"] == "It starts on 10/02/2026 [s2]."


def test_what_was_found_earlier_is_evidence_on_the_next_page(ext):
    body, m = chat(ext, "when does it start and how many problems?", [Q, "10/02/2026 [n1], 12 problems [s3]."],
                   results=moved(found="It starts on 10/02/2026 [s2].", explore=True))
    sent = m.await_args_list[1].args[0][1]["content"]
    assert "[n1] (Found on an earlier page of this request) It starts on 10/02/2026.\n" in sent + "\n"
    assert body["status"] == "answered" and body["answer"] == "10/02/2026 [n1], 12 problems [s3]."


def test_no_step_found_gives_the_half_answer_without_the_marker(ext):
    body, m = chat(ext, "when, and how many problems?", [Q, "It starts on 10/02/2026 [s2].\n<PARTIAL>", Q])
    assert m.await_count == 3
    assert body["status"] == "answered" and body["answer"] == "It starts on 10/02/2026 [s2]."
    assert [c["id"] for c in body["citations"]] == ["s2"]


def test_nothing_found_and_no_step_is_the_plain_abstain(ext):
    body, m = chat(ext, "what is the prize?", [Q, "<ABSTAIN>", json.dumps({"category": "outlier"})])
    assert body["answer"] == PAGE_ABSTAIN_ANSWER and m.await_count == 3


@pytest.mark.parametrize("target", ["e3", "e4", "e99"])  # leaves the site, deletes something, not on the page
def test_exploring_never_ends_in_a_card_or_a_refusal(ext, target):
    bad = llm_action("ui_click", {"target": target})
    body, _ = chat(ext, "what is the prize?", [Q, "<ABSTAIN>", bad, bad])
    assert body["status"] == "answered" and body["answer"] == PAGE_ABSTAIN_ANSWER and "plan" not in body


@pytest.mark.parametrize("message", ["does this page mention a prize?", "trang này có nói giải thưởng không?", "bài viết này của ai?"])
def test_a_question_about_this_page_stays_on_it(ext, message):
    body, m = chat(ext, message, [Q, "<ABSTAIN>"])
    assert body["answer"] == localize(PAGE_ABSTAIN_ANSWER, message) and m.await_count == 2


def test_a_question_about_the_selection_stays_on_the_page(ext):
    body, m = chat(ext, "who wrote it?", [Q, "<ABSTAIN>"], page=contest_page(selection="some text"))
    assert body["answer"] == PAGE_ABSTAIN_ANSWER and m.await_count == 2


def test_exploring_is_limited_per_turn_and_by_the_step_cap(ext):
    for results in (moved(EXPLORE_MAX, explore=True), moved(7)):
        body, m = chat(ext, "what is the prize?", [Q, "<ABSTAIN>"], results=results)
        assert body["answer"] == PAGE_ABSTAIN_ANSWER and m.await_count == 2


def test_reread_comes_first_and_keeps_the_half_answer(ext):
    plan = json.dumps(q({"standalone_query": "x", "page_query": "entry fee", "steps": [{"source": "page", "query": ""}]}))
    body, _ = chat(ext, "start and fee?", [plan, "Starts 10/02/2026 [s2].\n<PARTIAL>"], page=long_page())
    assert body == {"status": "reread", "query": "entry fee", "found": "Starts 10/02/2026 [s2]."}


def test_v1_widget_results_cannot_carry_notes():
    from copilot.chain import sanitize_tool_results

    raw = [{"tool_name": "ui_click", "output": {"outcome": "x", "url": "/", "found": "F", "explore": True}}]
    v1, v2 = sanitize_tool_results(raw, widget=True)[0], sanitize_tool_results(raw, widget=True, notes=True)[0]
    assert v1["output"] == {"outcome": "x", "url": "/"} and "explore" not in v1
    assert v2["output"]["found"] == "F" and v2["explore"] is True
    long = sanitize_tool_results([{"tool_name": "t", "output": {"found": "y" * 5000}}], widget=True, notes=True)[0]
    assert len(long["output"]["found"]) <= 1000


# ── steps after which the loop used to give up ────────────────────────────────


def _after_click(client, replies, message="teams with equal wins and losses?"):
    tok = mint(client)["token"]
    page = contest_page(elements=[el("e1", "button", type="button", label="Standings"), el("e2", "a", label="East", href=f"{SITE}/east")])

    def post(sent, results):
        with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
            m.side_effect = sent
            return client.post("/v1/chat", headers=bearer(tok), json={
                "message": message, "host_context": HC, "dom_snapshot": page, "tool_results": results}).json()

    first = post([OPEN], [])
    assert first["status"] == "execute"
    return post(replies, [{"plan_id": first["plan_id"], "tool_name": "ui_click", "args": {}, "ok": True,
                           "output": {"outcome": 'clicked "Standings"', "url": "/contests/42"}}])


def test_the_same_click_again_is_asked_once_for_something_else(ext):
    body = _after_click(ext, [OPEN, llm_action("ui_click", {"target": "e2"})])
    assert body["status"] == "execute" and body["args"] == {"target": "e2"}


def test_the_same_click_twice_still_stops(ext):
    body = _after_click(ext, [OPEN, OPEN, "<ABSTAIN>"])
    assert "just completed" in body["answer"]


def test_giving_up_mid_loop_is_asked_once_for_a_step_then_answers_from_the_page(ext):
    out = json.dumps({"category": "outlier"})
    assert _after_click(ext, [out, llm_action("ui_click", {"target": "e2"})])["args"] == {"target": "e2"}
    assert _after_click(ext, [out, out, "Teams of 3 [s3]."])["answer"] == "Teams of 3 [s3]."


@pytest.mark.parametrize("answer,gap", [
    ("The page does not state how many quizzes there are.", True),
    ("The evidence only lists products [s9].", True),
    ("However, no rating value of 4.7 is given for it.", True),
    ("The results page is now loading.", True),
    ("Trang không nêu phí tham dự.", True),
    ("Trang này chỉ hiển thị lịch thi.", True),
    ("The course takes 4 hours and has 8 quizzes [s2].", False),
    ("Giá là 200.000đ, không gồm phí giao hàng [s1].", False),
    ("Refunds are not possible after 14 days [s4].", False),
])
def test_an_answer_that_says_something_is_missing(answer, gap):
    from copilot.nodes.explore import admits_gap

    assert admits_gap(answer) is gap


def test_done_that_admits_a_gap_takes_the_next_step(ext):
    done = json.dumps({"category": "done", "summary": "Opened the course. The page does not state the number of quizzes."})
    body, _ = chat(ext, "how many quizzes?", [done, OPEN], results=moved())
    assert body["status"] == "execute" and body["found"].startswith("Opened the course")
    body, _ = chat(ext, "how many quizzes?", [done, Q], results=moved())
    assert body["status"] == "answered" and body["answer"].startswith("Opened the course")


def test_a_wrong_tool_is_told_which_refs_fit(ext):
    page = contest_page(elements=[el("e1", "button", type="button", label="Search"),
                                  el("e2", "input", type="search", name="q", label="Search")])
    right = llm_action("ui_fill", {"fields": [{"target": "e2", "value": "gpt"}]})
    body, m = chat(ext, "find gpt", [llm_action("ui_fill", {"fields": [{"target": "e1", "value": "gpt"}]}), right], page=page)
    assert body["args"]["fields"][0]["target"] == "e2"
    assert "ui_fill fits: e2" in json.dumps(m.await_args_list[1].args[0])


def test_a_page_that_was_sent_whole_is_not_read_twice(ext):
    plan = json.dumps(q({"standalone_query": "x", "page_query": "entry fee", "steps": [{"source": "page", "query": ""}]}))
    body, _ = chat(ext, "what is the fee?", [plan, "<ABSTAIN>", OPEN])
    assert body["status"] == "execute" and body["explore"] is True


# ── model slips repaired without another call ─────────────────────────────────


def test_a_question_with_a_broken_plan_is_still_a_question(ext):
    broken = ('{"category": "question", "intent": "x", "answer_plan": {"referents": ["a" = "b"], '
              '"standalone_query": "How large is a team?", "page_query": "team size"}}')
    body, m = chat(ext, "team?", [broken, "Teams of 3 [s3]."])
    assert body["answer"] == "Teams of 3 [s3]." and m.await_count == 2
    assert "(Resolved: How large is a team?)" in m.await_args_list[1].args[0][1]["content"]


def test_typing_into_a_dropdown_chooses_the_option_and_choosing_in_a_text_field_types(ext):
    page = contest_page(elements=[
        el("e1", "select", name="area", label="Area", options=[{"value": "1", "label": "Physics"}, {"value": "2", "label": "Math"}]),
        el("e2", "input", type="search", name="q", label="Search")])
    body, m = chat(ext, "math papers", [llm_action("ui_fill", {"fields": [{"target": "e1", "value": "Math"}]})], page=page)
    assert (body["tool_name"], body["args"]) == ("ui_select", {"target": "e1", "value": "2"}) and m.await_count == 1
    body, _ = chat(ext, "math papers", [llm_action("ui_select", {"target": "e2", "value": "math"})], page=page)
    assert body["tool_name"] == "ui_fill" and body["args"]["fields"] == [{"target": "e2", "value": "math"}]


def test_exploring_may_type_other_search_words_after_a_card(ext):
    page = contest_page(elements=[el("e2", "input", type="search", name="q", label="Search")])
    fill = llm_action("ui_fill", {"fields": [{"target": "e2", "value": "award money"}]})
    body, _ = chat(ext, "what is the prize?", [Q, "<ABSTAIN>", fill], page=page)
    assert body["status"] == "needs_confirmation" and body["explore"] is True
    assert body["plan"]["ui"]["reason"] == "value_not_from_user" and body["plan"]["sensitivity"] == 2


@pytest.mark.parametrize("message,calls", [("how large is a team?", 3), ("translate this to Chinese", 2)])
def test_an_answer_in_the_wrong_script_is_asked_again(ext, message, calls):
    body, m = chat(ext, message, [Q, "每队三名学生，可以使用任何语言 [s3]。", "Teams of 3 [s3]."])
    assert m.await_count == calls
    if calls == 3:
        assert body["answer"] == "Teams of 3 [s3]."
