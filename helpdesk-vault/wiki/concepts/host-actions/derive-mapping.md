---
type: concept
tags: [actions, manifest, steam-clone, derivation]
updated: 2026-07-16
status: current
sources: ["scripts/derive_manifest.py"]
---

# Derivation mapping — ai-actions.json → manifest

`scripts/derive_manifest.py` transforms steam-clone's `ai-actions.json` into the co-pilot's schema:

| `ai-actions.json` | co-pilot manifest |
|---|---|
| `confirm: true` (money/destructive) | **L3** |
| write, `confirm: false` (`side_effects` non-empty) | **L2** |
| read-only | **L1** |
| `{game_id}` path param | a **`title`** arg + a `resolve` block (title→id) |
| string query params (`genre`, `search`) | args → query string |
| int query params (`page`/`size`/`limit`) | dropped → server defaults (empty `page=` would 422) |
| `body` fields | args + body template |
| `side_effects` | `consequences` lines |

**24 of 44** actions are derived (e.g. `list_games` browse-by-genre, `purchase_game`, `topup_wallet`, `get_download_link`, `list_owned`, `get_balance`, dev `create_game`, admin read/approve). **20 are skipped, each with a logged reason**: auth/infra/telemetry/file-upload (not chat-actionable); anything carrying a `user_id`/`post_id`/`conversation_id` (no safe resolver — social/messaging/user-admin, future work); and `update_game` (its `title` resolve arg collides with the body's new-`title` field). Skips are **loud**, never silent — see the script's stdout summary.

↩ Hub: [[wiki/concepts/host-actions]] · derived from: [[wiki/concepts/host-actions/steamclone-manifest]]
