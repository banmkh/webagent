"""👎 feedback cases: per-step capture of what the agent saw, stored only on 👎 + context."""

import asyncio
import datetime as dt
from unittest.mock import AsyncMock, patch

from copilot import feedback_cases, trace
from copilot.accounts import InMemoryAccountStore

from tests.test_extension_auth import ADMIN, bearer, ext, ext_env, mint  # noqa: F401
from tests.test_ui_chat import HC, shop_snapshot

TURN = "ext-0f3a9c2e"
PAGE = {"v": 2, "url": "https://shop.example/cart", "title": "Cart", "sections": [{"heading": "Cart", "text": "2 items"}]}


def chat_step(c, tok, k=1, message="tìm áo, mật khẩu là hunter2", cid=None):
    body = {"message": message, "host_context": {**HC, "auth_token": "sekret-host-token"},
            "dom_snapshot": shop_snapshot()}
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = '{"category":"outlier"}'
        r = c.post("/v1/chat", json=body, headers={**bearer(tok), "X-Correlation-ID": cid or f"{TURN}-s{k}"})
    assert r.status_code == 200
    return r


def vote(c, tok, **kw):
    body = {"turn_id": TURN, "rating": "down", "reasons": [], "note": "", "origin": "https://shop.example",
            "outcome": "done", **kw}
    return c.post("/v1/ext/feedback", json=body, headers=bearer(tok))


def admin_rows(c):
    return c.get("/v1/admin/ext/feedback", headers=ADMIN).json()["feedback"]


def admin_case(c, user_ref, turn_id=TURN):
    return c.get("/v1/admin/ext/feedback/case", params={"user_ref": user_ref, "turn_id": turn_id}, headers=ADMIN)


def test_downvote_with_context_stores_steps_and_final_page(ext):
    tok = mint(ext)["token"]
    chat_step(ext, tok, 1)
    chat_step(ext, tok, 2, message="tiếp tục")
    assert vote(ext, tok, context=True, final_page=PAGE).status_code == 204
    row = admin_rows(ext)[0]
    assert row["has_case"] is True
    case = admin_case(ext, row["user_ref"]).json()
    assert [s["cid"] for s in case["steps"]] == [f"{TURN}-s1", f"{TURN}-s2"]
    first = case["steps"][0]
    # The stored request is a replayable /v1/chat body: message, page snapshot, no host auth.
    assert first["request"]["dom_snapshot"]["elements"] and first["request"]["message"].startswith("tìm áo")
    assert "auth_token" not in first["request"]["host_context"]
    assert first["result"]["status"]
    assert any(e["event"] == "node.classify" for e in first["events"])
    assert case["final_page"]["title"] == "Cart" and case["steps_missing"] is False
    import json
    blob = json.dumps(case, ensure_ascii=False)
    assert "hunter2" not in blob and "sekret-host-token" not in blob


def test_no_context_or_upvote_keeps_no_case(ext):
    tok = mint(ext)["token"]
    chat_step(ext, tok)
    assert vote(ext, tok).status_code == 204  # context not sent: no case
    assert admin_rows(ext)[0]["has_case"] is False
    vote(ext, tok, context=True)
    assert admin_rows(ext)[0]["has_case"] is True
    vote(ext, tok, context=False, reasons=["slow"])  # box unticked on Send: case dropped
    assert admin_rows(ext)[0]["has_case"] is False
    vote(ext, tok, context=True)
    vote(ext, tok, rating="up")
    row = admin_rows(ext)[0]
    assert row["has_case"] is False and admin_case(ext, row["user_ref"]).status_code == 404


def test_second_downvote_keeps_first_capture(ext):
    tok = mint(ext)["token"]
    chat_step(ext, tok)
    vote(ext, tok, context=True, final_page=PAGE)
    vote(ext, tok, context=True, reasons=["wrong_answer"], note="sai")  # the form's Send: no page
    case = admin_case(ext, admin_rows(ext)[0]["user_ref"]).json()
    assert case["final_page"]["title"] == "Cart" and len(case["steps"]) == 1


def test_case_without_buffered_steps_is_marked(ext):
    tok = mint(ext)["token"]
    vote(ext, tok, context=True, final_page=PAGE)  # e.g. the server restarted since the answer
    case = admin_case(ext, admin_rows(ext)[0]["user_ref"]).json()
    assert case["steps"] == [] and case["steps_missing"] is True and case["final_page"]


def test_other_users_turns_and_non_extension_cids_not_mixed(ext):
    a, b = mint(ext, "alice")["token"], mint(ext, "bob")["token"]
    chat_step(ext, a)
    chat_step(ext, b, cid="not-an-ext-cid")
    vote(ext, b, context=True)
    rows = admin_rows(ext)
    case = admin_case(ext, rows[0]["user_ref"]).json()
    assert case["steps"] == []  # b's turn has no steps; a's steps stay a's


def test_bad_final_page_rejected(ext):
    tok = mint(ext)["token"]
    assert vote(ext, tok, context=True, final_page="page").status_code == 400
    big = {"v": 2, "text": "x" * (feedback_cases.FINAL_PAGE_MAX_BYTES + 10)}
    assert vote(ext, tok, context=True, final_page=big).status_code == 400


def test_case_route_is_admin_only(ext):
    tok = mint(ext)["token"]
    r = ext.get("/v1/admin/ext/feedback/case", params={"user_ref": "x", "turn_id": TURN}, headers=bearer(tok))
    assert r.status_code == 401
    assert ext.get("/v1/admin/ext/feedback/case", params={"user_ref": "x", "turn_id": "bad"},
                   headers=ADMIN).status_code == 400


def test_collector_works_with_trace_off(monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "off")
    assert trace.enabled() is False
    tok = trace.case_start()
    assert trace.enabled() is True
    trace.event("llm.call", meta={"model": "m"}, full={"messages": [{"role": "user", "content": "token: abc123"}],
                                                       "authorization": "Bearer x"})
    events = trace.case_end(tok)
    assert trace.enabled() is False
    assert events[0]["event"] == "llm.call" and events[0]["messages"][0]["content"] == "token: [redacted]"
    assert events[0]["authorization"] == "[redacted]"


def test_turn_of():
    assert feedback_cases.turn_of("ext-ab12-s3") == ("ext-ab12", 3)
    assert feedback_cases.turn_of("ext-ab12") is None and feedback_cases.turn_of("") is None


def test_buffer_bounded_by_bytes_and_age():
    buf = feedback_cases.CaseBuffer(ttl_s=3600, max_bytes=3000)
    step = feedback_cases.build_step("ext-a-s1", {"message": "x" * 1000}, None, [])
    buf.add("u", "ext-a", step)
    buf.add("u", "ext-b", step)
    buf.add("u", "ext-c", step)  # over 3000 bytes: the oldest turn goes
    assert buf.get("u", "ext-a") == [] and len(buf.get("u", "ext-c")) == 1
    old = feedback_cases.CaseBuffer(ttl_s=0)
    old.add("u", "ext-a", step)
    import time
    time.sleep(0.01)
    assert old.get("u", "ext-a") == []


def test_oversized_step_drops_events_first():
    events = [{"event": "llm.call", "messages": "m" * 100_000} for _ in range(8)]
    step = feedback_cases.build_step("ext-a-s1", {"message": "hi"}, {"status": "answer"}, events)
    assert step["request"]["message"] == "hi" and step["events_truncated"] is True
    assert feedback_cases._size(step) <= feedback_cases.STEP_MAX_BYTES


def test_store_case_retention_and_user_delete():
    async def run():
        s = InMemoryAccountStore()
        await s.put_case("u1", "ext-a", {"steps": []})
        await s.put_case("u1", "ext-b", {"steps": []})
        await s.put_case("u2", "ext-a", {"steps": []})
        assert await s.delete_cases("u1") == 2
        assert await s.get_case("u2", "ext-a") is not None
        assert await s.prune_cases(dt.datetime.now(tz=dt.timezone.utc) + dt.timedelta(seconds=1)) == 1
    asyncio.run(run())


def test_replay_script_reads_a_stored_case(ext, tmp_path):
    import json
    import subprocess
    import sys
    tok = mint(ext)["token"]
    chat_step(ext, tok)
    vote(ext, tok, context=True, final_page=PAGE)
    case = admin_case(ext, admin_rows(ext)[0]["user_ref"]).json()
    f = tmp_path / "case.json"
    f.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    out = subprocess.run([sys.executable, "scripts/replay_case.py", str(f)], capture_output=True, text=True, check=True)
    assert f"{TURN}-s1" in out.stdout and "final page when voting: 'Cart'" in out.stdout
    body = subprocess.run([sys.executable, "scripts/replay_case.py", str(f), "--step", "1", "--body"],
                          capture_output=True, text=True, check=True)
    assert json.loads(body.stdout)["dom_snapshot"]["elements"]
