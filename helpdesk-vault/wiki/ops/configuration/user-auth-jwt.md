---
type: ops
tags: [ops, configuration, environment, secrets]
updated: 2026-07-16
status: current
sources: [".env.example", "src/copilot/config.py"]
---

# User Authentication Config (CDP-style JWT gate)

| Env | Default | Purpose |
|-----|---------|---------|
| `COPILOT_AUTH_PUBLIC_KEY` | (empty) | Host's PEM public key that verifies user JWT signatures. **Empty → gate disabled (open); set → gate enforced.** `\n` escapes are unwrapped. |
| `COPILOT_AUTH_PUBLIC_KEY_PATH` | (empty) | Path to the PEM public key (wins over the inline var). |
| `COPILOT_AUTH_ISSUER` | (empty) | Expected `iss` claim; verified only when set. |
| `COPILOT_AUTH_AUDIENCE` | (empty) | Expected `aud` claim; verified only when set. |
| `COPILOT_AUTH_ALGORITHMS` | `EdDSA,ES256` | Accepted JWT signature algorithms (comma-separated). |

When a public key is configured, actions require an authenticated caller and
guests are limited to the docs/question path — see [[wiki/security/guardrails]]
(user authentication).

Part of [[wiki/ops/configuration]].
