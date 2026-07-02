"""SSRF guard: reject URLs that resolve to non-public addresses before any fetch.

The IP classifier (`is_blocked_ip`) is a pure function — unit-tested without network.
`assert_url_allowed` re-resolves the host on every call (defeats DNS-rebinding and
redirect-to-internal): a hostname that resolves to ANY private/loopback/link-local/
reserved/multicast/unspecified address is rejected fail-closed.
"""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

ALLOWED_SCHEMES = frozenset({"http", "https"})


class SsrfError(ValueError):
    """URL rejected by the SSRF guard (bad scheme, unresolvable, or non-public IP)."""


def is_blocked_ip(ip_str: str) -> bool:
    """True if the address is anything other than a routable public host.

    Blocks loopback, private (RFC1918 + unique-local), link-local, reserved,
    multicast, and unspecified ranges — for both IPv4 and IPv6.
    """
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True  # unparseable → fail closed
    return (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def resolve_host(host: str) -> list[str]:
    """Resolve a hostname to all its IP addresses (raises SsrfError on failure)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror as exc:
        raise SsrfError(f"cannot resolve host: {host!r}") from exc
    return [info[4][0] for info in infos]


def assert_url_allowed(url: str) -> None:
    """Raise SsrfError unless `url` is http/https and resolves only to public IPs."""
    parts = urlsplit(url)
    if parts.scheme not in ALLOWED_SCHEMES:
        raise SsrfError(f"scheme not allowed: {parts.scheme!r}")
    host = parts.hostname
    if not host:
        raise SsrfError("url has no host")
    for ip in resolve_host(host):
        if is_blocked_ip(ip):
            raise SsrfError(f"host {host!r} resolves to non-public address {ip}")
