---
type: concept
tags: [actions, manifest, steam-clone, derivation]
updated: 2026-07-16
status: current
sources: ["scripts/derive_manifest.py", "manifests/steamclone.actions.json"]
---

# The shipped steam-clone manifest — DERIVED from `ai-actions.json`

steam-clone already publishes a complete, self-describing action catalog at `/help/ai-actions.json` (44 actions with `method`/`path`/`role`/`confirm`/`side_effects`/typed `body`). Rather than hand-maintain a parallel manifest, the **operator ingests that file at build/deploy time** via `scripts/derive_manifest.py` into `manifests/steamclone.actions.json`, mounted via docker-compose (`COPILOT_ACTIONS_MANIFEST_PATH`) and baked into the image so the suite validates it.

This is the security boundary in action: the manifest is **operator-vetted config generated from a snapshot**, never read live from the (spoofable) page. Regenerate with:

```
python scripts/derive_manifest.py <path-to>/ai-actions.json -o manifests/steamclone.actions.json
```

See the full derivation mapping and skip list: [[wiki/concepts/host-actions/derive-mapping]].

↩ Hub: [[wiki/concepts/host-actions]]
