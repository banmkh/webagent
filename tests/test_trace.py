"""Experiment trace log (copilot.trace + TraceMiddleware + /v1/events + /v1/admin/traces)."""

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from copilot import llm, trace
from copilot.trace_http import _summary

from tests.test_llm_usage import _client, _plain
from tests.test_ui_chat import AUTH, HC, chat, client, llm_action, shop_snapshot, ui_env  # noqa: F401


def _events(path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.fixture()
def tlog(tmp_path, monkeypatch):
    path = tmp_path / "trace.jsonl"
    monkeypatch.setenv("COPILOT_TRACE_LOG", str(path))
    monkeypatch.delenv("COPILOT_LLM_STREAM", raising=False)
    monkeypatch.delenv("COPILOT_LLM_BASE_URL", raising=False)
    return path


def _llm(content: str, cost=0.0001):
    usage = SimpleNamespace(prompt_tokens=50, completion_tokens=7, cost=cost)
    return patch.object(llm, "_get_client", return_value=_client([], _plain(content, usage)))


# ── Redaction ──────────────────────────────────────────────────────────────────


def test_redact_drops_secret_keys_keeps_codes_and_counts():
    out = trace.redact({"auth_token": "abc", "api_token": "x", "Authorization": "Bearer zz", "code": "123456",
                        "verify_code": "9", "password": "p", "invite_code": "inv", "status_code": 200, "refusal_code": "ui_x",
                        "max_tokens": 5, "prompt_tokens": 10, "nested": [{"service_token": "s"}]})
    assert out["auth_token"] == out["api_token"] == out["Authorization"] == "[redacted]"
    assert out["code"] == out["verify_code"] == out["password"] == out["invite_code"] == "[redacted]"
    assert out["nested"][0]["service_token"] == "[redacted]"
    assert (out["status_code"], out["refusal_code"], out["max_tokens"], out["prompt_tokens"]) == (200, "ui_x", 5, 10)


@pytest.mark.parametrize("text,leak", [
    ("mật khẩu là hunter2xyz", "hunter2xyz"),
    ("password: S3cret!", "S3cret!"),
    ("thẻ 4111 1111 1111 1111 nhé", "4111 1111 1111 1111"),
    ("key sk-or-v1-abcdefghijklmnopqrstuvwxyz", "sk-or-v1-abcdefghijklmnopqrstuvwxyz"),
    ("tok wa_pt_0123456789ab_" + "A" * 43, "A" * 43),
    ("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.sig_sig_sig_sig", "eyJzdWIiOiIxIn0"),
])
def test_mask_text_hides_secrets(text, leak):
    assert leak not in trace.mask_text(text)


def test_mask_text_keeps_prices_and_order_numbers():
    assert trace.mask_text("Giá 150.000đ, đơn 1234567890123") == "Giá 150.000đ, đơn 1234567890123"


def test_long_strings_capped_by_level():
    assert len(trace.redact("x" * 10000, trace.CONTENT)) < 4100
    assert len(trace.redact("x" * 10000, trace.FULL)) == 10000


# ── Off by default ─────────────────────────────────────────────────────────────


def test_trace_off_writes_nothing(client, tlog, monkeypatch):
    monkeypatch.delenv("COPILOT_TRACE", raising=False)
    with _llm(llm_action("ui_click", {"target": "e1"})):
        r = chat(client, "open cart")
    assert r.status_code == 200
    assert not tlog.exists()


# ── One request, full timeline ─────────────────────────────────────────────────


def test_full_trace_records_request_nodes_llm_and_response(client, tlog, monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "full")
    with _llm(llm_action("ui_click", {"target": "e1"})):
        r = chat(client, "open cart")
    assert r.status_code == 200
    evs = _events(tlog)
    kinds = [e["event"] for e in evs]
    assert kinds[0] == "http.request" and kinds[-1] == "http.response"
    for k in ("node.classify", "node.build_plan", "node.guard", "llm.call", "chat.usage"):
        assert k in kinds
    cids = {e["cid"] for e in evs}
    assert len(cids) == 1 and next(iter(cids))
    assert [e["seq"] for e in evs] == list(range(1, len(evs) + 1))
    assert all(e.get("session") == HC["session_ref"] and e.get("user") == HC["user_ref"] for e in evs)
    req = evs[0]
    assert req["message"] == "open cart" and req["has_dom_snapshot"] is True and req["n_elements"] == 9
    call = next(e for e in evs if e["event"] == "llm.call")
    assert call["ok"] is True and call["prompt_tokens"] == 50 and call["cost_usd"] == 0.0001
    assert isinstance(call["messages"], list) and call["completion"]
    cls = next(e for e in evs if e["event"] == "node.classify")
    assert cls["category"] == "action" and cls["action_name"] == "ui_click"
    assert evs[-1]["status_code"] == 200 and evs[-1]["status"] == r.json()["status"]


def test_meta_level_has_no_free_text(client, tlog, monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "meta")
    with _llm(llm_action("ui_click", {"target": "e1"})):
        chat(client, "open cart secretphrase")
    blob = tlog.read_text(encoding="utf-8")
    assert "secretphrase" not in blob and "Add Blue shirt" not in blob
    assert '"event": "llm.call"' in blob


def test_content_level_has_message_but_no_prompt(client, tlog, monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "content")
    with _llm(llm_action("ui_click", {"target": "e1"})):
        chat(client, "open cart please")
    evs = _events(tlog)
    assert any(e.get("message") == "open cart please" for e in evs)
    call = next(e for e in evs if e["event"] == "llm.call")
    assert "messages" not in call and "completion" not in call


def test_given_correlation_id_is_kept(client, tlog, monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "meta")
    with _llm(llm_action("ui_click", {"target": "e1"})):
        chat(client, "open cart", headers={**AUTH, "X-Correlation-ID": "cid-fixed-1"})
    assert {e["cid"] for e in _events(tlog)} == {"cid-fixed-1"}


def test_secrets_in_message_and_headers_never_written(client, tlog, monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "full")
    with _llm(llm_action("ui_click", {"target": "e1"})):
        chat(client, "mật khẩu là Hunter2Zz, mở giỏ",
             host_context={**HC, "auth_token": "eyJabcdefghij.eyJklmnopqrs.tuvwxyzabcd", "api_token": "apitok123"})
    blob = tlog.read_text(encoding="utf-8")
    for leak in ("Hunter2Zz", "apitok123", "eyJklmnopqrs", "svc-token"):
        assert leak not in blob


def test_llm_error_attempt_is_traced(client, tlog, monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "meta")

    class Boom(Exception):
        status_code = 401

    async def create(**kw):
        raise Boom()

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    with patch.object(llm, "_get_client", return_value=fake):
        chat(client, "open cart")
    call = next(e for e in _events(tlog) if e["event"] == "llm.call")
    assert call["ok"] is False and call["error"] == "Boom" and call["status_code"] == 401


# ── Client events + admin read-back ────────────────────────────────────────────


def test_client_events_logged_and_204(client, tlog, monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "content")
    body = {"source": "extension", "session_ref": "s-1", "user_ref": "u-1", "client_version": "0.1",
            "events": [{"kind": "panel_open", "ts": 1, "data": {}},
                       {"kind": "confirm_click", "ts": 2, "data": {"plan_id": "p9", "password": "x"}}]}
    r = client.post("/v1/events", json=body, headers=AUTH)
    assert r.status_code == 204
    evs = [e for e in _events(tlog) if e["event"].startswith("client.")]
    assert [e["event"] for e in evs] == ["client.panel_open", "client.confirm_click"]
    assert evs[1]["data"] == {"plan_id": "p9", "password": "[redacted]"}
    assert evs[1]["session"] == "s-1" and evs[1]["source"] == "extension"


def test_client_events_204_when_trace_off(client, tlog, monkeypatch):
    monkeypatch.delenv("COPILOT_TRACE", raising=False)
    r = client.post("/v1/events", json={"events": [{"kind": "panel_open"}]}, headers=AUTH)
    assert r.status_code == 204 and not tlog.exists()


@pytest.mark.parametrize("bad", [
    {"events": [{"kind": "Bad Kind"}]},
    {"events": [{"kind": "x", "data": {"blob": "y" * 5000}}]},
    {"events": [{"kind": "x"}] * 51},
    {"source": "other", "events": []},
])
def test_client_events_validation(client, tlog, bad):
    assert client.post("/v1/events", json=bad, headers=AUTH).status_code == 422


def test_client_events_require_service_token(client, tlog):
    assert client.post("/v1/events", json={"events": []}).status_code == 401


def test_admin_traces_filter_by_cid_and_require_admin(client, tlog, monkeypatch):
    monkeypatch.setenv("COPILOT_TRACE", "meta")
    with _llm(llm_action("ui_click", {"target": "e1"})):
        chat(client, "open cart", headers={**AUTH, "X-Correlation-ID": "cid-a"})
        chat(client, "open cart", headers={**AUTH, "X-Correlation-ID": "cid-b"})
    assert client.get("/v1/admin/traces").status_code == 401
    r = client.get("/v1/admin/traces", params={"cid": "cid-b", "kinds": "node.,llm."}, headers=AUTH)
    evs = r.json()["events"]
    assert evs and {e["cid"] for e in evs} == {"cid-b"}
    assert all(e["event"].startswith(("node.", "llm.")) for e in evs)


def test_rotation_keeps_numbered_files(tmp_path, monkeypatch):
    path = tmp_path / "t.jsonl"
    monkeypatch.setenv("COPILOT_TRACE", "meta")
    monkeypatch.setenv("COPILOT_TRACE_LOG", str(path))
    monkeypatch.setenv("COPILOT_TRACE_MAX_MB", "0.0001")  # ~100 bytes
    for i in range(30):
        trace.event("x.y", meta={"i": i, "pad": "p" * 50})
    assert path.exists() and (tmp_path / "t.jsonl.1").exists()
    assert not (tmp_path / "t.jsonl.5").exists()


def test_request_summary_has_no_snapshot_elements():
    meta, content = _summary("/v1/chat", {"message": "m", "dom_snapshot": shop_snapshot(), "host_context": HC})
    assert meta["n_elements"] == 9 and "elements" not in json.dumps(content)
