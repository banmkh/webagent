"""F1 Phase 4d: site-profile admin endpoints — draft → review → activate (never auto-activate)."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from copilot.site_profile import reset_profile, set_db_active_profile, site_profile


@pytest.fixture()
def app():
    # Import fresh at call time, NOT at module top: test_cors.py does importlib.reload(copilot.app),
    # which rebinds the module's _AuthError class. A stale module-level `app` reference would then
    # raise the reloaded class while its handler keys on the old one → the _AuthError → 401 handler
    # would not fire. A fresh import is always consistent with the current module.
    from copilot.app import app as _app

    return _app

_TOKEN = "admin-secret-xyz"
_DRAFT_JSON = (
    '{"version":1,"name":"ShopBot","description":"the Acme assistant","domain":"acme.example",'
    '"tone":"friendly","topic_scope":"orders","example_questions":["Where is my order?"],'
    '"out_of_scope_handling":"decline"}'
)


def _auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {_TOKEN}"}


@pytest.fixture()
def _admin_env(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", _TOKEN)
    monkeypatch.delenv("COPILOT_SITE_PROFILE", raising=False)
    monkeypatch.delenv("COPILOT_SITE_PROFILE_PATH", raising=False)
    set_db_active_profile(None)
    reset_profile()
    yield
    set_db_active_profile(None)
    reset_profile()


def test_draft_review_activate_flow(_admin_env, app):
    with patch("copilot.profile_drafter.llm.chat_completion", new_callable=AsyncMock) as mock_llm:
        mock_llm.return_value = _DRAFT_JSON
        with TestClient(app) as client:
            # draft
            r = client.post(
                "/v1/admin/site-profile/draft",
                headers=_auth(),
                json={"description": "Acme store that sells games"},
            )
            assert r.status_code == 200, r.text
            body = r.json()
            assert body["status"] == "draft" and body["version"] == 1
            assert body["profile"]["name"] == "ShopBot"

            # a draft NEVER auto-activates — site_profile() is still the default
            assert site_profile().name == ""

            # list + review
            versions = client.get("/v1/admin/site-profile", headers=_auth()).json()["versions"]
            assert versions[0]["version"] == 1 and versions[0]["status"] == "draft"
            got = client.get("/v1/admin/site-profile/1", headers=_auth()).json()
            assert got["profile"]["domain"] == "acme.example"

            # explicit human activation → now live
            act = client.post("/v1/admin/site-profile/1/activate", headers=_auth())
            assert act.status_code == 200 and act.json()["status"] == "active"
            assert site_profile().name == "ShopBot"


def test_admin_endpoints_require_a_token(_admin_env, app):
    with TestClient(app) as client:
        assert client.get("/v1/admin/site-profile").status_code == 401
        assert client.post("/v1/admin/site-profile/draft", json={"description": "x"}).status_code == 401
        assert client.post("/v1/admin/site-profile/1/activate").status_code == 401


def test_activate_unknown_version_404(_admin_env, app):
    with TestClient(app) as client:
        assert client.post("/v1/admin/site-profile/99/activate", headers=_auth()).status_code == 404
        assert client.get("/v1/admin/site-profile/99", headers=_auth()).status_code == 404


def test_draft_requires_description(_admin_env, app):
    with TestClient(app) as client:
        r = client.post("/v1/admin/site-profile/draft", headers=_auth(), json={"description": "   "})
        assert r.status_code == 400
