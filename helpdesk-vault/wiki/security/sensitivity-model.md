---
type: security
tags: [sensitivity, authorization, server-authoritative, verification, fail-closed]
updated: 2026-11-29
status: current
sources: ["src/copilot/sensitivity.py", "src/copilot/guardrails.py", "src/copilot/config.py", "src/copilot/actions.py"]
---

# Sensitivity Model

**TL;DR:** Every registered action carries a fixed, server-authoritative sensitivity level — **L1** (autonomous), **L2** (confirm), or **L3** (critical, second factor). The level is an `IntEnum` property of the `Action` in the registry; the LLM can never set, raise, or downgrade it. Outside dev mode, L3 hard-refuses unless a real verifier is wired in, and `validate_config` fails fast on unsafe production settings.

> **Exception (owner decision 2026-11-29):** an L3 **page** step (`adapter="ui"`: DOM agent / extension — payment, password change, account deletion) is confirmed by typing the fixed code **`000000`** (`guardrails.UI_L3_CODE`, `FixedCodeVerifier`) in **every** environment, instead of being refused. It keeps verify-before-claim, the attempt cap and the single-use claim, but it is a typed confirmation anyone can know — **not a second factor**. Rules: [[wiki/concepts/dom-agent/level-rules]].

- [[wiki/security/sensitivity-model/tiers]] — the L1/L2/L3 tiers and their guard routes
- [[wiki/security/sensitivity-model/server-authoritative]] — the LLM never sets the level
- [[wiki/security/sensitivity-model/downgrade-seam]] — `parse_level` / `is_downgrade` future seam
- [[wiki/security/sensitivity-model/level-routing]] — `guardrails.evaluate` level→route
- [[wiki/security/sensitivity-model/enforce-verification]] — the L3 second-factor check
- [[wiki/security/sensitivity-model/dev-stub-verifier]] — dev stub + production hard-refuse
- [[wiki/security/sensitivity-model/validate-config]] — fail-fast on unsafe prod config

Related: [[wiki/security/guardrails]] · [[wiki/security/ssrf-defense]] · [[wiki/concepts/actions-and-adapters]] · [[overview]]
