---
type: concept
tags: [site-profile, phase4, admin-api, human-gate, lifespan]
updated: 2026-07-16
status: current
sources: ["src/copilot/app.py", "src/copilot/site_profile.py"]
---

# Phase 4 — admin API + lifespan warming

The admin flow exposes the draft → review → activate gate over `site_profile()` (SHIPPED 2026-07-16).

- **Admin API** (`app.py`, admin-token-gated): `POST /v1/admin/site-profile/draft` (LLM-draft + store), `GET /v1/admin/site-profile` (list), `GET .../{version}` (review), `POST .../{version}/activate` (the human gate — flips DB state *and* refreshes the live singleton via `set_db_active_profile`).
- **Lifespan**: creates the store (Pg when `DATABASE_URL` is set, else in-memory) and warms the DB-active profile into the singleton before the first request, preserving the env/file > DB-active > default precedence.
- Tests: `test_site_profile_admin.py`.

↩ Hub: [[wiki/concepts/site-profile]] · store + drafter: [[wiki/concepts/site-profile/phase4-store-drafter]]
