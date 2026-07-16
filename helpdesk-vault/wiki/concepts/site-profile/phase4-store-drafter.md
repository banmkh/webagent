---
type: concept
tags: [site-profile, phase4, store, drafter, versioning]
updated: 2026-07-16
status: current
sources: ["src/copilot/profile_store.py", "src/copilot/profile_drafter.py", "db/schema.sql"]
---

# Phase 4 — store + LLM drafter (SHIPPED 2026-07-16)

Phase 4 turns an operator's site description (+ a KB corpus sample) into a stored, versioned profile, promoted only through an explicit human gate. It layers on *behind* `site_profile()`; the runtime seam is unchanged.

- **Store** (`profile_store.py`): `SiteProfileStore` Protocol with `InMemorySiteProfileStore` and `PgSiteProfileStore` (`site_profile` table, `db/schema.sql`) — `save_draft` (monotonic versions, status `draft`), `list_versions` (metadata only), `get`, `activate` (partial unique index keeps exactly one `active`), `get_active`.
- **Drafter** (`profile_drafter.py`): `draft_profile(description, corpus_sample, *, model)` — one LLM call proposes field values; unknown keys are dropped, required fields backfilled, and the result is validated through the same `parse_profile` sanitizer as env/file input. Raises `DrafterError` on unusable output. **Never auto-activates.**

Tests: `test_profile_store.py`, `test_profile_drafter.py`.

↩ Hub: [[wiki/concepts/site-profile]] · admin flow: [[wiki/concepts/site-profile/phase4-admin-flow]]
