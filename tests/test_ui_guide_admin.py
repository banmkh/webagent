"""Host UI Guide admin endpoints: upload / fetch-well-known into a DRAFT, activate with a diff.

The guide never goes live without an explicit activate, the fetch URL comes only from
COPILOT_SITE_ORIGIN, and nothing here runs per chat. HTTP is faked (no network).
"""

import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from copilot.crawl.fetcher import Fetched
from copilot.crawl.ssrf import SsrfError
from copilot.site_profile import parse_ui_guide, reset_profile, set_db_active_profile, site_profile

TOKEN = "admin-secret-xyz"
ORIGIN = "http://shop.test:8080"
GUIDE = {
    "version": 1,
    "site_map": [{"path": "#/cart", "purpose": "Cart"}],
    "sensitive_elements": [{"match": {"text": "Remove"}, "level": "L2"}],
    "forbidden_paths": ["#/account"],
}
URL = ORIGIN + "/.well-known/copilot-guide.json"


def auth():
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", TOKEN)
    monkeypatch.setenv("COPILOT_SITE_ORIGIN", ORIGIN)
    monkeypatch.delenv("COPILOT_SITE_PROFILE", raising=False)
    monkeypatch.delenv("COPILOT_SITE_PROFILE_PATH", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("CRAWL_ALLOW_PRIVATE", raising=False)
    set_db_active_profile(None)
    reset_profile()
    yield
    set_db_active_profile(None)
    reset_profile()


@pytest.fixture()
def client():
    from copilot.app import app

    with TestClient(app) as c:
        yield c


class FakeFetcher:
    """Stands in for HttpFetcher: records constructor args + URLs, returns a canned Fetched."""

    instances: list["FakeFetcher"] = []
    response = Fetched(url=URL, status=200, content_type="application/json; charset=utf-8", text=json.dumps(GUIDE))
    raises: Exception | None = None

    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.urls: list[str] = []
        FakeFetcher.instances.append(self)

    def __call__(self, url):
        self.urls.append(url)
        if FakeFetcher.raises is not None:
            raise FakeFetcher.raises
        return FakeFetcher.response

    def close(self):
        pass


@pytest.fixture()
def fake_fetcher():
    FakeFetcher.instances = []
    FakeFetcher.response = Fetched(url=URL, status=200, content_type="application/json; charset=utf-8", text=json.dumps(GUIDE))
    FakeFetcher.raises = None
    with patch("copilot.crawl.fetcher.HttpFetcher", FakeFetcher):
        yield FakeFetcher


def fetch(client, **body):
    return client.post("/v1/admin/site-profile/ui-guide/fetch-well-known", headers=auth(), json=body)


def test_upload_requires_admin_token_401(client):
    assert client.put("/v1/admin/site-profile/ui-guide", json={"ui_guide": GUIDE}).status_code == 401
    assert client.put("/v1/admin/site-profile/ui-guide", json={"ui_guide": GUIDE}, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.post("/v1/admin/site-profile/ui-guide/fetch-well-known", json={}).status_code == 401


def test_upload_creates_draft_not_active(client):
    r = client.put("/v1/admin/site-profile/ui-guide", headers=auth(), json={"ui_guide": GUIDE})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "draft" and body["source"] == "upload" and body["version"] == 1
    assert body["ui_guide_sha256"] == parse_ui_guide(GUIDE).content_sha256
    assert site_profile().ui_guide is None  # a draft never takes effect
    listing = client.get("/v1/admin/site-profile", headers=auth()).json()["versions"]
    assert listing[0]["status"] == "draft"
    got = client.get("/v1/admin/site-profile/1", headers=auth()).json()["profile"]
    assert got["ui_guide"]["forbidden_paths"] == ["#/account"]


def test_upload_invalid_400(client):
    r = client.put("/v1/admin/site-profile/ui-guide", headers=auth(), json={"ui_guide": {**GUIDE, "bogus": 1}})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_ui_guide"
    assert client.get("/v1/admin/site-profile", headers=auth()).json()["versions"] == []


def test_upload_unknown_base_version_404(client):
    r = client.put("/v1/admin/site-profile/ui-guide", headers=auth(), json={"ui_guide": GUIDE, "base_version": 9})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_fetch_url_only_from_site_origin(client, fake_fetcher):
    r = fetch(client, url="http://evil.test/guide.json", base_version=None)
    assert r.status_code == 200, r.text
    assert [f.urls for f in fake_fetcher.instances] == [[URL]]
    assert r.json()["url"] == URL


def test_fetch_site_origin_unset_400(client, fake_fetcher, monkeypatch):
    monkeypatch.delenv("COPILOT_SITE_ORIGIN")
    r = fetch(client)
    assert r.status_code == 400 and r.json()["error"]["code"] == "site_origin_unset"
    assert fake_fetcher.instances == []


def test_fetch_ssrf_rejected_400(client, fake_fetcher):
    fake_fetcher.raises = SsrfError("non-public address")
    r = fetch(client)
    assert r.status_code == 400 and r.json()["error"]["code"] == "ssrf_rejected"


def test_fetch_non_json_content_type_502(client, fake_fetcher):
    fake_fetcher.response = Fetched(url=URL, status=200, content_type="text/html", text=json.dumps(GUIDE))
    r = fetch(client)
    assert r.status_code == 502 and r.json()["error"]["code"] == "guide_bad_content_type"


def test_fetch_redirect_status_502(client, fake_fetcher):
    fake_fetcher.response = Fetched(url=URL, status=302, content_type="text/html", text="")
    r = fetch(client)
    assert r.status_code == 502 and r.json()["error"]["code"] == "guide_fetch_failed"
    fake_fetcher.response = Fetched(url=URL, status=404, content_type="text/html", text="")
    assert fetch(client).status_code == 502


def test_fetch_truncated_413(client, fake_fetcher):
    fake_fetcher.response = Fetched(url=URL, status=200, content_type="application/json", text="{", truncated=True)
    r = fetch(client)
    assert r.status_code == 413 and r.json()["error"]["code"] == "guide_too_large"


def test_fetch_invalid_guide_400(client, fake_fetcher):
    fake_fetcher.response = Fetched(url=URL, status=200, content_type="application/json", text="not json")
    assert fetch(client).json()["error"]["code"] == "invalid_ui_guide"
    fake_fetcher.response = Fetched(url=URL, status=200, content_type="application/json", text='{"bogus": 1}')
    assert fetch(client).status_code == 400


def test_fetch_fetcher_args(client, fake_fetcher, monkeypatch):
    monkeypatch.setenv("CRAWL_ALLOW_PRIVATE", "true")
    monkeypatch.setenv("CRAWL_USER_AGENT", "ua-test/1")
    fetch(client)
    assert fake_fetcher.instances[0].kwargs == {
        "timeout": 5.0, "user_agent": "ua-test/1", "allow_private": True, "max_bytes": 65536,
    }
    fake_fetcher.instances.clear()
    monkeypatch.delenv("CRAWL_ALLOW_PRIVATE")
    fetch(client)
    assert fake_fetcher.instances[0].kwargs["allow_private"] is False


def test_fetch_success_draft_source_well_known_hash(client, fake_fetcher):
    r = fetch(client)
    body = r.json()
    assert r.status_code == 200 and body["status"] == "draft" and body["source"] == "well_known"
    assert body["ui_guide_sha256"] == parse_ui_guide(GUIDE).content_sha256
    assert client.get("/v1/admin/site-profile", headers=auth()).json()["versions"][0]["source"] == "well_known"
    assert site_profile().ui_guide is None


def test_fetch_keeps_active_profile_framing(client, fake_fetcher):
    store = client.app.state.profile_store
    store._rows[1] = {
        "version": 1, "status": "active", "source": "manual", "created_at": None,
        "profile": {"version": 1, "name": "ShopBot", "description": "the shop"},
    }
    store._next = 2
    body = fetch(client).json()
    profile = client.get(f"/v1/admin/site-profile/{body['version']}", headers=auth()).json()["profile"]
    assert profile["name"] == "ShopBot" and profile["ui_guide"]["forbidden_paths"] == ["#/account"]


def test_fetch_never_on_chat(client, monkeypatch):
    monkeypatch.setenv("COPILOT_UI_AGENT_ENABLED", "true")
    from tests.test_ui_chat import shop_snapshot

    with patch("copilot.crawl.fetcher.HttpFetcher") as ctor, \
         patch("copilot.nodes.classify.llm.chat_completion") as llm_mock:
        async def fake(messages, **kw):
            return '{"category":"outlier"}'
        llm_mock.side_effect = fake
        r = client.post(
            "/v1/chat",
            json={"message": "do it", "host_context": {"session_ref": "s", "user_ref": "u"}, "dom_snapshot": shop_snapshot(ORIGIN)},
            headers=auth(),
        )
    assert r.status_code == 200
    ctor.assert_not_called()


def test_activate_sets_guide_and_returns_diff(client):
    first = client.put("/v1/admin/site-profile/ui-guide", headers=auth(), json={"ui_guide": GUIDE}).json()
    act = client.post(f"/v1/admin/site-profile/{first['version']}/activate", headers=auth())
    assert act.status_code == 200
    expected = parse_ui_guide(GUIDE).content_sha256
    assert act.json()["ui_guide"] == {"sha256": expected, "previous_sha256": "", "changed": True}
    assert site_profile().ui_guide is not None and site_profile().ui_guide.content_sha256 == expected

    changed = client.put("/v1/admin/site-profile/ui-guide", headers=auth(), json={"ui_guide": {**GUIDE, "notes": "v2"}}).json()
    act2 = client.post(f"/v1/admin/site-profile/{changed['version']}/activate", headers=auth()).json()
    assert act2["ui_guide"]["previous_sha256"] == expected and act2["ui_guide"]["changed"] is True
    again = client.post(f"/v1/admin/site-profile/{changed['version']}/activate", headers=auth()).json()
    assert again["ui_guide"]["changed"] is False


def test_activate_invalid_stored_guide_422_not_activated(client):
    store = client.app.state.profile_store
    store._rows[1] = {
        "version": 1, "status": "draft", "source": "upload", "created_at": None,
        "profile": {"version": 1, "name": "x", "description": "y", "ui_guide": {"bogus": 1}},
    }
    r = client.post("/v1/admin/site-profile/1/activate", headers=auth())
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_ui_guide"
    assert store._rows[1]["status"] == "draft"
    assert site_profile().ui_guide is None


def test_activate_unknown_version_still_404(client):
    assert client.post("/v1/admin/site-profile/77/activate", headers=auth()).status_code == 404
