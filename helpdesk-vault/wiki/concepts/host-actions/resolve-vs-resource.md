---
type: concept
tags: [actions, resolve, idor, security, future]
updated: 2026-07-16
status: current
sources: ["src/copilot/action_manifest.py"]
---

# Resolve vs. a user-supplied `resource: true` id

The `resolve` path ([[wiki/concepts/host-actions/title-resolve]]) is **stronger** than a user-supplied `resource: true` id: the id is produced by a trusted server lookup and **overwrites** anything the args carried, so a crafted `game_id` can't smuggle a different purchase past the title the user actually named. The `resource: true` opt-in still exists for cases where the caller genuinely holds an id, but the resolve path is preferred for name-addressable resources.

**Known gap / future.** Resolution matches on **one field** (a title) against the host's own search; a site whose titles collide heavily would hit the "ambiguous → refuse" path often and want a richer disambiguation (e.g. surfacing the candidates back to the user to pick). The security boundary in every case remains the host's own authorization on the forwarded token.

↩ Hub: [[wiki/concepts/host-actions]]
