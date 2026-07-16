---
type: widget
tags: [widget, embedding, shadow-dom, security]
updated: 2026-07-16
status: current
sources: ["widget/src/auto-core.ts"]
---

# Auto-mount Flow & the Double-init Guard

`initFromConfig` (`widget/src/auto-core.ts:51`) is the auto-mount worker:

1. **Double-init guard.** It checks *both* a module-level flag *and* a DOM marker (`#copilot-host-root`). The DOM check matters because the same script can be evaluated twice (e.g. injected by two tag managers), producing two module instances whose flags don't see each other; the shared DOM marker catches that case.
2. Creates a `div#copilot-host-root` appended to `document.body`.
3. Calls `attachShadow({ mode: 'open' })` on it and mounts a child `div` inside the shadow root.
4. Builds the host context and calls `mountCopilot` on the shadow child.

`init` (`widget/src/auto-core.ts:75`) is the public `window.Copilot.init` — a host can call it manually instead of relying on the on-load auto-mount.

**Shadow DOM isolation.** Mounting inside a shadow root means host-page CSS cannot leak in and widget CSS cannot leak out — both a styling guarantee and one layer of the security model. See [[wiki/security/guardrails]] and [[wiki/widget/rendering-and-theming]].

Config: [[wiki/widget/embedding/script-config]]. Back to [[wiki/widget/embedding]].
