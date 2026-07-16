---
type: concept
tags: [site-profile, prompts, security, invariant, trust-tiers]
updated: 2026-07-16
status: current
sources: ["src/copilot/nodes/classify.py", "src/copilot/nodes/generate.py"]
---

# The prompt-assembly contract (security invariant)

`classify._build_system_prompt(profile)` and `generate._build_system_prompt(profile)` build the system message per request in three trust tiers, in a fixed order:

1. **Operator framing FIRST** — from the profile (semi-trusted).
2. **Immutable block LAST** — the Categories / catalog / JSON-schema / Rules block (classify) and the extractive-only rule + `<ABSTAIN>` sentinel (generate). Profile text can never structurally override a rule because the rules always render after it.

Two hard guarantees, pinned by `tests/test_site_prompt_parity.py`:

- **Byte-for-byte back-compat:** `DEFAULT_PROFILE` has all framing fields empty; the builders anchor the fixed identities ("a classifier for an AI co-pilot widget embedded on {site}", "a support assistant") and fall back to the generic defaults, so an unconfigured deployment reproduces the legacy prompts exactly. The parity snapshot is scoped to `messages[0]` only.
- **Ordering / non-override:** even a profile whose text contains a forged `Rules:` header lands in the framing (before the authoritative block), so the real rules stay last and authoritative. Roles remain sourced only from the verified JWT — profile text carries no routing authority.

↩ Hub: [[wiki/concepts/site-profile]]
