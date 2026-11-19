"""Origin policy for DOM-agent snapshots (open-web extension plan rev 2, §3.3).

`origin_allowed(origin, cfg, policy=None)` is the ONLY server-side origin decision. With
policy None it is today's rule verbatim (unpinned → any origin; pinned → exactly
COPILOT_SITE_ORIGIN), so embedded hosts are unaffected.

An EXTENSION origin (personal principal) is allowed iff:
  1. it is http(s) and normalises (lowercase, no trailing dot, no userinfo, IDNA → punycode);
  2. its host is not in SENSITIVE_HOST_RULES (banking/payments, health, government, admin
     consoles, identity/mail) nor in COPILOT_EXTENSION_DENY_HOSTS (exact host or ".suffix");
  3. it is not a non-public host (loopback, RFC1918, link-local incl. 169.254/16, ::1, fc00::/7,
     .local/.internal/.lan, single-label) UNLESS the exact origin is in the allowlist;
  4. if COPILOT_EXTENSION_ALLOWED_ORIGINS is non-empty, it is in that list. Empty = any origin
     passing 1-3; the user's per-site browser grant is the opt-in (documented research default).

SENSITIVE_HOST_RULES is mirrored in tests/fixtures/sensitive_host_rules.json (parity-tested on the
server and, from PR2, in the extension's client-side pre-check).
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlsplit

from copilot.config import Config

# ── Built-in sensitive hosts ────────────────────────────────────────────────────

SENSITIVE_HOST_RULES: dict[str, dict[str, list[str]]] = {
    "banking_payments": {
        "label_contains": ["bank"],
        "domains": ["paypal.com", "stripe.com", "chase.com", "wellsfargo.com", "hsbc.com", "coinbase.com",
                    "binance.com", "revolut.com", "venmo.com", "wise.com"],
    },
    "health": {
        "label_contains": ["health", "hospital", "clinic", "patient", "medical", "pharmacy", "mychart"],
        "domains": [],
    },
    "government": {
        "label_equals": ["gov", "mil"],
        "label_contains": ["dichvucong"],
        "domains": [],
    },
    "admin_consoles": {
        "first_label": ["admin", "console", "cpanel", "whm"],
        "domains": ["console.aws.amazon.com", "portal.azure.com", "console.cloud.google.com", "admin.microsoft.com"],
    },
    "identity_mail": {
        "first_label": ["login", "signin", "sso", "accounts", "id"],
        "domains": ["okta.com", "auth0.com", "accounts.google.com", "login.microsoftonline.com", "mail.google.com",
                    "outlook.live.com"],
    },
}

_NON_PUBLIC_SUFFIXES = (".local", ".internal", ".lan", ".localhost")


@dataclass(frozen=True)
class OriginPolicy:
    mode: Literal["pinned", "extension"]
    site_origin: str = ""
    require_pin: bool = False
    allow_origins: tuple[str, ...] = ()
    deny_hosts: tuple[str, ...] = ()


# ── Normalisation ───────────────────────────────────────────────────────────────


def normalize_origin(origin: str) -> str | None:
    """scheme://host[:port] in canonical form, or None if not a clean http(s) origin."""
    try:
        parts = urlsplit((origin or "").strip())
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        return None
    if "@" in parts.netloc or parts.path not in ("", "/") or parts.query or parts.fragment:
        return None
    host = normalize_host(parts.netloc)
    if host is None:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    default = {"http": 80, "https": 443}[parts.scheme.lower()]
    netloc = f"[{host}]" if ":" in host else host
    if port is not None and port != default:
        netloc = f"{netloc}:{port}"
    return f"{parts.scheme.lower()}://{netloc}"


def normalize_host(netloc_or_origin: str) -> str | None:
    """Lowercase host with no trailing dot, punycode for IDN; None for userinfo / non-http(s)."""
    raw = (netloc_or_origin or "").strip()
    if "://" in raw:
        try:
            parts = urlsplit(raw)
        except ValueError:
            return None
        if parts.scheme.lower() not in ("http", "https"):
            return None
        raw = parts.netloc
    if not raw or "@" in raw:
        return None
    if raw.startswith("["):  # IPv6 literal
        host = raw[1:raw.find("]")] if "]" in raw else ""
        return host.lower() or None
    host = raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw
    host = host.strip().rstrip(".").lower()
    if not host or any(c in host for c in " /\\?#"):
        return None
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    return host


def origin_of(url: str) -> str | None:
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return None
    if not parts.scheme or not parts.netloc:
        return None
    return normalize_origin(f"{parts.scheme}://{parts.netloc}")


# ── Host classification ─────────────────────────────────────────────────────────


def _labels(host: str) -> list[str]:
    return [l for l in host.split(".") if l]


def sensitive_category(host: str) -> str | None:
    """Built-in sensitive category for `host`, or None."""
    labels = _labels(host)
    if not labels:
        return None
    for category, rule in SENSITIVE_HOST_RULES.items():
        for dom in rule.get("domains", []):
            if host == dom or host.endswith("." + dom):
                return category
        if any(any(token in label for label in labels) for token in rule.get("label_contains", [])):
            return category
        if any(label in rule.get("label_equals", []) for label in labels):
            return category
        if labels[0] in rule.get("first_label", []) and len(labels) > 2:
            return category
    return None


def _denied_by_list(host: str, deny_hosts: tuple[str, ...]) -> bool:
    for entry in deny_hosts:
        e = entry.strip().lower().rstrip(".")
        if not e:
            continue
        if e.startswith("."):
            if host.endswith(e) or host == e[1:]:
                return True
        elif host == e:
            return True
    return False


def is_non_public_host(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith(_NON_PUBLIC_SUFFIXES) or host == "localhost"
    return not ip.is_global or ip.is_link_local or ip.is_loopback or ip.is_private


# ── Policy ──────────────────────────────────────────────────────────────────────


def origin_policy_for(p: Any, cfg: Config) -> OriginPolicy | None:
    """personal → extension policy (never None); non-personal with the extension on in prod and
    no pinned site → pinned(require_pin=True) (fail closed); otherwise None (legacy rule)."""
    if getattr(p, "kind", "") == "personal":
        return OriginPolicy(
            mode="extension",
            site_origin=cfg.site_origin,
            allow_origins=cfg.extension_allowed_origins,
            deny_hosts=cfg.extension_deny_hosts,
        )
    if cfg.extension_enabled and not cfg.dev_mode and not cfg.site_origin:
        return OriginPolicy(mode="pinned", require_pin=True)
    return None


def origin_allowed(origin: str, cfg: Config, policy: OriginPolicy | None = None) -> bool:
    """The ONLY server-side origin decision (ui_agent re-exports it)."""
    if policy is None:
        return not cfg.site_origin or cfg.site_origin == origin.lower()
    if policy.mode == "pinned":
        if policy.require_pin and not policy.site_origin:
            return False
        return not policy.site_origin or policy.site_origin == origin.lower()
    norm = normalize_origin(origin)
    if norm is None:
        return False
    host = normalize_host(norm)
    if host is None:
        return False
    if sensitive_category(host) is not None or _denied_by_list(host, policy.deny_hosts):
        return False
    if is_non_public_host(host) and norm not in policy.allow_origins:
        return False
    if policy.allow_origins and norm not in policy.allow_origins:
        return False
    return True


def guide_for(origin: str, policy: OriginPolicy | None, guide: Any) -> Any:
    """The host UI guide applies only to its own site: under the extension policy, only when the
    snapshot origin equals the pinned site origin; otherwise (embedded) unchanged."""
    if policy is None or policy.mode == "pinned":
        return guide
    if policy.site_origin and normalize_origin(origin) == policy.site_origin:
        return guide
    return None
