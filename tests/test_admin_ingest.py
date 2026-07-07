"""Direct-ingest endpoint: admin token required; DB required; body validated."""

import pytest
from fastapi.testclient import TestClient

from copilot.app import app

_DOC = {"url": "http://localhost:5173/game/1", "content": "Half-Life is a game."}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as c:
        yield c


def test_ingest_requires_token_when_none_configured(client, monkeypatch):
    monkeypatch.delenv("COPILOT_SERVICE_TOKEN", raising=False)
    resp = client.post("/v1/admin/ingest", json={"documents": [_DOC]})
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] in ("missing_token", "invalid_token")


def test_ingest_rejects_wrong_token(client, monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "s3cret-token")
    resp = client.post(
        "/v1/admin/ingest",
        json={"documents": [_DOC]},
        headers={"Authorization": "Bearer wrong"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "invalid_token"


def test_ingest_authorized_but_no_database_returns_503(client, monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "s3cret-token")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    resp = client.post(
        "/v1/admin/ingest",
        json={"documents": [_DOC]},
        headers={"Authorization": "Bearer s3cret-token"},
    )
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "db_unavailable"


def test_ingest_missing_documents_field_is_422(client, monkeypatch):
    monkeypatch.setenv("COPILOT_SERVICE_TOKEN", "s3cret-token")
    resp = client.post(
        "/v1/admin/ingest",
        json={"site": "example.com"},
        headers={"Authorization": "Bearer s3cret-token"},
    )
    assert resp.status_code == 422
