"""Open-web extension, PR1: config, personal tokens, principal resolution, admin routes, rate limits,
identity override, ownership/spoofing and logging (plan rev 2 §PR1 B1.1–B1.2, §3.1–3.2)."""

import pytest

from copilot.config import load_config, validate_config


@pytest.fixture()
def ext_env(monkeypatch):
    for k in ("COPILOT_SITE_ORIGIN", "DATABASE_URL", "COPILOT_EXTENSION_ALLOWED_ORIGINS", "COPILOT_EXTENSION_DENY_HOSTS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("COPILOT_DEV_MODE", "true")
    monkeypatch.setenv("COPILOT_UI_AGENT_ENABLED", "true")
    monkeypatch.setenv("COPILOT_EXTENSION_ENABLED", "true")
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "svc-token")
    return monkeypatch


def _prod(m):
    m.setenv("COPILOT_DEV_MODE", "false")
    m.setenv("DEV_VERIFY_CODE", "Str0ngCode99")


# ── B1.1 config ────────────────────────────────────────────────────────────────


def test_validate_extension_requires_ui_agent(ext_env):
    ext_env.setenv("COPILOT_UI_AGENT_ENABLED", "false")
    with pytest.raises(RuntimeError, match="COPILOT_UI_AGENT_ENABLED"):
        validate_config(load_config())


def test_validate_prod_extension_requires_service_token(ext_env):
    _prod(ext_env)
    ext_env.setenv("DATABASE_URL", "postgresql://x/y")
    ext_env.setenv("COPILOT_SERVICE_TOKEN", "")
    with pytest.raises(RuntimeError, match="COPILOT_SERVICE_TOKEN"):
        validate_config(load_config())


def test_validate_prod_extension_requires_database_url(ext_env):
    _prod(ext_env)
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        validate_config(load_config())


def test_validate_prod_ui_without_site_origin_ok_only_with_extension(ext_env):
    _prod(ext_env)
    ext_env.setenv("DATABASE_URL", "postgresql://x/y")
    validate_config(load_config())  # extension on: exempt from the pinned-origin rule
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    with pytest.raises(RuntimeError, match="COPILOT_SITE_ORIGIN"):
        validate_config(load_config())


@pytest.mark.parametrize("var,raw,expected", [
    ("COPILOT_EXTENSION_TOKEN_TTL_DAYS", "0", 1), ("COPILOT_EXTENSION_TOKEN_TTL_DAYS", "9999", 365),
    ("COPILOT_EXTENSION_TOKEN_TTL_DAYS", "", 30), ("COPILOT_EXTENSION_TOKEN_TTL_DAYS", "abc", 30),
    ("COPILOT_EXTENSION_RATE_PER_MIN", "0", 1), ("COPILOT_EXTENSION_RATE_PER_MIN", "100000", 600),
    ("COPILOT_EXTENSION_RATE_PER_DAY", "-5", 1), ("COPILOT_EXTENSION_RATE_PER_DAY", "10000000", 100000),
])
def test_rate_and_ttl_clamped(ext_env, var, raw, expected):
    ext_env.setenv(var, raw)
    cfg = load_config()
    field = {"COPILOT_EXTENSION_TOKEN_TTL_DAYS": "extension_token_ttl_days",
             "COPILOT_EXTENSION_RATE_PER_MIN": "extension_rate_per_min",
             "COPILOT_EXTENSION_RATE_PER_DAY": "extension_rate_per_day"}[var]
    assert getattr(cfg, field) == expected


def test_allowed_origins_normalised_and_validated(ext_env):
    ext_env.setenv("COPILOT_EXTENSION_ALLOWED_ORIGINS", "HTTPS://Books.ToScrape.com/, http://localhost:8080")
    cfg = load_config()
    assert cfg.extension_allowed_origins == ("https://books.toscrape.com", "http://localhost:8080")
    validate_config(cfg)
    ext_env.setenv("COPILOT_EXTENSION_ALLOWED_ORIGINS", "https://x.com/path")
    with pytest.raises(RuntimeError, match="ALLOWED_ORIGINS"):
        validate_config(load_config())


def test_extension_defaults_off(monkeypatch):
    for k in ("COPILOT_EXTENSION_ENABLED", "COPILOT_PAGE_QA_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    cfg = load_config()
    assert cfg.extension_enabled is False and cfg.page_qa_enabled is False


# ── B1.2: tokens, principal, admin routes, rate limits, identity, spoofing, logging ──────────

import datetime as _dt  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
from dataclasses import replace  # noqa: E402
from unittest.mock import AsyncMock, patch  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from copilot import actions  # noqa: E402
from copilot.site_profile import reset_profile, set_db_active_profile  # noqa: E402

from tests.test_ui_chat import HC, llm_action, shop_snapshot, widget_result  # noqa: E402
from tests.test_ui_v1_pins import FIX, chat_responses  # noqa: E402

ADMIN = {"Authorization": "Bearer svc-token"}


@pytest.fixture()
def ext(ext_env):
    for k in ("COPILOT_EXECUTION_MODE", "COPILOT_AUTH_PUBLIC_KEY", "COPILOT_AUTH_PUBLIC_KEY_PATH",
              "COPILOT_ACTIONS_MANIFEST_PATH", "COPILOT_ACTIONS_MANIFEST", "COPILOT_SITE_PROFILE",
              "COPILOT_SITE_PROFILE_PATH", "COPILOT_EXTENSION_RATE_PER_MIN", "COPILOT_EXTENSION_RATE_PER_DAY"):
        ext_env.delenv(k, raising=False)
    actions.reset_catalog()
    set_db_active_profile(None)
    reset_profile()
    from copilot.app import app

    with TestClient(app) as c:
        yield c
    actions.reset_catalog()
    set_db_active_profile(None)
    reset_profile()


def mint(client, user_ref="alice", **extra) -> dict:
    r = client.post("/v1/admin/extension-tokens", json={"user_ref": user_ref, **extra}, headers=ADMIN)
    assert r.status_code == 201, r.text
    return r.json()


def bearer(tok: str) -> dict:
    return {"Authorization": f"Bearer {tok}"}


def pchat(client, tok, message="do it", llm=None, snapshot="shop", **body):
    payload = {"message": message, "host_context": body.pop("host_context", HC), **body}
    if snapshot == "shop":
        payload["dom_snapshot"] = shop_snapshot()
    elif snapshot is not None:
        payload["dom_snapshot"] = snapshot
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = llm or '{"category":"outlier"}'
        r = client.post("/v1/chat", json=payload, headers=bearer(tok))
    return r, m


# off-mode + router -------------------------------------------------------------------


def test_extension_off_resolve_principal_matches_service_token_behaviour(ext, ext_env):
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    body = {"message": "hi there friend", "host_context": HC}
    assert ext.post("/v1/chat", json=body).json()["error"]["code"] == "missing_token"
    assert ext.post("/v1/chat", json=body, headers=bearer("nope")).json()["error"]["code"] == "invalid_token"
    assert ext.post("/v1/chat", json=body, headers=ADMIN).status_code == 200


def test_wa_pt_bearer_ignored_when_extension_off(ext, ext_env):
    tok = mint(ext)["token"]
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    r = ext.post("/v1/chat", json={"message": "hello", "host_context": HC}, headers=bearer(tok))
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"


def test_v1_chat_response_golden_flag_off_wa_pt_bearer(ext, ext_env):
    tok = mint(ext)["token"]
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    ext_env.delenv("COPILOT_SERVICE_TOKEN")  # open dev: the wa_pt_ bearer is simply ignored
    golden = json.loads((FIX / "ui_v1_chat_responses.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(chat_responses(ext, headers=bearer(tok)), sort_keys=True)) == golden


def test_v1_chat_response_golden_flag_on_no_token(ext, ext_env):
    ext_env.delenv("COPILOT_SERVICE_TOKEN")
    golden = json.loads((FIX / "ui_v1_chat_responses.json").read_text(encoding="utf-8"))
    assert json.loads(json.dumps(chat_responses(ext, headers={}), sort_keys=True)) == golden


def test_admin_token_routes_404_body_equals_unregistered_route(ext, ext_env):
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    unregistered = ext.get("/v1/admin/no-such-route")
    for method, path in (("get", "/v1/admin/extension-tokens"), ("post", "/v1/admin/extension-tokens"),
                         ("delete", "/v1/admin/extension-tokens/abc")):
        r = getattr(ext, method)(path)  # no auth at all: still 404, never 401
        assert r.status_code == 404 and r.json() == unregistered.json() == {"detail": "Not Found"}


# mint + list ---------------------------------------------------------------------------


def test_mint_requires_admin_token_401(ext):
    assert ext.post("/v1/admin/extension-tokens", json={"user_ref": "a"}).status_code == 401
    assert ext.post("/v1/admin/extension-tokens", json={"user_ref": "a"}, headers=bearer("x")).status_code == 401


def test_admin_routes_reject_personal_token_401(ext):
    tok = mint(ext)["token"]
    assert ext.get("/v1/admin/extension-tokens", headers=bearer(tok)).status_code == 401
    assert ext.post("/v1/admin/extension-tokens", json={"user_ref": "b"}, headers=bearer(tok)).status_code == 401


def test_mint_returns_token_once_store_holds_hash_only(ext):
    out = mint(ext)
    assert out["token"].startswith("wa_pt_") and out["token_id"] in out["token"]
    secret = out["token"].split("_", 3)[3]
    recs = [r for r in ext.app.state.token_store._rows.values()]
    assert len(recs) == 1 and secret not in json.dumps(recs[0].__dict__, default=str)
    listing = ext.get("/v1/admin/extension-tokens", headers=ADMIN).text
    assert out["token"] not in listing and secret not in listing


def test_mint_response_no_store(ext):
    r = ext.post("/v1/admin/extension-tokens", json={"user_ref": "alice"}, headers=ADMIN)
    assert r.headers["cache-control"] == "no-store"


def test_mint_prefixes_user_ref(ext):
    assert mint(ext, "bob@uni.edu")["user_ref"] == "ext-user:bob@uni.edu"


@pytest.mark.parametrize("body", [{"user_ref": ""}, {"user_ref": "has space"}, {"user_ref": "x" * 129},
                                  {"user_ref": "ok", "ttl_days": 0}, {"user_ref": "ok", "ttl_days": 400},
                                  {"user_ref": "ok", "label": "l" * 81}, {}])
def test_mint_invalid_user_ref_400(ext, body):
    r = ext.post("/v1/admin/extension-tokens", json=body, headers=ADMIN)
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_request"


def test_list_tokens_has_no_hash_or_secret(ext):
    mint(ext, label="laptop")
    row = ext.get("/v1/admin/extension-tokens", headers=ADMIN).json()["tokens"][0]
    assert set(row) == {"token_id", "user_ref", "label", "created_at", "expires_at", "revoked"}


# token checks ----------------------------------------------------------------------------


def _err(r):
    return r.status_code, r.json()["error"]["code"]


def test_revoked_token_401(ext):
    out = mint(ext)
    assert ext.delete(f"/v1/admin/extension-tokens/{out['token_id']}", headers=ADMIN).json()["revoked"] is True
    r, _ = pchat(ext, out["token"], snapshot=None)
    assert _err(r) == (401, "invalid_token")


def test_revoke_unknown_404(ext):
    r = ext.delete("/v1/admin/extension-tokens/000000000000", headers=ADMIN)
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_expired_token_401(ext):
    out = mint(ext)
    store = ext.app.state.token_store
    rec = store._rows[out["token_id"]]
    store._rows[out["token_id"]] = replace(rec, expires_at=_dt.datetime.now(tz=_dt.timezone.utc) - _dt.timedelta(seconds=1))
    r, _ = pchat(ext, out["token"], snapshot=None)
    assert _err(r) == (401, "invalid_token")


@pytest.mark.parametrize("tok", ["wa_pt_", "wa_pt_xyz", "wa_pt_0123456789ab_short", "wa_pt_0123456789AB_" + "a" * 43])
def test_malformed_personal_token_401(ext, tok):
    r, _ = pchat(ext, tok, snapshot=None)
    assert _err(r) == (401, "invalid_token")


def test_wrong_secret_and_unknown_id_same_response_body(ext):
    out = mint(ext)
    wrong_secret = out["token"][:-1] + ("A" if out["token"][-1] != "A" else "B")
    unknown_id = "wa_pt_ffffffffffff_" + out["token"].split("_", 3)[3]
    a, _ = pchat(ext, wrong_secret, snapshot=None)
    b, _ = pchat(ext, unknown_id, snapshot=None)
    strip = lambda r: {k: v for k, v in r.json().items() if k != "correlation_id"}  # noqa: E731
    assert a.status_code == b.status_code == 401 and strip(a) == strip(b)


def test_personal_token_cannot_call_chat_when_extension_disabled_midway(ext, ext_env):
    tok = mint(ext)["token"]
    assert pchat(ext, tok, snapshot=None)[0].status_code == 200
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    assert _err(pchat(ext, tok, snapshot=None)[0]) == (401, "invalid_token")


# rate limits ------------------------------------------------------------------------------


def test_rate_limit_429_per_token(ext, ext_env):
    ext_env.setenv("COPILOT_EXTENSION_RATE_PER_MIN", "2")
    a, b = mint(ext, "a")["token"], mint(ext, "b")["token"]
    assert [pchat(ext, a, snapshot=None)[0].status_code for _ in range(3)] == [200, 200, 429]
    assert pchat(ext, b, snapshot=None)[0].status_code == 200  # per token, not global


def test_daily_cap_429(ext, ext_env):
    ext_env.setenv("COPILOT_EXTENSION_RATE_PER_DAY", "2")
    tok = mint(ext)["token"]
    codes = [pchat(ext, tok, snapshot=None)[0] for _ in range(3)]
    assert [r.status_code for r in codes] == [200, 200, 429] and codes[2].json()["error"]["code"] == "rate_limited"


def test_invalid_token_ip_throttle_429(ext):
    bad = "wa_pt_ffffffffffff_" + "a" * 43
    codes = [pchat(ext, bad, snapshot=None)[0].status_code for _ in range(11)]
    assert codes[:10] == [401] * 10 and codes[10] == 429
    good = mint(ext)["token"]
    assert pchat(ext, good, snapshot=None)[0].status_code == 429  # the IP is throttled for personal tokens


# identity override -------------------------------------------------------------------------


def test_personal_token_overrides_body_identity(ext):
    out = mint(ext, "alice")
    r, m = pchat(ext, out["token"], llm=llm_action("ui_click", {"target": "e3"}),
                 host_context={"session_ref": "victim-sess", "user_ref": "victim", "page_url": ""})
    plan_id = r.json()["plan"]["plan_id"]
    # The plan belongs to the TOKEN's session: the victim's session cannot confirm it.
    victim = ext.post(f"/v1/confirm/{plan_id}", json={"host_context": {"session_ref": "victim-sess"}}, headers=ADMIN)
    assert victim.json()["refusal_code"] == "plan_not_found"
    own = ext.post(f"/v1/confirm/{plan_id}", json={"host_context": {"session_ref": "anything"}},
                   headers=bearer(out["token"]))
    assert own.json()["status"] == "execute"
    assert m.await_args.args[0][-1]["content"].endswith("do it")  # body user_ref never reached the prompt
    assert "victim" not in json.dumps(m.await_args.args[0])


def test_personal_token_body_tools_422(ext):
    tok = mint(ext)["token"]
    tool = {"name": "note_it", "description": "Save a note.", "sensitivity": "L1", "args": []}
    r, m = pchat(ext, tok, tools=[tool])
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_tools" and m.await_count == 0
    c = ext.post("/v1/confirm/x", json={"host_context": HC, "tools": [tool]}, headers=bearer(tok))
    assert c.status_code == 422 and c.json()["error"]["code"] == "invalid_tools"


def test_personal_token_registry_actions_not_planned(ext):
    tok = mint(ext)["token"]
    name = actions.catalog()[0].name
    r, m = pchat(ext, tok, llm=llm_action(name, {}), snapshot=None)
    assert r.json() == {"status": "refused", "refusal_code": "unknown_action"}
    system = m.await_args.args[0][0]["content"]
    assert f"- {name}:" not in system  # the registry is not even offered


def test_extension_never_plans_non_ui_tool_even_if_llm_names_registry_action(ext):
    tok = mint(ext)["token"]
    for a in actions.catalog():
        r, _ = pchat(ext, tok, llm=llm_action(a.name, {}))
        assert r.json()["status"] == "refused" and r.json()["refusal_code"] == "unknown_action", a.name


# ownership + spoofing ----------------------------------------------------------------------


def test_confirm_plan_owned_by_token_session_other_token_not_found(ext):
    a, b = mint(ext, "a")["token"], mint(ext, "b")["token"]
    plan_id = pchat(ext, a, llm=llm_action("ui_click", {"target": "e3"}))[0].json()["plan"]["plan_id"]
    r = ext.post(f"/v1/confirm/{plan_id}", json={"host_context": HC}, headers=bearer(b))
    assert r.json() == {"status": "refused", "refusal_code": "plan_not_found"}
    assert ext.post(f"/v1/confirm/{plan_id}", json={"host_context": HC}, headers=bearer(a)).json()["status"] == "execute"


@pytest.mark.parametrize("path", ["/v1/chat", "/v1/confirm/p1", "/v1/revise/p1"])
@pytest.mark.parametrize("sess", ["ext:abc", "EXT:abc", "Ext:x"])
def test_body_session_ref_ext_prefix_rejected_for_non_personal_when_enabled(ext, path, sess):
    body = {"message": "hi", "host_context": {**HC, "session_ref": sess}, "args": {}}
    r = ext.post(path, json=body, headers=ADMIN)
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_session_ref"


def test_ext_prefix_session_ref_allowed_when_extension_off(ext, ext_env):
    ext_env.setenv("COPILOT_EXTENSION_ENABLED", "false")
    r = ext.post("/v1/chat", json={"message": "hello", "host_context": {**HC, "session_ref": "ext:abc"}}, headers=ADMIN)
    assert r.status_code == 200


def test_history_with_ext_prefix_session_ref_case_variants(ext):
    # History never changes the session: a non-personal caller with an ext: session is refused
    # regardless of what the history claims.
    body = {"message": "hi", "host_context": {**HC, "session_ref": "eXt:zz"},
            "history": [{"role": "user", "text": "session_ref ext:zz"}]}
    assert ext.post("/v1/chat", json=body, headers=ADMIN).json()["error"]["code"] == "invalid_session_ref"


# session use + logging ---------------------------------------------------------------------


def test_repeat_guard_uses_token_session(ext):
    tok = mint(ext)["token"]
    first = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e2"}))[0].json()
    assert first["status"] == "execute"
    done = dict(widget_result(outcome='clicked "Add Blue shirt to cart"'), plan_id=first["plan_id"])
    again = pchat(ext, tok, llm=llm_action("ui_click", {"target": "e2"}), tool_results=[done])[0].json()
    assert again["status"] == "done" and "just completed" in again["answer"]


def test_revise_personal_uses_token_identity(ext):
    a, b = mint(ext, "a")["token"], mint(ext, "b")["token"]
    plan_id = pchat(ext, a, llm=llm_action("ui_click", {"target": "e3"}))[0].json()["plan"]["plan_id"]
    other = ext.post(f"/v1/revise/{plan_id}", json={"host_context": HC, "args": {}}, headers=bearer(b)).json()
    assert other["refusal_code"] == "plan_not_found"
    own = ext.post(f"/v1/revise/{plan_id}", json={"host_context": HC, "args": {}}, headers=bearer(a)).json()
    assert own["refusal_code"] == "ui_revise_unsupported"


def test_personal_token_never_logged(ext, ext_env, tmp_path, caplog):
    usage = tmp_path / "usage.jsonl"
    ext_env.setenv("COPILOT_USAGE_LOG", str(usage))
    tok = mint(ext)["token"]
    secret = tok.split("_", 3)[3]
    caplog.set_level(logging.DEBUG)
    pchat(ext, tok, llm=llm_action("ui_click", {"target": "e2"}))
    with patch("copilot.nodes.classify.llm.chat_completion", new_callable=AsyncMock) as m:
        m.return_value = '{"category":"outlier"}'
        ext.post("/v1/chat/stream", json={"message": "hi", "host_context": HC}, headers=bearer(tok)).read()
    blob = caplog.text + (usage.read_text() if usage.exists() else "")
    assert tok not in blob and secret not in blob


def test_client_events_do_not_spend_token_budget(ext, ext_env):
    ext_env.setenv("COPILOT_EXTENSION_RATE_PER_MIN", "2")
    tok = mint(ext)["token"]
    for _ in range(5):
        r = ext.post("/v1/events", json={"source": "extension", "events": [{"kind": "panel_open"}]}, headers=bearer(tok))
        assert r.status_code == 204
    assert [pchat(ext, tok, snapshot=None)[0].status_code for _ in range(3)] == [200, 200, 429]


def test_client_events_reject_invalid_personal_token(ext):
    r = ext.post("/v1/events", json={"events": []}, headers=bearer("wa_pt_ffffffffffff_" + "a" * 43))
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_token"


def test_rate_window_prunes_idle_keys():
    from copilot import principal as pr

    w = pr._Window()
    for i in range(pr._MAX_KEYS + 5):
        w.hit(f"ip{i}", per_min=10, now=1000.0)
    w.hit("fresh", per_min=10, now=2000.0)  # all earlier keys are idle (> 60 s old) → pruned
    assert len(w._minute) == 1
