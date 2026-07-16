---
type: security
tags: [fail-fast, config, production, fail-closed]
updated: 2026-07-16
status: current
sources: ["src/copilot/config.py"]
---

# Fail-fast configuration — validate_config

`validate_config` (`src/copilot/config.py:87`) refuses to start on unsafe production settings. When **not** in dev mode it raises `RuntimeError` if either:

- the second-factor code is still the default `"000000"` or is shorter than 6 characters, or
- `CRAWL_ALLOW_PRIVATE` is true (which would let the crawler reach private/internal addresses — see [[wiki/security/ssrf-defense]]).

This runs in the app lifespan ([[wiki/architecture/http-api]]) so a misconfigured production instance never comes up. The config module's guidance is blunt: "Never log the API key or service_token."

Hub: [[wiki/security/sensitivity-model]]
