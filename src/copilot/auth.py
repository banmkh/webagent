"""User authentication: verify a short-lived, host-signed JWT (CDP-style).

The cryptographic SIGNATURE is the only trust anchor. Authenticated identity
(`user_ref`) and `roles` come ONLY from verified claims — never from the
untrusted `host_context.user_ref`, which any client can set. No token / invalid
/ expired / wrong issuer or audience → GUEST, and the graph limits a guest to
the question (docs) path; the action features require an authenticated caller.

Modeled on the Coinbase CDP flow: a short-lived EdDSA (Ed25519) or ES256 JWT
presented as a bearer and verified against the host's configured PUBLIC key.
See https://docs.cdp.coinbase.com/get-started/authentication/jwt-authentication.
Never log the token or a claim value.
"""

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AuthContext:
    authenticated: bool
    user_ref: str = ""
    roles: tuple[str, ...] = ()


GUEST = AuthContext(authenticated=False)


def verify_user_token(token: str, cfg) -> AuthContext:
    """Verify a host-signed user JWT. Returns GUEST on ANY failure (fail-closed).

    An unconfigured deployment (no public key) can never verify a signature, so
    it can never grant authenticated status — every caller is a guest.
    """
    if not token or not cfg.auth_public_key:
        return GUEST
    try:
        import jwt  # PyJWT; lazy so the base import never hard-requires it
    except ImportError:
        logger.warning("auth: PyJWT not installed; treating caller as guest")
        return GUEST

    try:
        claims = jwt.decode(
            token,
            cfg.auth_public_key,
            algorithms=list(cfg.auth_algorithms),
            audience=cfg.auth_audience or None,
            issuer=cfg.auth_issuer or None,
            options={
                "require": ["exp"],
                "verify_aud": bool(cfg.auth_audience),
                "verify_iss": bool(cfg.auth_issuer),
            },
        )
    except Exception as exc:
        # Type only — never the token or the exception message (may embed claims).
        logger.warning("auth: token rejected (%s)", type(exc).__name__)
        return GUEST

    user_ref = str(claims.get("sub") or claims.get("user_ref") or "")
    if not user_ref:
        logger.warning("auth: verified token carries no subject; treating as guest")
        return GUEST
    raw_roles = claims.get("roles")
    roles = tuple(str(r) for r in raw_roles) if isinstance(raw_roles, list) else ()
    return AuthContext(authenticated=True, user_ref=user_ref, roles=roles)
