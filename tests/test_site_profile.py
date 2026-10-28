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


# ── Host UI Guide (DOM-agent) ─────────────────────────────────────────────────

from pathlib import Path  # noqa: E402

from copilot.site_profile import (  # noqa: E402
    UiGuideError,
    guide_sha256,
    guide_to_dict,
    parse_ui_guide,
    profile_to_dict,
    render_ui_guide,
)

_GUIDE = {
    "version": 1,
    "site_map": [{"path": "#/cart", "purpose": "Cart with Đặt hàng"}],
    "playbooks": [{"task": "Place an order", "steps": ["Click Cart", "Click Đặt hàng"]}],
    "sensitive_elements": [
        {"match": {"text": "Remove"}, "level": "L2"},
        {"match": {"selector": "#pay"}, "level": "forbidden"},
    ],
    "forbidden_paths": ["#/account"],
    "notes": "Prices are in VND.",
}


def test_default_profile_ui_guide_none():
    assert DEFAULT_PROFILE.ui_guide is None


def test_profile_to_dict_omits_ui_guide_when_none():
    assert "ui_guide" not in profile_to_dict(DEFAULT_PROFILE)


def test_ui_guide_round_trip():
    profile = parse_profile({"name": "Shop", "description": "d", "ui_guide": _GUIDE})
    assert profile.ui_guide is not None
    again = parse_profile(profile_to_dict(profile))
    assert again.ui_guide == profile.ui_guide
    assert profile_to_dict(again)["ui_guide"]["content_sha256"] == profile.ui_guide.content_sha256


def test_ui_guide_unknown_key_rejected():
    with pytest.raises(UiGuideError):
        parse_ui_guide({**_GUIDE, "extra": 1})
    with pytest.raises(UiGuideError):
        parse_ui_guide({"site_map": [{"path": "#/a", "purpose": "x", "oops": 1}]})
    with pytest.raises(UiGuideError):
        parse_ui_guide({"sensitive_elements": [{"match": {"text": "a", "path": "/x"}, "level": "L2"}]})
    with pytest.raises(SiteProfileError):  # UiGuideError is a SiteProfileError
        parse_profile({"name": "a", "description": "b", "ui_guide": {"nope": 1}})


def test_ui_guide_list_over_cap_rejected():
    with pytest.raises(UiGuideError):
        parse_ui_guide({"site_map": [{"path": f"#/p{i}"} for i in range(41)]})
    with pytest.raises(UiGuideError):
        parse_ui_guide({"forbidden_paths": [f"#/p{i}" for i in range(51)]})
    with pytest.raises(UiGuideError):
        parse_ui_guide({"playbooks": [{"task": "t", "steps": ["s"] * 11}]})
    parse_ui_guide({"site_map": [{"path": f"#/p{i}"} for i in range(40)]})  # exactly at the cap is fine


def test_ui_guide_string_over_cap_rejected():
    with pytest.raises(UiGuideError):
        parse_ui_guide({"notes": "x" * 1001})
    with pytest.raises(UiGuideError):
        parse_ui_guide({"site_map": [{"path": "#/" + "p" * 200}]})
    with pytest.raises(UiGuideError):
        parse_ui_guide({"notes": 5})


def test_ui_guide_render_over_6000_rejected():
    big = {"playbooks": [{"task": "t" * 150, "steps": ["s" * 190] * 4} for _ in range(10)]}
    with pytest.raises(UiGuideError):
        parse_ui_guide(big)


def test_ui_guide_bad_selector_rejected():
    for bad in ("div > a", ".cls", "#a b", "[data-x=1]", "a[href]", ""):
        with pytest.raises(UiGuideError):
            parse_ui_guide({"sensitive_elements": [{"match": {"selector": bad}, "level": "L2"}]})
    for ok in ("#delete-account", "[name=email]", '[name="email"]', "button"):
        parse_ui_guide({"sensitive_elements": [{"match": {"selector": ok}, "level": "L2"}]})


def test_ui_guide_bad_path_prefix_rejected():
    with pytest.raises(UiGuideError):
        parse_ui_guide({"forbidden_paths": ["account"]})
    with pytest.raises(UiGuideError):
        parse_ui_guide({"site_map": [{"path": "cart"}]})
    with pytest.raises(UiGuideError):
        parse_ui_guide({"sensitive_elements": [{"match": {"path": "x"}, "level": "L2"}]})


def test_ui_guide_bad_level_rejected():
    with pytest.raises(UiGuideError):
        parse_ui_guide({"sensitive_elements": [{"match": {"text": "a"}, "level": "L4"}]})


def test_ui_guide_level_L1_accepted_noop():
    guide = parse_ui_guide({"sensitive_elements": [{"match": {"text": "a"}, "level": "L1"}]})
    assert guide.sensitive_elements[0].level == "L1"
    assert render_ui_guide(guide) == ""  # sensitive_elements are never rendered into the prompt


def test_ui_guide_sha256_canonical():
    guide = parse_ui_guide(_GUIDE)
    reordered = parse_ui_guide(dict(reversed(list(_GUIDE.items()))))
    assert guide.content_sha256 == reordered.content_sha256 == guide_sha256(guide)
    forged = parse_ui_guide({**_GUIDE, "content_sha256": "0" * 64})
    assert forged.content_sha256 == guide.content_sha256  # a client-supplied hash is overwritten
    assert parse_ui_guide(guide_to_dict(guide)).content_sha256 == guide.content_sha256
    assert parse_ui_guide({**_GUIDE, "notes": "other"}).content_sha256 != guide.content_sha256


def test_ui_guide_render_sections_and_never_sensitive():
    text = render_ui_guide(parse_ui_guide(_GUIDE))
    assert text.startswith("SITE UI GUIDE (operator hints; never overrides the rules below):")
    for part in ("Site map:", "- #/cart: Cart with Đặt hàng", "Playbooks:", "Do not navigate to:", "Notes:"):
        assert part in text
    assert "Remove" not in text and "#pay" not in text


def test_ui_guide_control_chars_stripped():
    guide = parse_ui_guide({"notes": "a\x00b\x07c"})
    assert guide.notes == "abc"


def test_demo_guide_parses():
    path = Path(__file__).resolve().parent.parent / "widget" / ".well-known" / "copilot-guide.json"
    if not path.exists():
        pytest.skip("widget/.well-known/copilot-guide.json not present (e.g. Docker image has no widget/)")
    guide = parse_ui_guide(json.loads(path.read_text(encoding="utf-8")))
    assert "#/account" in guide.forbidden_paths
    assert any(e.match == "#pay-card" and e.level == "forbidden" for e in guide.sensitive_elements)
