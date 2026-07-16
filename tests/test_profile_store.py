"""F1 Phase 4: versioned profile store (in-memory) + the site_profile() DB-active wiring."""

import asyncio
import json

import pytest

from copilot.profile_store import InMemorySiteProfileStore, ProfileNotFound
from copilot.site_profile import (
    DEFAULT_PROFILE,
    SiteProfile,
    parse_profile,
    reset_profile,
    set_db_active_profile,
    site_profile,
)

SHOP = parse_profile({"version": 1, "name": "ShopBot", "description": "acme assistant", "domain": "acme.example"})
BLOG = parse_profile({"version": 1, "name": "BlogBot", "description": "blog helper"})


def _run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("COPILOT_SITE_PROFILE_PATH", raising=False)
    monkeypatch.delenv("COPILOT_SITE_PROFILE", raising=False)
    set_db_active_profile(None)
    reset_profile()
    yield
    set_db_active_profile(None)
    reset_profile()


# ---------------- store ----------------

def test_save_draft_returns_increasing_versions():
    s = InMemorySiteProfileStore()
    assert _run(s.save_draft(SHOP)) == 1
    assert _run(s.save_draft(BLOG)) == 2


def test_list_versions_newest_first_metadata_only():
    s = InMemorySiteProfileStore()
    _run(s.save_draft(SHOP))
    _run(s.save_draft(BLOG))
    rows = _run(s.list_versions())
    assert [r["version"] for r in rows] == [2, 1]
    assert rows[0]["name"] == "BlogBot" and rows[0]["status"] == "draft"
    assert "profile" not in rows[0]  # list view is metadata only


def test_get_reconstructs_profile():
    s = InMemorySiteProfileStore()
    _run(s.save_draft(SHOP))
    got = _run(s.get(1))
    assert isinstance(got, SiteProfile) and got.name == "ShopBot" and got.domain == "acme.example"


def test_activate_makes_exactly_one_active():
    s = InMemorySiteProfileStore()
    _run(s.save_draft(SHOP))
    _run(s.save_draft(BLOG))
    _run(s.activate(1))
    assert _run(s.get_active()).name == "ShopBot"
    _run(s.activate(2))  # activating another deactivates the first
    active = [r for r in _run(s.list_versions()) if r["status"] == "active"]
    assert len(active) == 1 and active[0]["version"] == 2
    assert _run(s.get_active()).name == "BlogBot"


def test_activate_missing_version_raises():
    s = InMemorySiteProfileStore()
    with pytest.raises(ProfileNotFound):
        _run(s.activate(99))


def test_get_active_none_when_no_active():
    s = InMemorySiteProfileStore()
    _run(s.save_draft(SHOP))
    assert _run(s.get_active()) is None


# ---------------- site_profile() DB-active wiring ----------------

def test_db_active_used_when_no_env():
    set_db_active_profile(SHOP)
    assert site_profile().name == "ShopBot"


def test_env_overrides_db_active(monkeypatch):
    set_db_active_profile(SHOP)
    monkeypatch.setenv("COPILOT_SITE_PROFILE", json.dumps({"version": 1, "name": "EnvBot", "description": "env"}))
    reset_profile()
    assert site_profile().name == "EnvBot"  # explicit env/file wins over DB-active


def test_default_when_neither_env_nor_db():
    assert site_profile() is DEFAULT_PROFILE


def test_set_db_active_none_reverts_to_default():
    set_db_active_profile(SHOP)
    assert site_profile().name == "ShopBot"
    set_db_active_profile(None)
    assert site_profile() is DEFAULT_PROFILE
