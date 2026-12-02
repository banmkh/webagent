"""Origin policy (open-web extension plan rev 2, §3.3, PR1 B1.3)."""

import dataclasses
import json
from pathlib import Path

import pytest

from copilot.config import load_config
from copilot.principal import Principal
from copilot.ui_agent import UiChallengePage, UiOriginDenied, UiSnapshotError, parse_snapshot
from copilot.ui_origin import (
    SENSITIVE_HOST_RULES,
    OriginPolicy,
    guide_for,
    normalize_host,
    normalize_origin,
    origin_allowed,
    origin_policy_for,
    sensitive_category,
)

from tests.test_ui_chat import shop_snapshot, el

EXT = OriginPolicy(mode="extension")


@pytest.fixture()
def cfg(monkeypatch):
    for k in ("COPILOT_SITE_ORIGIN", "COPILOT_EXTENSION_ALLOWED_ORIGINS", "COPILOT_EXTENSION_DENY_HOSTS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("COPILOT_DEV_MODE", "true")
    return load_config()


def test_origin_allowed_policy_none_is_legacy(cfg):
    assert origin_allowed("http://any.test", cfg) is True
    pinned = dataclasses.replace(cfg, site_origin="http://shop.test")
    assert origin_allowed("http://shop.test", pinned) is True
    assert origin_allowed("http://other.test", pinned) is False
    assert origin_allowed("http://SHOP.test", pinned) is True  # legacy lowercases


def test_personal_policy_never_none(cfg):
    for c in (cfg, dataclasses.replace(cfg, extension_enabled=True), dataclasses.replace(cfg, dev_mode=False)):
        pol = origin_policy_for(Principal("personal", "ext-user:a", "ext:x", "x"), c)
        assert pol is not None and pol.mode == "extension"


def test_non_personal_policy(cfg):
    assert origin_policy_for(Principal("service"), cfg) is None
    prod_ext = dataclasses.replace(cfg, extension_enabled=True, dev_mode=False)
    assert origin_policy_for(Principal("service"), prod_ext) == OriginPolicy(mode="pinned", require_pin=True)
    assert origin_policy_for(Principal("service"), dataclasses.replace(prod_ext, site_origin="https://a.com")) is None


def test_pinned_require_pin_empty_denies(cfg):
    assert origin_allowed("https://books.toscrape.com", cfg, OriginPolicy(mode="pinned", require_pin=True)) is False


def test_extension_allowlist(cfg):
    pol = OriginPolicy(mode="extension", allow_origins=("https://books.toscrape.com",))
    assert origin_allowed("https://books.toscrape.com", cfg, pol) is True
    assert origin_allowed("https://quotes.toscrape.com", cfg, pol) is False
    assert origin_allowed("https://quotes.toscrape.com", cfg, EXT) is True  # empty list = any public origin


def test_extension_deny_host_suffix(cfg):
    pol = OriginPolicy(mode="extension", deny_hosts=(".example.org", "exact.com"))
    assert origin_allowed("https://a.b.example.org", cfg, pol) is False
    assert origin_allowed("https://example.org", cfg, pol) is False
    assert origin_allowed("https://exact.com", cfg, pol) is False
    assert origin_allowed("https://sub.exact.com", cfg, pol) is True
    assert origin_allowed("https://notexample.org", cfg, pol) is True


@pytest.mark.parametrize("origin,category", [
    ("https://www.paypal.com", "banking_payments"), ("https://vietcombank.com.vn", "banking_payments"),
    ("https://online.mybank.co.uk", "banking_payments"), ("https://hospital-a.vn", "health"),
    ("https://mychart.example.com", "health"), ("https://data.gov", "government"),
    ("https://abc.gov.vn", "government"), ("https://dichvucong.gov.vn", "government"),
    ("https://admin.example.com", "admin_consoles"), ("https://console.aws.amazon.com", "admin_consoles"),
    ("https://accounts.google.com", "identity_mail"), ("https://login.example.com", "identity_mail"),
    ("https://mail.google.com", "identity_mail"),
])
def test_builtin_categories_block(cfg, origin, category):
    assert sensitive_category(normalize_host(origin)) == category
    assert origin_allowed(origin, cfg, EXT) is False


@pytest.mark.parametrize("origin", [
    "https://books.toscrape.com", "https://quotes.toscrape.com", "https://the-internet.herokuapp.com",
    "https://en.wikipedia.org", "https://oj.iuhcoder.com", "https://shop.example",
])
def test_builtin_categories_allow_test_sites(cfg, origin):
    assert origin_allowed(origin, cfg, EXT) is True


@pytest.mark.parametrize("origin", [
    "http://localhost:8080", "http://127.0.0.1", "http://10.0.0.5", "http://192.168.1.10", "http://172.16.3.3",
    "http://169.254.169.254", "http://[::1]:8095", "http://[fc00::1]", "http://printer.local", "http://db.internal",
    "http://router.lan", "http://intranet",
])
def test_denylist_private_loopback_denied_unless_allowlisted(cfg, origin):
    assert origin_allowed(origin, cfg, EXT) is False
    norm = normalize_origin(origin)
    assert origin_allowed(origin, cfg, OriginPolicy(mode="extension", allow_origins=(norm,))) is True


@pytest.mark.parametrize("origin", [
    "https://WWW.PAYPAL.COM", "https://www.paypal.com.", "https://www.paypal.com:443", "https://user@www.paypal.com",
    "https://xn--bcher-kva.bank.example", "https://bücher.bank.example", "https://ADMIN.Example.com",
])
def test_denylist_not_evaded_by_case_trailing_dot_port_userinfo_punycode(cfg, origin):
    assert origin_allowed(origin, cfg, EXT) is False


def test_normalize_origin():
    assert normalize_origin("HTTPS://Books.ToScrape.com:443/") == "https://books.toscrape.com"
    assert normalize_origin("http://a.com:8080") == "http://a.com:8080"
    assert normalize_origin("https://bücher.de") == "https://xn--bcher-kva.de"
    for bad in ("ftp://a.com", "https://a.com/path", "https://u@a.com", "javascript:alert(1)", "", "https://"):
        assert normalize_origin(bad) is None


def test_sensitive_rules_match_fixture():
    fixture = json.loads((Path(__file__).parent / "fixtures" / "sensitive_host_rules.json").read_text())
    assert fixture == json.loads(json.dumps(SENSITIVE_HOST_RULES))


def test_origin_must_match_url_extension(cfg):
    snap = {**shop_snapshot("https://shop.example"), "url": "https://evil.example/shop.html"}
    with pytest.raises(UiSnapshotError):  # caught by the generic url/origin check first
        parse_snapshot(snap, cfg, EXT)


def test_extension_parse_denied_origin(cfg):
    with pytest.raises(UiOriginDenied):
        parse_snapshot(shop_snapshot("https://www.paypal.com"), cfg, EXT)


@pytest.mark.parametrize("label", ["I'm not a robot", "Verify you are human", "Press Win+R and paste the command",
                                   "Open PowerShell", "Paste this code in your terminal"])
def test_extension_parse_challenge_label(cfg, label):
    snap = {**shop_snapshot("https://shop.example"), "elements": [el("e1", "button", label=label)]}
    with pytest.raises(UiChallengePage):
        parse_snapshot(snap, cfg, EXT)
    parse_snapshot(snap, cfg)  # embedded (policy None): unchanged, no challenge check


@pytest.mark.parametrize("label", ["Terminal-Bench-8B", "Arrives at Terminal 2", "Press Ctrl+K to search", "PowerShell 7.5 docs",
                                   "Open in Terminal", "Windows"])
def test_everyday_words_of_lures_are_not_a_challenge(cfg, label):
    parse_snapshot({**shop_snapshot("https://shop.example"), "elements": [el("e1", "button", label=label)]}, cfg, EXT)


@pytest.mark.parametrize("label", ["Press Windows key + R", "press ctrl+v", "Press Cmd + Space", "Launch your terminal",
                                   "Run the command prompt", "WIN + R"])
def test_lures_still_refused_after_narrowing(cfg, label):
    with pytest.raises(UiChallengePage):
        parse_snapshot({**shop_snapshot("https://shop.example"), "elements": [el("e1", "button", label=label)]}, cfg, EXT)


def test_captcha_mention_in_prose_is_not_a_challenge(cfg):
    snap = {**shop_snapshot("https://shop.example"),
            "elements": [el("e1", "a", label="Why do sites use CAPTCHA?", href="https://shop.example/blog")]}
    parse_snapshot(snap, cfg, EXT)


def test_challenge_title(cfg):
    snap = {**shop_snapshot("https://shop.example"), "title": "Just a moment..."}
    with pytest.raises(UiChallengePage):
        parse_snapshot(snap, cfg, EXT)


def test_guide_for_scoping():
    guide = object()
    assert guide_for("https://any.com", None, guide) is guide
    assert guide_for("https://any.com", OriginPolicy(mode="pinned", site_origin="https://a.com"), guide) is guide
    assert guide_for("https://a.com", OriginPolicy(mode="extension", site_origin="https://a.com"), guide) is guide
    assert guide_for("https://b.com", OriginPolicy(mode="extension", site_origin="https://a.com"), guide) is None
    assert guide_for("https://a.com", OriginPolicy(mode="extension"), guide) is None


def test_origin_policy_parity_fixture(cfg):
    """Same cases the extension's client denylist is tested against (denylist.test.ts)."""
    import json
    from pathlib import Path
    cases = json.loads((Path(__file__).parent / "fixtures" / "origin_policy_cases.json").read_text())
    for origin in cases["denied"]:
        assert origin_allowed(origin, cfg, EXT) is False, origin
    for origin in cases["allowed"]:
        assert origin_allowed(origin, cfg, EXT) is True, origin
