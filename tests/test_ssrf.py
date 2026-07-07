"""SSRF guard: pure IP classification + resolve-and-reject (no real network)."""

import pytest

from copilot.crawl import ssrf


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",       # loopback
        "10.0.0.5",        # private (RFC1918)
        "172.16.3.4",      # private
        "192.168.1.1",     # private
        "169.254.1.1",     # link-local
        "0.0.0.0",         # unspecified
        "224.0.0.1",       # multicast
        "::1",             # ipv6 loopback
        "fe80::1",         # ipv6 link-local
        "fc00::1",         # ipv6 unique-local (private)
        "not-an-ip",       # unparseable → fail closed
    ],
)
def test_blocked_ips(ip):
    assert ssrf.is_blocked_ip(ip) is True


@pytest.mark.parametrize("ip", ["8.8.8.8", "1.1.1.1", "93.184.216.34", "2606:2800:220:1::1"])
def test_public_ips_allowed(ip):
    assert ssrf.is_blocked_ip(ip) is False


def test_assert_url_rejects_non_http_scheme():
    with pytest.raises(ssrf.SsrfError):
        ssrf.assert_url_allowed("ftp://example.com/x")
    with pytest.raises(ssrf.SsrfError):
        ssrf.assert_url_allowed("file:///etc/passwd")


def test_assert_url_rejects_when_host_resolves_private(monkeypatch):
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: ["10.0.0.9"])
    with pytest.raises(ssrf.SsrfError):
        ssrf.assert_url_allowed("http://internal.evil.test/")


def test_assert_url_rejects_if_any_resolved_ip_is_private(monkeypatch):
    # A public + private mix must still be rejected (DNS-rebind defense).
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: ["8.8.8.8", "127.0.0.1"])
    with pytest.raises(ssrf.SsrfError):
        ssrf.assert_url_allowed("http://mixed.test/")


def test_assert_url_allows_public_host(monkeypatch):
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: ["93.184.216.34"])
    ssrf.assert_url_allowed("https://example.com/page")  # no raise


def test_allow_private_opt_in_permits_loopback(monkeypatch):
    # DEV opt-in: a loopback host is allowed only when allow_private=True.
    monkeypatch.setattr(ssrf, "resolve_host", lambda host: ["127.0.0.1"])
    with pytest.raises(ssrf.SsrfError):
        ssrf.assert_url_allowed("http://localhost:8080/")  # default still fails closed
    ssrf.assert_url_allowed("http://localhost:8080/", allow_private=True)  # no raise


def test_allow_private_still_requires_http_scheme():
    # Even with the dev opt-in, non-http/https schemes are rejected.
    with pytest.raises(ssrf.SsrfError):
        ssrf.assert_url_allowed("file:///etc/passwd", allow_private=True)
