---
type: concept
tags: [concept, prompts, site-profile, multi-site, security]
updated: 2026-07-16
status: current
sources: ["src/copilot/site_profile.py", "src/copilot/nodes/classify.py", "src/copilot/nodes/generate.py", "src/copilot/config.py"]
---

# Site Profile — per-deployment prompt framing

**TL;DR:** The co-pilot embeds on different sites (a store, a blog, a docs portal), so its classify + answer prompts must be tailored per site rather than hard-coded for one. A **site profile** is operator-authored *framing text only* — name, description, domain, tone, topic_scope, example_questions, out_of_scope_handling — loaded once from the environment and rendered into the prompts at request time. **Single-tenant:** one co-pilot process per embedding site.

- [[wiki/concepts/site-profile/loading]] — path-or-inline loading, `parse_profile` sanitizing, fail-fast, singleton
- [[wiki/concepts/site-profile/prompt-assembly-contract]] — the 3-tier trust order + two parity-pinned guarantees
- [[wiki/concepts/site-profile/history-slot]] — the frozen `history` slot that composes with conversation memory
- [[wiki/concepts/site-profile/not-multi-tenant]] — why per-request tenant selection was dropped (spoofable `page_url`)
- [[wiki/concepts/site-profile/phase4-store-drafter]] — the versioned store + LLM drafter (shipped)
- [[wiki/concepts/site-profile/phase4-admin-flow]] — the admin draft→review→activate API + lifespan warming

## See also

- [[wiki/ops/configuration]] — the `COPILOT_SITE_PROFILE*` env keys
- [[wiki/concepts/conversation-memory]] — the `history` note that composes with this framing
- [[wiki/architecture/agent-graph]] — where classify / generate sit in the turn
- [[wiki/security/guardrails]] — the invariant block the framing must never override
