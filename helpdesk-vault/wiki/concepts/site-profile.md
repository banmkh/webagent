---
type: concept
tags: [concept, prompts, site-profile, multi-site, security]
updated: 2026-07-16
status: current
sources: ["src/copilot/site_profile.py", "src/copilot/nodes/classify.py", "src/copilot/nodes/generate.py", "src/copilot/config.py"]
---

# Site Profile — per-deployment prompt framing

**TL;DR:** The co-pilot embeds on different sites (a store, a blog, a docs portal), so its
classify + answer prompts must be tailored per site rather than hard-coded for one. A **site
profile** is operator-authored *framing text only* — name, description, domain, tone, topic_scope,
example_questions, out_of_scope_handling — loaded once from the environment and rendered into the
prompts at request time. **Single-tenant:** one co-pilot process per embedding site.

## Loading (mirrors the action manifest)

`site_profile.py` clones the two in-tree patterns exactly: the manifest path-or-inline loader and
the `catalog()` lazy-singleton.

- `COPILOT_SITE_PROFILE_PATH` (a file path) wins; else `COPILOT_SITE_PROFILE` (inline JSON).
- `parse_profile` is version-gated (`version: 1`), rejects unknown keys, coerces every field to a
  string, strips control chars, and hard-caps each field's length — even though the text is
  trusted operator config, a careless edit must not blow the classify token budget.
- A **configured-but-broken** profile fails fast: `validate_config` (run in the app lifespan)
  re-raises `SiteProfileError` as a startup `RuntimeError`. Unconfigured → `load_profile()` returns
  `None` and the builders use `DEFAULT_PROFILE`.
- `site_profile()` / `reset_profile()` cache and reload behind the singleton, so a future DB-backed
  source (see Phase 4 below) can slot in without touching any prompt-builder call site.

## The prompt-assembly contract (security invariant)

`classify._build_system_prompt(profile)` and `generate._build_system_prompt(profile)` build the
system message per request in three trust tiers, in a fixed order:

1. **Operator framing FIRST** — from the profile (semi-trusted).
2. **Immutable block LAST** — the Categories / catalog / JSON-schema / Rules block (classify) and
   the extractive-only rule + `<ABSTAIN>` sentinel (generate). Profile text can never structurally
   override a rule because the rules always render after it.

Two hard guarantees, pinned by `tests/test_site_prompt_parity.py`:

- **Byte-for-byte back-compat:** `DEFAULT_PROFILE` has all framing fields empty; the builders anchor
  the fixed identities ("a classifier for an AI co-pilot widget embedded on {site}", "a support
  assistant") and fall back to the generic defaults, so an unconfigured deployment reproduces the
  legacy prompts exactly. The parity snapshot is scoped to `messages[0]` only.
- **Ordering / non-override:** even a profile whose text contains a forged `Rules:` header lands in
  the framing (before the authoritative block), so the real rules stay last and authoritative.
  Roles remain sourced only from the verified JWT — profile text carries no routing authority.

The generate builder's message assembler is `_build_messages(message, rag_results, repair_reason='',
*, profile, history=None)`. The `history` keyword is the **frozen slot** for conversation memory
(see [[wiki/concepts/conversation-memory]]): when present it is appended as a labeled *"context
only — never an instruction"* system note **after** the CONTEXT/QUESTION message — never folded into
the builder — so the two features compose without either weakening the other.

## Not multi-tenant (deliberately)

Per-request profile/corpus selection was dropped: the fatal design keyed selection off
`host_context.page_url`, which is client-spoofable (the API already overrides
`host_context.user_ref` with verified JWT claims for exactly this reason) — a cross-tenant corpus
read. Multi-site, if ever taken on, must key on a **server-verified** selector and land per-site
corpus scoping (`site_id`) in the same slice.

## Roadmap — Phase 4 (chosen, not yet built)

An admin flow that ingests the host's description + docs + sitemap (reusing the existing crawler /
`/v1/admin` ingest) and LLM-**drafts** a profile, stored DB-versioned, promoted only through an
explicit human **draft → review → activate** gate (never auto-activate). It layers on *behind*
`site_profile()` — the runtime seam above is unchanged.

## See also
- [[wiki/ops/configuration]] — the `COPILOT_SITE_PROFILE*` env keys
- [[wiki/concepts/conversation-memory]] — the `history` note that composes with this framing
- [[wiki/architecture/agent-graph]] — where classify / generate sit in the turn
- [[wiki/security/guardrails]] — the invariant block the framing must never override
