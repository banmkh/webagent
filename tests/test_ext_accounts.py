"""Extension accounts, guest tokens, daily quota and server history (plan PR1b)."""

import asyncio
import datetime as _dt
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from copilot import llm
from copilot.accounts import (
    GLOBAL_GUEST_KEY,
    InMemoryAccountStore,
    check_password_or_dummy,
    hash_password,
    password_problem,
    utc_day,
    verify_password,
)

from tests.test_extension_auth import ADMIN, bearer, ext, ext_env, pchat  # noqa: F401
from tests.test_llm_usage import _client, _plain
from tests.test_ui_chat import HC, llm_action, shop_snapshot, widget_result

INVITE = "invite-code-123456"


@pytest.fixture()
def acc(ext, ext_env):
    for k in ("COPILOT_EXT_QUOTA_ACCOUNT", "COPILOT_EXT_QUOTA_GUEST", "COPILOT_EXT_GUEST_DAILY_COST_USD",
              "COPILOT_EXT_GUEST_MINTS_PER_IP_DAY"):
        ext_env.delenv(k, raising=False)
    ext_env.setenv("COPILOT_EXT_SIGNUP", "invite")
    ext_env.setenv("COPILOT_EXT_INVITE_CODE", INVITE)
    ext_env.setenv("COPILOT_EXT_GUEST_ENABLED", "true")
    return ext


def register(c, username="alice", password="correct horse 1", invite=INVITE, **extra):
    return c.post("/v1/ext/register", json={"username": username, "password": password, "invite_code": invite, **extra})


def login(c, username="alice", password="correct horse 1"):
    return c.post("/v1/ext/login", json={"username": username, "password": password})


def token_of(r) -> str:
    assert r.status_code in (200, 201), r.text
    return r.json()["token"]


def run(coro):
    return asyncio.run(coro)


# ── passwords ──────────────────────────────────────────────────────────────────


def test_password_hash_roundtrip_and_format():
    h = hash_password("s3cret-pass")
    assert h.startswith("scrypt$16384$8$1$") and "s3cret-pass" not in h
    assert verify_password("s3cret-pass", h) and not verify_password("s3cret-pasS", h)
    assert hash_password("same") != hash_password("same")  # salted


def test_unknown_user_check_runs_dummy_and_fails():
    assert check_password_or_dummy("anything", None) is False
    assert verify_password("x", "garbage") is False


@pytest.mark.parametrize("pw,ok", [("short", False), ("x" * 129, False), (" padded pw ", False), (12345678, False),
                                   ("exactly8", True), ("Mật khẩu dài", True)])
def test_password_policy(pw, ok):
    assert (password_problem(pw) is None) is ok


# ── off-mode ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("method,path", [("post", "/v1/ext/register"), ("post", "/v1/ext/login"), ("post", "/v1/ext/guest"),
                                         ("get", "/v1/ext/me"), ("get", "/v1/ext/history"),
                                         ("get", "/v1/admin/ext/accounts")])
def test_routes_404_when_extension_off(acc, ext_env, method, path):
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    r = getattr(acc, method)(path)
    assert r.status_code == 404 and r.json() == {"detail": "Not Found"}


# ── registration ───────────────────────────────────────────────────────────────


def test_signup_off_by_default(acc, ext_env):
    ext_env.delenv("COPILOT_EXT_SIGNUP")
    r = register(acc)
    assert r.status_code == 403 and r.json()["error"]["code"] == "signup_disabled"


def test_invite_required_and_checked(acc):
    assert register(acc, invite="wrong-code-000000").json()["error"]["code"] == "invalid_invite"
    assert register(acc, invite=None).status_code == 403
    r = register(acc)
    assert r.status_code == 201 and r.json()["kind"] == "account" and r.json()["username"] == "alice"
    assert r.headers["cache-control"] == "no-store" and r.json()["token"].startswith("wa_pt_")


def test_open_signup_needs_no_invite(acc, ext_env):
    ext_env.setenv("COPILOT_EXT_SIGNUP", "open")
    assert register(acc, invite=None).status_code == 201


def test_invite_mode_requires_long_code(ext_env):
    from copilot.config import load_config, validate_config

    ext_env.setenv("COPILOT_EXT_SIGNUP", "invite")
    ext_env.setenv("COPILOT_EXT_INVITE_CODE", "short")
    with pytest.raises(RuntimeError, match="INVITE_CODE"):
        validate_config(load_config())


def test_username_taken_and_normalized(acc):
    assert register(acc, username="Alice").json()["username"] == "alice"
    r = register(acc, username="ALICE")
    assert r.status_code == 409 and r.json()["error"]["code"] == "username_taken"


@pytest.mark.parametrize("username", ["ab", "-bad", "has space", "x" * 65, "", "tiếngviệt"])
def test_invalid_username(acc, username):
    assert register(acc, username=username).json()["error"]["code"] == "invalid_username"


def test_invalid_password_rejected(acc):
    assert register(acc, password="short").json()["error"]["code"] == "invalid_password"


def test_registration_rate_limited_per_ip(acc):
    codes = [register(acc, username=f"user{i}").status_code for i in range(6)]
    assert codes == [201] * 5 + [429]


# ── login / logout / me ───────────────────────────────────────────────────────


def test_login_ok_and_token_works(acc):
    register(acc)
    tok = token_of(login(acc, "ALICE"))
    me = acc.get("/v1/ext/me", headers=bearer(tok)).json()
    assert me["kind"] == "account" and me["username"] == "alice" and me["history"] is True
    assert me["quota"]["used"] == 0 and me["quota"]["limit"] == 200


def test_wrong_password_and_unknown_user_same_401(acc):
    register(acc)
    a, b = login(acc, password="wrong password!"), login(acc, username="nobody")
    assert a.status_code == b.status_code == 401 and a.json() == b.json()
    assert a.json()["error"]["code"] == "invalid_credentials"


def test_failed_logins_throttled(acc):
    register(acc)
    codes = [login(acc, password=f"wrong pass {i}").status_code for i in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    assert login(acc).status_code == 429  # even the right password, until the window passes


def test_failed_logins_throttled_per_username_across_ips(acc):
    register(acc)
    limits = acc.app.state.ext_limits
    for _ in range(10):
        limits.login_fail.hit("u:alice", per_min=10**9)
    assert login(acc).status_code == 429


def test_logout_revokes_token(acc):
    tok = token_of(register(acc))
    assert acc.post("/v1/ext/logout", headers=bearer(tok)).status_code == 204
    assert acc.get("/v1/ext/me", headers=bearer(tok)).json()["error"]["code"] == "invalid_token"


def test_me_requires_personal_token(acc):
    r = acc.get("/v1/ext/me", headers=ADMIN)
    assert r.status_code == 401 and r.json()["error"]["code"] == "personal_token_required"


def test_ext_endpoints_do_not_spend_chat_budget(acc, ext_env):
    ext_env.setenv("COPILOT_EXTENSION_RATE_PER_MIN", "2")
    tok = token_of(register(acc))
    for _ in range(5):
        assert acc.get("/v1/ext/me", headers=bearer(tok)).status_code == 200
    assert pchat(acc, tok, snapshot=None)[0].status_code == 200


# ── guests ─────────────────────────────────────────────────────────────────────


def test_guest_disabled(acc, ext_env):
    ext_env.setenv("COPILOT_EXT_GUEST_ENABLED", "false")
    assert acc.post("/v1/ext/guest").json()["error"]["code"] == "guest_disabled"


def test_guest_token_and_quota(acc):
    r = acc.post("/v1/ext/guest", json={"device_label": "chrome"})
    body = r.json()
    assert r.status_code == 200 and body["kind"] == "guest" and body["username"] is None
    assert body["quota"]["limit"] == 20
    me = acc.get("/v1/ext/me", headers=bearer(body["token"])).json()
    assert me["kind"] == "guest" and me["history"] is False


def test_guest_mint_cap_per_ip(acc, ext_env):
    ext_env.setenv("COPILOT_EXT_GUEST_MINTS_PER_IP_DAY", "2")
    codes = [acc.post("/v1/ext/guest").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_guest_tokens_are_distinct_identities(acc):
    a = token_of(acc.post("/v1/ext/guest"))
    b = token_of(acc.post("/v1/ext/guest"))
    plan_id = pchat(acc, a, llm=llm_action("ui_click", {"target": "e3"}))[0].json()["plan"]["plan_id"]
    assert acc.post(f"/v1/confirm/{plan_id}", json={"host_context": HC}, headers=bearer(b)).json()["refusal_code"] == "plan_not_found"


# ── quota ──────────────────────────────────────────────────────────────────────


def test_account_daily_quota_counts_new_messages_only(acc, ext_env):
    ext_env.setenv("COPILOT_EXT_QUOTA_ACCOUNT", "2")
    tok = token_of(register(acc))
    assert pchat(acc, tok, snapshot=None)[0].status_code == 200
    step = pchat(acc, tok, llm=llm_action("ui_click", {"target": "e2"}))[0].json()
    assert step["status"] == "execute"
    # continuation steps (tool_results) do not count and still run once the quota is used up
    cont = pchat(acc, tok, tool_results=[dict(widget_result(), plan_id=step["plan_id"])])[0]
    assert cont.status_code == 200
    third = pchat(acc, tok, snapshot=None)[0]
    assert third.status_code == 429 and third.json()["error"]["code"] == "quota_exceeded"
    assert pchat(acc, tok, tool_results=[dict(widget_result(), plan_id=step["plan_id"])])[0].status_code == 200
    me = acc.get("/v1/ext/me", headers=bearer(tok)).json()["quota"]
    assert me["used"] == 2 and me["limit"] == 2 and me["resets_at"].endswith("+00:00")


def test_quota_applies_to_stream_before_work(acc, ext_env):
    ext_env.setenv("COPILOT_EXT_QUOTA_ACCOUNT", "1")
    tok = token_of(register(acc))
    pchat(acc, tok, snapshot=None)
    r = acc.post("/v1/chat/stream", json={"message": "hi", "host_context": HC}, headers=bearer(tok))
    assert r.status_code == 429 and r.json()["error"]["code"] == "quota_exceeded"


def test_admin_quota_override(acc):
    tok = token_of(register(acc))
    r = acc.patch("/v1/admin/ext/accounts/alice", json={"daily_quota": 1}, headers=ADMIN)
    assert r.status_code == 200 and r.json()["daily_quota"] == 1
    assert pchat(acc, tok, snapshot=None)[0].status_code == 200
    assert pchat(acc, tok, snapshot=None)[0].status_code == 429


def test_guest_quota_default(acc, ext_env):
    ext_env.setenv("COPILOT_EXT_QUOTA_GUEST", "1")
    tok = token_of(acc.post("/v1/ext/guest"))
    assert pchat(acc, tok, snapshot=None)[0].status_code == 200
    assert pchat(acc, tok, snapshot=None)[0].json()["error"]["code"] == "quota_exceeded"


def test_global_guest_budget(acc, ext_env):
    ext_env.setenv("COPILOT_EXT_GUEST_DAILY_COST_USD", "0.5")
    tok = token_of(acc.post("/v1/ext/guest"))
    run(acc.app.state.account_store.add_usage(GLOBAL_GUEST_KEY, utc_day(), 0, 0.6))
    r = pchat(acc, tok, snapshot=None)[0]
    assert r.status_code == 429 and r.json()["error"]["code"] == "guest_budget_exhausted"
    acct = token_of(register(acc))  # accounts are not affected by the guest budget
    assert pchat(acc, acct, snapshot=None)[0].status_code == 200


def test_billed_cost_recorded_per_identity_and_guest_pool(acc):
    tok = token_of(acc.post("/v1/ext/guest"))
    me = acc.get("/v1/ext/me", headers=bearer(tok)).json()
    usage = SimpleNamespace(prompt_tokens=10, completion_tokens=2, cost=0.0007)
    with patch.object(llm, "_get_client", return_value=_client([], _plain('{"category":"outlier"}', usage))):
        acc.post("/v1/chat", json={"message": "where is my order", "host_context": HC}, headers=bearer(tok))
    store = acc.app.state.account_store
    rows = {k: v for k, v in store._usage.items() if k[1] == utc_day()}
    guest_ref = next(k[0] for k in rows if k[0].startswith("ext-guest:") and k[0] != GLOBAL_GUEST_KEY)
    assert rows[(guest_ref, utc_day())] == (1, pytest.approx(0.0007))
    assert rows[(GLOBAL_GUEST_KEY, utc_day())][1] == pytest.approx(0.0007)
    assert me["quota"]["used"] == 0


# ── history ────────────────────────────────────────────────────────────────────


def test_account_history_recorded_and_cleared(acc):
    tok = token_of(register(acc))
    pchat(acc, tok, message="what can you do", snapshot=None)
    step = pchat(acc, tok, message="remove the shirt", llm=llm_action("ui_click", {"target": "e3"}))[0].json()
    assert step["status"] == "needs_confirmation"
    turns = acc.get("/v1/ext/history", headers=bearer(tok)).json()["turns"]
    assert [(t["role"], t["text"]) for t in turns][:1] == [("user", "what can you do")]
    assert any(t["role"] == "assistant" and t["meta"]["status"] == "needs_confirmation" for t in turns)
    assert acc.delete("/v1/ext/history", headers=bearer(tok)).json()["deleted"] == len(turns)
    assert acc.get("/v1/ext/history", headers=bearer(tok)).json()["turns"] == []


def test_execute_steps_and_fill_values_not_in_history(acc):
    tok = token_of(register(acc))
    fill = llm_action("ui_fill", {"fields": [{"target": "e6", "value": "Nguyen Van A"}]})
    assert pchat(acc, tok, message="my name is Nguyen Van A", llm=fill)[0].json()["status"] == "execute"
    turns = acc.get("/v1/ext/history", headers=bearer(tok)).json()["turns"]
    assert [t["role"] for t in turns] == ["user"]  # the execute descriptor (with the value) is not stored


def test_guest_has_no_server_history(acc):
    tok = token_of(acc.post("/v1/ext/guest"))
    pchat(acc, tok, snapshot=None)
    assert acc.get("/v1/ext/history", headers=bearer(tok)).json()["error"]["code"] == "history_requires_account"
    assert acc.app.state.account_store._history == []


def test_history_retention_prune():
    store = InMemoryAccountStore()

    async def go():
        await store.add_history("ext-user:a", "user", "old")
        store._history[0]["ts"] = _dt.datetime.now(tz=_dt.timezone.utc) - _dt.timedelta(days=40)
        await store.add_history("ext-user:a", "user", "new")
        n = await store.prune_history(_dt.datetime.now(tz=_dt.timezone.utc) - _dt.timedelta(days=30))
        return n, await store.history("ext-user:a", 10)

    n, rows = asyncio.run(go())
    assert n == 1 and [r["text"] for r in rows] == ["new"]


# ── admin ──────────────────────────────────────────────────────────────────────


def test_admin_create_generated_password_shown_once(acc):
    r = acc.post("/v1/admin/ext/accounts", json={"username": "teacher"}, headers=ADMIN)
    assert r.status_code == 201 and len(r.json()["password"]) >= 12
    assert login(acc, "teacher", r.json()["password"]).status_code == 200
    listing = acc.get("/v1/admin/ext/accounts", headers=ADMIN).json()["accounts"]
    assert listing and all("password" not in a and "pw_hash" not in a for a in listing)


def test_admin_requires_service_token(acc):
    tok = token_of(register(acc))
    assert acc.get("/v1/admin/ext/accounts", headers=bearer(tok)).status_code == 401
    assert acc.get("/v1/admin/ext/accounts").status_code == 401


def test_disable_account_revokes_tokens_and_blocks_login(acc):
    tok = token_of(register(acc))
    r = acc.patch("/v1/admin/ext/accounts/alice", json={"disabled": True}, headers=ADMIN).json()
    assert r["disabled"] is True and r["revoked_tokens"] == 1
    assert acc.get("/v1/ext/me", headers=bearer(tok)).status_code == 401
    assert login(acc).status_code == 401


def test_password_change_revokes_tokens(acc):
    tok = token_of(register(acc))
    acc.patch("/v1/admin/ext/accounts/alice", json={"password": "brand new pass"}, headers=ADMIN)
    assert acc.get("/v1/ext/me", headers=bearer(tok)).status_code == 401
    assert login(acc).status_code == 401 and login(acc, password="brand new pass").status_code == 200


def test_admin_patch_validation_and_404(acc):
    register(acc)
    assert acc.patch("/v1/admin/ext/accounts/nobody", json={"disabled": True}, headers=ADMIN).status_code == 404
    assert acc.patch("/v1/admin/ext/accounts/alice", json={"daily_quota": -1}, headers=ADMIN).status_code == 400
    assert acc.patch("/v1/admin/ext/accounts/alice", json={"disabled": "yes"}, headers=ADMIN).status_code == 400


def test_secrets_never_in_trace(acc, ext_env, tmp_path):
    path = tmp_path / "t.jsonl"
    ext_env.setenv("COPILOT_TRACE", "full")
    ext_env.setenv("COPILOT_TRACE_LOG", str(path))
    tok = token_of(register(acc, password="Very Secret Pw 9"))
    login(acc, password="Very Secret Pw 9")
    acc.post("/v1/admin/ext/accounts", json={"username": "t2"}, headers=ADMIN)
    blob = path.read_text()
    assert "Very Secret Pw 9" not in blob
    assert tok not in blob
    assert INVITE not in blob


def test_history_masks_secrets_typed_in_chat(acc):
    tok = token_of(register(acc))
    pchat(acc, tok, message="mật khẩu là Hunter2Zz và thẻ 4111 1111 1111 1111", snapshot=None)
    text = acc.get("/v1/ext/history", headers=bearer(tok)).json()["turns"][0]["text"]
    assert "Hunter2Zz" not in text and "4111 1111 1111 1111" not in text and "[card]" in text
