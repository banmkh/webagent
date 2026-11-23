"""Per-answer feedback from the extension: validation, upsert, daily cap, admin view, trace link."""

import pytest

from copilot import ext_routes, trace
from tests.test_extension_auth import ADMIN, bearer, ext, ext_env, mint  # noqa: F401

GOOD = {"turn_id": "ext-1b2c3d", "rating": "down", "reasons": ["stopped_early", "language"],
        "note": "Nó chỉ điền ô tìm kiếm mà không bấm. mật khẩu là hunter2", "origin": "https://Shop.Example/path?q=1",
        "outcome": "done", "client_version": "0.1.0"}


def post(c, tok, body):
    return c.post("/v1/ext/feedback", json=body, headers=bearer(tok))


def admin_list(c, **q):
    return c.get("/v1/admin/ext/feedback", params=q, headers=ADMIN).json()


def test_feedback_stored_without_content_and_listed_for_admin(ext):
    tok = mint(ext)["token"]
    assert post(ext, tok, GOOD).status_code == 204
    out = admin_list(ext, rating="down")
    assert out["counts"] == {"up": 0, "down": 1}
    row = out["feedback"][0]
    assert row["turn_id"] == "ext-1b2c3d" and row["reasons"] == ["language", "stopped_early"]
    assert row["origin"] == "https://shop.example"  # origin only: no path, no query
    assert "hunter2" not in row["note"]  # same masker as the trace / history
    assert row["user_ref"].startswith("ext-user:")


def test_a_second_vote_on_the_same_answer_replaces_the_first(ext):
    tok = mint(ext)["token"]
    post(ext, tok, GOOD)
    assert post(ext, tok, {**GOOD, "rating": "up", "reasons": [], "note": ""}).status_code == 204
    assert admin_list(ext)["counts"] == {"up": 1, "down": 0}


@pytest.mark.parametrize("bad", [
    {"turn_id": "plan-123"}, {"turn_id": "ext-"}, {"rating": "meh"}, {"reasons": ["hate_it"]},
    {"reasons": "slow"}, {"note": "x" * 301}, {"outcome": "Execute!"},
])
def test_invalid_feedback_rejected(ext, bad):
    tok = mint(ext)["token"]
    r = post(ext, tok, {**GOOD, **bad})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"


def test_feedback_needs_a_personal_token(ext):
    assert ext.post("/v1/ext/feedback", json=GOOD, headers=ADMIN).status_code == 401
    assert ext.post("/v1/ext/feedback", json=GOOD).status_code == 401


def test_daily_cap(ext, monkeypatch):
    monkeypatch.setattr(ext_routes, "FEEDBACK_DAILY_MAX", 2)
    tok = mint(ext)["token"]
    assert post(ext, tok, {**GOOD, "turn_id": "ext-a"}).status_code == 204
    assert post(ext, tok, {**GOOD, "turn_id": "ext-b"}).status_code == 204
    r = post(ext, tok, {**GOOD, "turn_id": "ext-c"})
    assert r.status_code == 429 and r.json()["error"]["code"] == "feedback_limit"


def test_admin_list_requires_admin(ext):
    tok = mint(ext)["token"]
    assert ext.get("/v1/admin/ext/feedback", headers=bearer(tok)).status_code == 401


def test_feedback_does_not_spend_chat_quota(ext):
    tok = mint(ext)["token"]
    before = ext.get("/v1/ext/me", headers=bearer(tok)).json()["quota"]["used"]
    post(ext, tok, GOOD)
    assert ext.get("/v1/ext/me", headers=bearer(tok)).json()["quota"]["used"] == before


def test_trace_turn_prefix_finds_every_step(tmp_path, monkeypatch):
    log = tmp_path / "t.jsonl"
    log.write_text("\n".join([
        '{"ts": 1, "event": "chat.usage", "cid": "ext-1b2c3d-s1"}',
        '{"ts": 2, "event": "chat.usage", "cid": "ext-1b2c3d-s2"}',
        '{"ts": 3, "event": "chat.usage", "cid": "ext-zzz-s1"}',
    ]) + "\n", encoding="utf-8")
    monkeypatch.setenv("COPILOT_TRACE_LOG", str(log))
    assert [e["cid"] for e in trace.read_events(cid="ext-1b2c3d*")] == ["ext-1b2c3d-s1", "ext-1b2c3d-s2"]
    assert [e["cid"] for e in trace.read_events(cid="ext-1b2c3d-s2")] == ["ext-1b2c3d-s2"]
