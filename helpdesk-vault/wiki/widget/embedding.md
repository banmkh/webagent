---
type: widget
tags: [widget, embedding, shadow-dom, build, security]
updated: 2026-07-09
status: current
sources: ["widget/src/auto.ts", "widget/src/auto-core.ts", "widget/src/embed.ts", "widget/src/host-context.ts", "widget/src/CopilotWidget.tsx", "widget/vite.config.ts", "widget/vite.config.auto.ts", "widget/package.json", "widget/README.md"]
---

# Widget Embedding

**TL;DR:** The co-pilot widget mounts two ways — as an npm library (`mountCopilot`) or as a drop-in `<script data-api-base=…>` tag that auto-mounts itself. Both paths converge on a single mount function, isolate the UI inside a Shadow DOM, guard against double initialization, and capture an untrusted host context (page URL + anonymous session id). The build emits two bundles from one source tree; the drop-in bundle assigns `window.Copilot`.

## The two mount paths

Everything flows through one function, `mountCopilot` (`widget/src/embed.ts:16`). There are two ways to reach it.

### Path 1 — library / programmatic

A host application that already uses a bundler imports the widget as a module and calls `mountCopilot(element, options)` directly. The options are:

```
{ apiBase, serviceToken?, hostContext, accent?, position?, title? }
```

`mountCopilot` creates an `ApiClient` bound to `window.fetch` (`createApiClient(window.fetch.bind(window), …)`), calls Preact's `createRoot(el).render(...)` to mount `CopilotWidget`, and returns an `unmount` closure the host can call to tear the widget down. See [[wiki/widget/streaming-client]] for the `ApiClient` it constructs and [[wiki/widget/rendering-and-theming]] for what `CopilotWidget` renders.

### Path 2 — drop-in script tag

A host with no build step drops a single `<script>` onto the page:

```html
<script src="copilot-embed.iife.js" data-api-base="https://copilot.example.com"></script>
```

The auto-mount entry (`widget/src/auto.ts`) runs on load. It reads `document.currentScript` (falling back to a `script[data-api-base]` query if `currentScript` is unavailable), and if a valid config is present it auto-mounts. `auto.ts` exports only `init` (`widget/src/auto.ts:9`); the auto-mount happens as a side effect of loading (`widget/src/auto.ts:17`).

## Reading config from the script tag

`readConfigFromScript` (`widget/src/auto-core.ts:30`) reads these `data-*` attributes from the script element:

| Attribute | Required | Purpose |
|-----------|----------|---------|
| `data-api-base` | yes | Backend base URL for the `ApiClient` |
| `data-service-token` | no | Bearer token (see caveat below) |
| `data-user-ref` | no | Known host user id, feeds `host_context.user_ref` |
| `data-accent` | no | Accent color, validated by `safeColor` |
| `data-position` | no | Widget corner |
| `data-title` | no | Header title |

If `data-api-base` is missing the function returns `null` silently for a bare tag, but logs `console.error` if *other* `copilot` `data-*` attributes are present — the operator clearly intended to configure the widget but forgot the required field.

## Auto-mount flow and the double-init guard

`initFromConfig` (`widget/src/auto-core.ts:51`) is the auto-mount worker:

1. **Double-init guard.** It checks *both* a module-level flag *and* a DOM marker (`#copilot-host-root`). The DOM check matters because the same script can be evaluated twice (e.g. injected by two tag managers), producing two module instances whose flags don't see each other; the shared DOM marker catches that case.
2. Creates a `div#copilot-host-root` appended to `document.body`.
3. Calls `attachShadow({ mode: 'open' })` on it and mounts a child `div` inside the shadow root.
4. Builds the host context (below) and calls `mountCopilot` on the shadow child.

`init` (`widget/src/auto-core.ts:75`) is the public `window.Copilot.init` — a host can call it manually instead of relying on the on-load auto-mount.

### Shadow DOM isolation

Mounting inside a shadow root means host-page CSS cannot leak into the widget and widget CSS cannot leak out. This is both a styling guarantee and one layer of the security model — see the invariants in [[wiki/security/guardrails]] and the rendering rules in [[wiki/widget/rendering-and-theming]].

## Host context capture

`buildHostContext({ userRef? })` (`widget/src/host-context.ts:31`) produces the `HostContext` sent with every request:

```
{ page_url: location.href, session_ref: <anonId>, user_ref: userRef || <anonId> }
```

The anonymous id comes from `getOrCreateAnonId` (`widget/src/host-context.ts:15`), which reads `localStorage['__copilot_session_ref__']` inside a `try/catch` (Safari private mode throws on `localStorage` access). On any failure it falls back to a fresh, un-persisted id so the widget still works. `generateAnonId` (`widget/src/host-context.ts:5`) uses `crypto.randomUUID()` when available, otherwise an `anon-<rand>-<ts>` string.

**The host context is an untrusted hint, not an identity.** The backend never authorizes on `user_ref` alone; all privileged actions gate on the service token and server-driven plans. See [[wiki/security/sensitivity-model]] and [[wiki/architecture/http-api]].

## Build outputs

`package.json` build script (`widget/package.json:8`):

```
tsc -b && vite build && vite build --config vite.config.auto.ts
```

Two Vite builds run against one source tree:

- **Library build** (`widget/vite.config.ts`) — library mode, entry `src/embed.ts`, emits `dist/copilot-widget.js` (ESM) and `dist/copilot-widget.umd.cjs`. This config also holds the Vitest config (jsdom environment) — see [[wiki/ops/testing]].
- **Drop-in build** (`widget/vite.config.auto.ts`) — IIFE format, entry `src/auto.ts`, library name `Copilot` (so the bundle assigns `window.Copilot = { init }`), `fileName: 'copilot-embed'` → `dist/copilot-embed.iife.js`. It sets `emptyOutDir: false` (so it does not wipe the library build's output) and `inlineDynamicImports: true` (a single self-contained file).

Both configs alias `react`, `react-dom`, and the JSX runtime to `preact/compat` — the widget is authored against the React API but ships Preact. See [[wiki/history/slices]] for how this swap was introduced.

### Bundle-size history

| Milestone | Raw | Gzip |
|-----------|-----|------|
| React 19 baseline | 593.97 kB | 180.10 kB |
| Preact + marked | 70.21 kB | 23.69 kB |
| + SSE + theming | 74.34 kB | 25.10 kB |

The React→Preact swap plus a hand-rolled markdown renderer (`marked` lexer, no React) cut the bundle roughly 8× — the decisive move for a widget meant to load on arbitrary host pages.

### Dev harnesses

`npm run dev` serves `index.html` against a backend at `localhost:8000`. `embed-demo.html` is a bundler-free demo that exercises the drop-in path directly. See [[wiki/ops/docker-and-ci]] for the backend side of local dev.

## Token-handling caveat (read before production)

`data-service-token` ships the bearer token to **every visitor's browser** — it is embedded in the page source. The `serviceToken` is held in memory only (never logged, stored, or rendered — asserted by tests), but it is still world-readable in the HTML. The README is explicit: for production, do **not** put a real service token on the page; instead route requests through a **server-side auth proxy** that injects the token from the server. The `data-service-token` path is for trusted internal deployments and demos.

See also the backend enforcement of this token in [[wiki/ops/configuration]] (`COPILOT_SERVICE_TOKEN`) and [[wiki/security/guardrails]].

## See also

- [[wiki/widget/streaming-client]] — the `ApiClient`, SSE parsing, and the reducer this widget drives
- [[wiki/widget/rendering-and-theming]] — what `CopilotWidget` renders and the XSS invariants
- [[wiki/security/sensitivity-model]] — why the host context is untrusted
- [[wiki/architecture/http-api]] — the endpoints the `ApiClient` calls
- [[wiki/ops/configuration]] — `COPILOT_SERVICE_TOKEN` and CORS
- [[wiki/history/slices]] — where the embed, Preact swap, and theming shipped
- [[overview]]
