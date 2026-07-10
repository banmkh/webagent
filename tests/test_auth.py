"""User-auth JWT verification (CDP-style) + the plan-node action gate.

The signature is the only trust anchor: a valid host-signed token grants
authenticated status, and every failure mode (no token, no configured key,
expired, wrong key, wrong iss/aud, no subject) falls closed to GUEST — which
the plan node refuses to let execute an action.
"""

import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from copilot.auth import verify_user_token
from copilot.config import Config
from copilot.nodes.plan import plan_node


def _ed25519_keypair() -> tuple[bytes, str]:
    priv = Ed25519PrivateKey.generate()
    priv_pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    return priv_pem, pub_pem


def _ec_keypair() -> tuple[bytes, str]:
    priv = generate_private_key(SECP256R1())
    priv_pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    return priv_pem, pub_pem


def _cfg(pub: str, *, issuer: str = "", audience: str = "") -> Config:
    return Config(
        openrouter_api_key="", model="m", host_api_base_url="", dev_verify_code="000000",
        plan_ttl_seconds=900, service_token="", dev_mode=True,
        auth_public_key=pub, auth_issuer=issuer, auth_audience=audience,
        auth_algorithms=("EdDSA", "ES256"),
    )


def _claims(**over) -> dict:
    now = int(time.time())
    base = {"sub": "user-42", "iat": now, "nbf": now, "exp": now + 120, "roles": ["viewer"]}
    base.update(over)
    return base


def test_valid_ed25519_token_authenticates_with_claims():
    priv, pub = _ed25519_keypair()
    token = jwt.encode(_claims(), priv, algorithm="EdDSA")
    auth = verify_user_token(token, _cfg(pub))
    assert auth.authenticated is True
    assert auth.user_ref == "user-42"
    assert auth.roles == ("viewer",)


def test_valid_es256_token_authenticates():
    priv, pub = _ec_keypair()
    token = jwt.encode(_claims(), priv, algorithm="ES256")
    assert verify_user_token(token, _cfg(pub)).authenticated is True


def test_no_token_is_guest():
    _, pub = _ed25519_keypair()
    assert verify_user_token("", _cfg(pub)).authenticated is False


def test_no_configured_key_is_guest():
    priv, _ = _ed25519_keypair()
    token = jwt.encode(_claims(), priv, algorithm="EdDSA")
    assert verify_user_token(token, _cfg("")).authenticated is False


def test_expired_token_is_guest():
    priv, pub = _ed25519_keypair()
    token = jwt.encode(_claims(exp=int(time.time()) - 10), priv, algorithm="EdDSA")
    assert verify_user_token(token, _cfg(pub)).authenticated is False


def test_wrong_key_is_guest():
    priv, _ = _ed25519_keypair()
    _, other_pub = _ed25519_keypair()
    token = jwt.encode(_claims(), priv, algorithm="EdDSA")
    assert verify_user_token(token, _cfg(other_pub)).authenticated is False


def test_audience_enforced_when_configured():
    priv, pub = _ed25519_keypair()
    good = jwt.encode(_claims(aud="copilot"), priv, algorithm="EdDSA")
    bad = jwt.encode(_claims(aud="other"), priv, algorithm="EdDSA")
    assert verify_user_token(good, _cfg(pub, audience="copilot")).authenticated is True
    assert verify_user_token(bad, _cfg(pub, audience="copilot")).authenticated is False


def test_issuer_enforced_when_configured():
    priv, pub = _ed25519_keypair()
    bad = jwt.encode(_claims(iss="evil"), priv, algorithm="EdDSA")
    assert verify_user_token(bad, _cfg(pub, issuer="steam-clone")).authenticated is False


def test_token_without_subject_is_guest():
    priv, pub = _ed25519_keypair()
    claims = _claims()
    claims.pop("sub")
    token = jwt.encode(claims, priv, algorithm="EdDSA")
    assert verify_user_token(token, _cfg(pub)).authenticated is False


def test_missing_exp_is_guest():
    priv, pub = _ed25519_keypair()
    claims = _claims()
    claims.pop("exp")
    token = jwt.encode(claims, priv, algorithm="EdDSA")
    assert verify_user_token(token, _cfg(pub)).authenticated is False


# ── plan-node action gate ───────────────────────────────────────────────────────

def test_plan_node_refuses_guest_action():
    out = plan_node(
        {"action_name": "search_products", "action_args": {"query": "x"}, "host_context": {}, "authenticated": False}
    )
    assert out["status"] == "refused"
    assert out["refusal_code"] == "authentication_required"


def test_plan_node_allows_authenticated_action():
    out = plan_node(
        {
            "action_name": "search_products",
            "action_args": {"query": "x"},
            "host_context": {"user_ref": "user-42"},
            "authenticated": True,
        }
    )
    assert out.get("status") != "refused"
    assert out.get("plan") is not None
