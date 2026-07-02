"""CORS middleware: origin allowlist via COPILOT_CORS_ORIGINS.

The middleware is attached at module import (FastAPI requires middleware before
startup), so these tests reload copilot.app under a patched env and restore the
clean module afterwards so later tests see the default (no-CORS) app.
"""

import importlib

import pytest
from fastapi.testclient import TestClient

import copilot.app


@pytest.fixture()
def make_app(monkeypatch):
    """Reload copilot.app with COPILOT_CORS_ORIGINS set to `origins`."""

    def _make(origins: str | None):
        if origins is None:
            monkeypatch.delenv("COPILOT_CORS_ORIGINS", raising=False)
        else:
            monkeypatch.setenv("COPILOT_CORS_ORIGINS", origins)
        # Keep startup inert regardless of the ambient env.
        monkeypatch.setattr("copilot.knowledge.init_knowledge_index", lambda cfg, embedder=None: None)
        importlib.reload(copilot.app)
        return copilot.app.app

    yield _make
    # Undo env patches, then rebuild the module so its import-time CORS state
    # matches the restored environment for every test that runs after us.
    monkeypatch.undo()
    importlib.reload(copilot.app)


def test_preflight_allows_configured_origin(make_app):
    app = make_app("https://shop.example,https://docs.example")
    with TestClient(app) as client:
        resp = client.options(
            "/v1/chat",
            headers={
                "Origin": "https://shop.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "https://shop.example"
    allowed_headers = resp.headers.get("access-control-allow-headers", "").lower()
    assert "authorization" in allowed_headers


def test_preflight_rejects_unlisted_origin(make_app):
    app = make_app("https://shop.example")
    with TestClient(app) as client:
        resp = client.options(
            "/v1/chat",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
            },
        )
    assert "access-control-allow-origin" not in resp.headers


def test_simple_request_gets_cors_header(make_app):
    app = make_app("https://shop.example")
    with TestClient(app) as client:
        resp = client.get("/healthz", headers={"Origin": "https://shop.example"})
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == "https://shop.example"


def test_no_cors_headers_when_unset(make_app):
    app = make_app(None)
    with TestClient(app) as client:
        resp = client.get("/healthz", headers={"Origin": "https://shop.example"})
    assert resp.status_code == 200
    assert "access-control-allow-origin" not in resp.headers
