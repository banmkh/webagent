---
type: concept
tags: [site-profile, multi-tenant, security, spoofing]
updated: 2026-07-16
status: current
sources: ["src/copilot/site_profile.py"]
---

# Not multi-tenant (deliberately)

Per-request profile/corpus selection was dropped: the fatal design keyed selection off `host_context.page_url`, which is client-spoofable (the API already overrides `host_context.user_ref` with verified JWT claims for exactly this reason) — a cross-tenant corpus read. Multi-site, if ever taken on, must key on a **server-verified** selector and land per-site corpus scoping (`site_id`) in the same slice. **Single-tenant today:** one co-pilot process per embedding site.

↩ Hub: [[wiki/concepts/site-profile]]
