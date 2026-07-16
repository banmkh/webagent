---
type: security
tags: [authentication, jwt, cdp, signed-identity]
updated: 2026-07-16
status: current
sources: ["src/copilot/auth.py"]
---

# User authentication — signed per-user JWT identity

Distinct from the shared `COPILOT_SERVICE_TOKEN` service-to-service gate, the co-pilot gates its **action features** behind a verified per-user identity, modeled on the [Coinbase CDP JWT flow](https://docs.cdp.coinbase.com/get-started/authentication/jwt-authentication).

The host mints a **short-lived signed JWT** (`EdDSA`/`ES256`, with `exp`/`nbf`/`iss`/`aud`, `sub`=user, `roles`); the widget forwards it per request (a `getAuthToken` callback merged into `host_context.auth_token`); `src/copilot/auth.py` `verify_user_token` checks the **signature** against the configured public key.

The signature is the **only** trust anchor — identity and roles come only from verified claims, never from the untrusted `host_context.user_ref`, which is overridden with the verified `sub` so action identifiers can't be spoofed.

Capability split, fail-closed behavior, and config keys: [[wiki/security/guardrails/guest-vs-authenticated]].

Hub: [[wiki/security/guardrails]]
