---
type: security
tags: [ssrf, escape-hatch, crawl-allow-private, production-blocked]
updated: 2026-07-16
status: current
sources: ["src/copilot/crawl/ssrf.py", "src/copilot/config.py"]
---

# The one escape hatch — CRAWL_ALLOW_PRIVATE

`allow_private=True` (env `CRAWL_ALLOW_PRIVATE`) is a **local-development** opt-in so a dev site on `localhost` can be crawled. It still requires an http/https scheme and a resolvable host — it only skips the non-public-IP rejection, re-opening the full SSRF surface. `validate_config` (`src/copilot/config.py:87`) raises a `RuntimeError` at startup if it is set in production, so it can never be enabled by accident on a deployed instance. See [[wiki/security/sensitivity-model]].

Hub: [[wiki/security/ssrf-defense]]
