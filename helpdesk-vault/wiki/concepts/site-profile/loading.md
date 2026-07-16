---
type: concept
tags: [site-profile, loading, singleton, fail-fast]
updated: 2026-07-16
status: current
sources: ["src/copilot/site_profile.py", "src/copilot/config.py"]
---

# Loading (mirrors the action manifest)

`site_profile.py` clones the two in-tree patterns exactly: the manifest path-or-inline loader and the `catalog()` lazy-singleton.

- `COPILOT_SITE_PROFILE_PATH` (a file path) wins; else `COPILOT_SITE_PROFILE` (inline JSON).
- `parse_profile` is version-gated (`version: 1`), rejects unknown keys, coerces every field to a string, strips control chars, and hard-caps each field's length — even though the text is trusted operator config, a careless edit must not blow the classify token budget.
- A **configured-but-broken** profile fails fast: `validate_config` (run in the app lifespan) re-raises `SiteProfileError` as a startup `RuntimeError`. Unconfigured → `load_profile()` returns `None` and the builders use `DEFAULT_PROFILE`.
- `site_profile()` / `reset_profile()` cache and reload behind the singleton, so a future DB-backed source (see [[wiki/concepts/site-profile/phase4-store-drafter|Phase 4]]) can slot in without touching any prompt-builder call site.

↩ Hub: [[wiki/concepts/site-profile]]
