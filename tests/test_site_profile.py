"""Tests for the per-deployment site profile loader (F1 Phase 1 + 3)."""

import json
import os

import pytest

from copilot.config import load_config, validate_config
from copilot.site_profile import (
    DEFAULT_PROFILE,
    SiteProfile,
    SiteProfileError,
    load_profile,
    parse_profile,
    reset_profile,
    site_profile,
)

_EXAMPLE_PROFILE = os.path.join(
    os.path.dirname(__file__), "..", "examples", "site_profile.example.json"
)


@pytest.fixture(autouse=True)
def _clean_profile_env(monkeypatch):
    monkeypatch.delenv("COPILOT_SITE_PROFILE_PATH", raising=False)
    monkeypatch.delenv("COPILOT_SITE_PROFILE", raising=False)
    reset_profile()
    yield
    reset_profile()


VALID = {
    "version": 1,
    "name": "ShopBot",
    "description": "the shopping assistant for Acme Store",
    "domain": "acme.example",
    "tone": "friendly and concise",
    "topic_scope": "products, orders, returns",
    "example_questions": ["Where is my order?", "Do you ship to Canada?"],
    "out_of_scope_handling": "politely decline non-shopping questions",
}


def test_parse_valid_profile():
    p = parse_profile(VALID)
    assert p.name == "ShopBot"
    assert p.description == "the shopping assistant for Acme Store"
    assert p.example_questions == ("Where is my order?", "Do you ship to Canada?")


def test_version_gate():
    with pytest.raises(SiteProfileError, match="version"):
        parse_profile({**VALID, "version": 2})


def test_unknown_keys_rejected():
    with pytest.raises(SiteProfileError, match="unknown"):
        parse_profile({**VALID, "allowed_roles": ["admin"]})


def test_name_and_description_required():
    with pytest.raises(SiteProfileError, match="requires"):
        parse_profile({"version": 1, "name": "x"})


def test_non_string_field_rejected():
    with pytest.raises(SiteProfileError, match="must be a string"):
        parse_profile({**VALID, "name": 123})


def test_control_chars_stripped():
    p = parse_profile({**VALID, "name": "Shop\x00Bot\x1b"})
    assert p.name == "ShopBot"


def test_field_length_hard_capped():
    p = parse_profile({**VALID, "description": "x" * 5000})
    assert len(p.description) == 2000


def test_example_questions_count_and_length_capped():
    p = parse_profile({**VALID, "example_questions": ["q" * 999] + [f"q{i}" for i in range(50)]})
    assert len(p.example_questions) <= 10
    assert all(len(q) <= 300 for q in p.example_questions)


def test_example_questions_must_be_list():
    with pytest.raises(SiteProfileError, match="example_questions"):
        parse_profile({**VALID, "example_questions": "not a list"})


def test_load_from_inline_env(monkeypatch):
    monkeypatch.setenv("COPILOT_SITE_PROFILE", json.dumps(VALID))
    p = load_profile()
    assert p is not None and p.name == "ShopBot"


def test_load_from_path_env(monkeypatch, tmp_path):
    f = tmp_path / "profile.json"
    f.write_text(json.dumps(VALID), encoding="utf-8")
    monkeypatch.setenv("COPILOT_SITE_PROFILE_PATH", str(f))
    p = load_profile()
    assert p is not None and p.domain == "acme.example"


def test_path_wins_over_inline(monkeypatch, tmp_path):
    f = tmp_path / "profile.json"
    f.write_text(json.dumps({**VALID, "name": "FromFile"}), encoding="utf-8")
    monkeypatch.setenv("COPILOT_SITE_PROFILE_PATH", str(f))
    monkeypatch.setenv("COPILOT_SITE_PROFILE", json.dumps({**VALID, "name": "FromInline"}))
    assert load_profile().name == "FromFile"


def test_unconfigured_returns_none():
    assert load_profile() is None


def test_broken_inline_fails_fast(monkeypatch):
    monkeypatch.setenv("COPILOT_SITE_PROFILE", "{not json")
    with pytest.raises(SiteProfileError, match="not valid JSON"):
        load_profile()


def test_missing_path_fails_fast(monkeypatch):
    monkeypatch.setenv("COPILOT_SITE_PROFILE_PATH", "/no/such/profile.json")
    with pytest.raises(SiteProfileError, match="could not load"):
        load_profile()


def test_singleton_caches_and_resets(monkeypatch):
    assert site_profile() is DEFAULT_PROFILE  # unconfigured → default
    monkeypatch.setenv("COPILOT_SITE_PROFILE", json.dumps(VALID))
    assert site_profile() is DEFAULT_PROFILE  # still cached from before
    reset_profile()
    assert site_profile().name == "ShopBot"  # reload picks up env


def test_default_profile_is_frozen():
    with pytest.raises(Exception):
        DEFAULT_PROFILE.name = "mutated"  # type: ignore[misc]
    assert isinstance(DEFAULT_PROFILE, SiteProfile)


# ---- startup fail-fast (Phase 3): validate_config surfaces a broken profile at boot ----

def test_validate_config_passes_when_unconfigured():
    validate_config(load_config())  # no profile env → no raise


def test_validate_config_passes_with_valid_profile(monkeypatch):
    monkeypatch.setenv("COPILOT_SITE_PROFILE", json.dumps(VALID))
    validate_config(load_config())  # valid → no raise


def test_validate_config_fails_fast_on_broken_profile(monkeypatch):
    monkeypatch.setenv("COPILOT_SITE_PROFILE", "{not json")
    with pytest.raises(RuntimeError, match="invalid site profile"):
        validate_config(load_config())


def test_validate_config_fails_fast_on_unknown_profile_keys(monkeypatch):
    monkeypatch.setenv("COPILOT_SITE_PROFILE", json.dumps({**VALID, "allowed_roles": ["admin"]}))
    with pytest.raises(RuntimeError, match="invalid site profile"):
        validate_config(load_config())


def test_shipped_example_profile_is_valid():
    with open(_EXAMPLE_PROFILE, encoding="utf-8") as f:
        profile = parse_profile(json.load(f))
    assert profile.name == "ShopBot"
    assert profile.domain == "shop.acme.example"
    assert len(profile.example_questions) == 3
