"""The user management page: admin sign-in, sessions, what it may see and change."""

import asyncio
import datetime as _dt
import re

import pytest

from copilot.accounts import utc_day
from copilot.admin_users import InMemoryAdminStore, admin_password_problem, generate_password, too_similar

from tests.test_extension_auth import ADMIN, bearer, ext, ext_env, mint  # noqa: F401

P = "/v1/admin/panel"
H = {"X-WebAgent-Admin": "1"}
FIRST, SECOND = "Zr7-quiet-Lantern_92", "mossy!Tugboat.418-K"


def run(coro):
    return asyncio.run(coro)


@pytest.fixture()
def first(ext):
    """An admin who still has the generated password."""
    run(ext.app.state.admin_store.set_password("boss", FIRST, must_change=True))
    return ext


@pytest.fixture()
def panel(ext):
    run(ext.app.state.admin_store.set_password("boss", SECOND, must_change=False))
    assert login(ext, SECOND).status_code == 200
    return ext


def login(c, password, username="boss", headers=H):
    return c.post(f"{P}/login", json={"username": username, "password": password}, headers=headers)


# ── sign-in ───────────────────────────────────────────────────────────────────


def test_cookie_flags_and_no_session_value_in_the_body(first, ext_env):
    r = login(first, FIRST)
    c = r.headers["set-cookie"]
    assert r.json() == {"username": "boss", "must_change": True}
    assert "HttpOnly" in c and "SameSite=strict" in c and f"Path={P}" in c and "Max-Age=28800" in c
    ext_env.setenv("COPILOT_DEV_MODE", "false")
    assert "Secure" in login(first, FIRST).headers["set-cookie"]


def test_wrong_password_and_unknown_name_look_the_same(first):
    a, b = login(first, "nope nope nope"), login(first, FIRST, username="nobody")
    assert a.status_code == b.status_code == 401 and a.json()["error"] == b.json()["error"]


def test_too_many_failures_from_one_address(first):
    for _ in range(10):
        assert login(first, "x" * 12).status_code == 401
    assert login(first, FIRST).status_code == 429


def test_everything_is_closed_without_a_session(ext):
    for method, path in (("GET", "/me"), ("GET", "/summary"), ("GET", "/accounts"), ("GET", "/feedback"), ("POST", "/accounts"),
                         ("PATCH", "/accounts/x"), ("POST", "/password"), ("POST", "/logout")):
        r = ext.request(method, P + path, headers=H, **({"json": {}} if method != "GET" else {}))
        assert r.status_code == 401, (method, path, r.text)


def test_other_credentials_do_not_open_the_panel(ext):
    tok = mint(ext)["token"]
    for headers in (ADMIN, bearer(tok)):
        assert ext.get(f"{P}/summary", headers=headers).status_code == 401
    ext.cookies.set("wa_admin", tok)
    assert ext.get(f"{P}/summary").status_code == 401


def test_an_admin_session_does_not_open_the_service_api(panel):
    assert panel.get("/v1/admin/ext/accounts").status_code == 401
    assert panel.get("/v1/admin/extension-tokens").status_code == 401


def test_changes_need_the_header_another_site_cannot_send(panel):
    assert login(panel, SECOND, headers={}).status_code == 403
    r = panel.post(f"{P}/accounts", json={"username": "eve"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf"


def test_off_with_the_extension(ext, ext_env):
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    assert ext.get("/admin/users").status_code == 404 and login(ext, FIRST).status_code == 404
    assert ext.get(f"{P}/me").status_code == 404


# ── first password, change, sign-out ──────────────────────────────────────────


def test_the_first_password_must_be_changed_before_anything_else(first):
    login(first, FIRST)
    for path in ("/summary", "/accounts", "/feedback"):
        r = first.get(P + path)
        assert r.status_code == 403 and r.json()["error"]["code"] == "password_change_required"
    r = first.post(f"{P}/password", json={"password": FIRST, "new_password": SECOND}, headers=H)
    assert r.json() == {"username": "boss", "must_change": False}
    assert first.get(f"{P}/summary").status_code == 200
    assert login(first, FIRST).status_code == 401 and login(first, SECOND).status_code == 200


def test_changing_the_password_ends_the_other_sessions(panel):
    old = panel.cookies["wa_admin"]
    panel.post(f"{P}/password", json={"password": SECOND, "new_password": FIRST}, headers=H)
    assert panel.cookies["wa_admin"] != old
    panel.cookies.clear()
    panel.cookies.set("wa_admin", old)
    assert panel.get(f"{P}/me").status_code == 401


def test_change_needs_the_current_password(panel):
    assert panel.post(f"{P}/password", json={"password": "wrong", "new_password": FIRST}, headers=H).status_code == 403


def test_sign_out_ends_the_session_on_the_server(panel):
    session = panel.cookies["wa_admin"]
    assert panel.post(f"{P}/logout", headers=H).status_code == 204
    panel.cookies.set("wa_admin", session)
    assert panel.get(f"{P}/me").status_code == 401


def test_a_session_expires(monkeypatch):
    from copilot import admin_users

    store = InMemoryAdminStore()
    run(store.set_password("boss", FIRST, False))
    session = run(store.open_session("boss"))
    assert run(store.session_admin(session)).username == "boss" and session not in str(store._sessions)
    later = _dt.datetime.now(tz=_dt.timezone.utc) + _dt.timedelta(hours=8, minutes=1)
    monkeypatch.setattr(admin_users, "_now", lambda: later)
    assert run(store.session_admin(session)) is None


@pytest.mark.parametrize("password,needle", [
    ("short1!", "characters"), ("banmkh-2026!", "username"), ("B4nmkh.banmkh", "username"), ("WebAgent2026!", "product"),
    ("w3b-Ag3nt-admin", "product"), ("Password12345", "common"), ("aaaaaaaaaaaab", "few"), ("mossy!Tugboat.419-K", "old one"),
    (None, "string"), (" leading space 1", "whitespace"),
])
def test_weak_or_similar_passwords_are_refused(password, needle):
    assert needle in admin_password_problem(password, "banmkh", old=SECOND)


def test_good_and_generated_passwords_pass():
    assert admin_password_problem(FIRST, "banmkh", old=SECOND) is None
    made = {generate_password("banmkh") for _ in range(50)}
    assert len(made) == 50 and all(len(p) == 24 and admin_password_problem(p, "banmkh") is None for p in made)
    assert not too_similar("anything", "ab")


# ── users ─────────────────────────────────────────────────────────────────────


def test_create_list_quota_lock_reset_and_sign_out(panel):
    made = panel.post(f"{P}/accounts", json={"username": "Lan", "daily_quota": 50}, headers=H)
    assert made.status_code == 201 and made.json()["username"] == "lan" and len(made.json()["password"]) >= 12
    sign_in = lambda pw: panel.post("/v1/ext/login", json={"username": "lan", "password": pw})  # noqa: E731
    tok = sign_in(made.json()["password"]).json()["token"]
    alive = lambda t: panel.get("/v1/ext/me", headers=bearer(t)).status_code == 200  # noqa: E731
    row = panel.get(f"{P}/summary").json()["accounts"][0]
    assert (row["username"], row["quota"], row["devices"], row["disabled"]) == ("lan", 50, 1, False) and "pw_hash" not in row

    assert panel.patch(f"{P}/accounts/lan", json={"sign_out": True}, headers=H).json()["revoked_tokens"] == 1 and not alive(tok)
    tok = sign_in(made.json()["password"]).json()["token"]
    reset = panel.patch(f"{P}/accounts/lan", json={"reset_password": True}, headers=H).json()
    assert not alive(tok) and sign_in(made.json()["password"]).status_code == 401
    tok = sign_in(reset["password"]).json()["token"]
    panel.patch(f"{P}/accounts/lan", json={"disabled": True}, headers=H)
    assert not alive(tok) and sign_in(reset["password"]).status_code == 401
    panel.patch(f"{P}/accounts/lan", json={"disabled": False, "daily_quota": None}, headers=H)
    assert sign_in(reset["password"]).status_code == 200
    assert panel.get(f"{P}/summary").json()["accounts"][0]["daily_quota"] is None


def test_summary_counts_accounts_guests_and_hand_made_tokens(panel):
    store = panel.app.state.account_store
    now = _dt.datetime.now(tz=_dt.timezone.utc)
    ago = lambda n: utc_day(now - _dt.timedelta(days=n))  # noqa: E731
    run(store.create("lan", "some password 1"))
    for ref, day, n, cost in (("ext-user:lan", ago(0), 3, 0.01), ("ext-user:lan", ago(6), 4, 0.02), ("ext-user:lan", ago(7), 100, 9.0),
                              ("ext-user:bench", ago(1), 5, 0.1), ("ext-guest:a", ago(0), 2, 0.004), ("ext-guest:b", ago(2), 1, 0.001),
                              ("ext-guest:*", ago(0), 0, 0.004), ("guest-mint:1.2.3.4", ago(0), 2, 0.0)):
        run(store.add_usage(ref, day, n, cost))
    s = panel.get(f"{P}/summary").json()
    lan = s["accounts"][0]
    assert (lan["today"], lan["week"], lan["last_day"]) == (3, 7, ago(0)) and lan["cost_week"] == pytest.approx(0.03)
    assert [o["user_ref"] for o in s["others"]] == ["ext-user:bench"]
    assert (s["guests"]["people_today"], s["guests"]["people_week"], s["guests"]["today"], s["guests"]["week"]) == (1, 2, 2, 3)
    assert s["total"]["today"] == 5 and s["total"]["cost_week"] == pytest.approx(0.135)  # the shared guest row is not counted twice
    assert "1.2.3.4" not in str(s)


def test_no_conversations_and_no_page_cases(panel):
    run(panel.app.state.account_store.create("lan", "some password 1"))
    run(panel.app.state.account_store.add_history("ext-user:lan", "user", "a very private message"))
    assert "private" not in panel.get(f"{P}/summary").text
    assert panel.get(f"{P}/feedback").json()["feedback"] == []
    assert panel.get(f"{P}/feedback/case", params={"user_ref": "ext-user:lan", "turn_id": "ext-a"}).status_code == 404
    assert not [r.path for r in panel.app.routes if r.path.startswith(P) and ("history" in r.path or "case" in r.path)]


# ── page ──────────────────────────────────────────────────────────────────────


def test_page_has_a_strict_policy_and_no_inline_code(ext):
    a, b = ext.get("/admin/users"), ext.get("/admin/users")
    csp = a.headers["content-security-policy"]
    nonce = re.search(r"script-src 'nonce-([\w-]+)'", csp)[1]
    assert nonce in a.text and nonce not in b.text and "__NONCE__" not in a.text
    assert "default-src 'none'" in csp and "frame-ancestors 'none'" in csp and "unsafe" not in csp
    assert not re.search(r"\son\w+=\"|\sstyle=\"|innerHTML|https?://[a-z]", a.text.replace("^https?:", ""))
