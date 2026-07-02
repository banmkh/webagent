"""Admin crawl endpoint auth: a service token is REQUIRED even in dev."""

import pytest
from fastapi.testclient import TestClient

from copilot.app import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as c:
        yield c


def test_crawl_requires_token_when_none_configured(client, monkeypatch):
    # Even with no COPILOT_SERVICE_TOKEN set (dev), the admin endpoint must 401.
    monkeypatch.delenv("COPILOT_SERVICE_TOKEN", raising=False)
    resp = client.post("/v1/admin/crawl", json={"base_url": "http://example.com/"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] in ("missing_token", "invalid_token")


def test_crawl_rejects_missing_header_when_token_set(client, monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "s3cret-token")
    resp = client.post("/v1/admin/crawl", json={"base_url": "http://example.com/"})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "missing_token"


def test_crawl_rejects_wrong_token(client, monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "s3cret-token")
    resp = client.post(
        "/v1/admin/crawl",
        json={"base_url": "http://example.com/"},
        headers={"Authorization": "Bearer wrong"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_token"


def test_crawl_authorized_but_no_database_returns_503(client, monkeypatch):
    # Correct token, but DATABASE_URL unset → crawler unavailable (503), not a crash.
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "s3cret-token")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    resp = client.post(
        "/v1/admin/crawl",
        json={"base_url": "http://example.com/"},
        headers={"Authorization": "Bearer s3cret-token"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "db_unavailable"
