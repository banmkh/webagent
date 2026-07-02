# Co-Pilot Widget

Embeddable floating chat widget for the co-pilot agent backend (`POST /v1/chat`,
`POST /v1/confirm/{plan_id}`). Ships as a single self-contained library bundle
(Preact via `preact/compat` is bundled in — the host page provides nothing).

## Build

```sh
cd widget
npm install
npm run build   # tsc -b && vite build (dist/copilot-widget.js + .umd.cjs)
                #   && vite build --config vite.config.auto.ts (dist/copilot-embed.iife.js)
npm test        # vitest run
```

## Embed

Load the built script and call `mountCopilot(el, options)` with a container
element from the host page:

```html
<div id="copilot-root"></div>
<script type="module">
  import { mountCopilot } from './copilot-widget.js'

  const unmount = mountCopilot(document.getElementById('copilot-root'), {
    apiBase: 'https://api.your-copilot-backend.example',
    serviceToken: undefined, // set only if the backend requires COPILOT_SERVICE_TOKEN
    hostContext: {
      session_ref: currentSessionId,
      user_ref: currentUserId,
      page_url: window.location.href,
    },
  })

  // later, to remove the widget:
  // unmount()
</script>
```

`mountCopilot` renders a floating "Ask co-pilot" button pinned to the
bottom-right corner (`z-index: 2147483000`) that toggles a conversational
panel. The panel:

- Sends messages via `POST /v1/chat/stream` (SSE — see
  `docs/contracts/streaming-v1.md`) and renders `token` deltas incrementally
  as the pending assistant message. The terminal `result` event is
  authoritative and replaces the streamed draft outright (the critic loop
  may regenerate or abstain after tokens were already shown). If the
  backend hasn't shipped the streaming endpoint yet (404/405), the widget
  transparently falls back to plain `POST /v1/chat` for the rest of the
  session — behavior is identical to a backend that never streams. An
  in-flight stream is aborted on unmount or when a new message is sent.
- Renders answers (streamed or not) as markdown (headings, emphasis, lists,
  code, links) via a token-walking renderer (`marked` lexer → JSX elements —
  raw HTML in the answer is never parsed, it renders as escaped literal
  text; no `<img>`, no `innerHTML`). Citations are de-duplicated by `source`
  (first occurrence wins). Link and citation URLs are validated
  (`http:`/`https:` only) before being rendered as anchors; anything else
  renders as plain text.
- Shows a Confirm / Cancel prompt for `needs_confirmation` results and calls
  `POST /v1/confirm/{plan_id}` only when the user clicks Confirm.
- Shows the consequence list and a verification code input for
  `needs_verification` results and calls `POST /v1/confirm/{plan_id}` with
  the typed code only when the user clicks Verify.
- Shows the follow-up question for `needs_clarification`, the step results
  for `executed`, and the reason for `refused` / `blocked`.
- Shows a progress indicator while a request is in flight and a
  `{message} ({code})` error banner on failure.

The `serviceToken` (if provided) is kept in memory only and is sent as
`Authorization: Bearer <token>` on every request; it is never logged or
rendered.

## Drop-in embed (one `<script>` tag)

**⚠️ `data-service-token` ships the token to every visitor's browser.** Only
use it for local development or a trusted first-party embed. In production,
do not put a real backend token in a page attribute — instead put the
co-pilot backend behind an auth proxy / same-origin route that injects the
`Authorization` header server-side, and omit `data-service-token` entirely.
The token (when present) is only ever passed to the API client in memory; it
is never logged, never written to `localStorage`, and never rendered into
the DOM.

For a host that just wants the widget to appear with zero JS, drop the built
`dist/copilot-embed.iife.js` bundle into the page with a `data-api-base`
attribute:

```html
<script src="https://cdn.example.com/copilot-embed.iife.js"
        data-api-base="https://api.your-copilot-backend.example"
        data-user-ref="optional-logged-in-user-id"
        data-accent="#16a34a"
        data-position="left"
        data-title="Help Desk"></script>
```

### Theming

- `data-accent` (or `Copilot.init({accent})`) — the toggle button's color, as a hex
  (`#rgb`/`#rrggbb`/`#rrggbbaa`), named (`indigo`), or `rgb()`/`rgba()`/`hsl()`/`hsla()` color.
  Validated against an allowlist and applied as a CSS custom property
  (`--copilot-accent`) via `element.style.setProperty` — never interpolated into a
  stylesheet. An invalid value silently falls back to the default indigo.
- `data-position` — `right` (default) | `left`. Anything else falls back to `right`.
- `data-title` — header text shown at the top of the open panel (plain text, escaped
  by JSX like all other rendered content). Defaults to "Co-pilot".

All styling stays inline / inside the Shadow DOM for the drop-in embed — there is no
external stylesheet for a host page to override or for injected values to escape into.

This single tag auto-creates a Shadow DOM host node
(`<div id="copilot-host-root">`, appended to `document.body`) so host page
CSS cannot clash with the widget, mounts the widget into it, and auto-builds
`host_context` (see below). Running it twice (e.g. a duplicate script tag) is
a no-op after the first mount.

If the host needs to defer or control the config in JS instead of via data
attributes, load the same bundle without `data-api-base` and call the global
fallback once ready:

```html
<script src="https://cdn.example.com/copilot-embed.iife.js"></script>
<script>
  window.Copilot.init({
    apiBase: 'https://api.your-copilot-backend.example',
    serviceToken: undefined, // see the warning above — dev/trusted-first-party only
    userRef: 'optional-logged-in-user-id',
  })
</script>
```

See `embed-demo.html` for a runnable, bundler-free example (build first, then
open the file, or serve `widget/` with any static file server).

### `host_context` trust boundary

`host_context` (`page_url`, `session_ref`, `user_ref`) is captured
client-side and is an **untrusted hint**, not an identity assertion. The
backend must gate every request via `COPILOT_SERVICE_TOKEN` (or an upstream
auth proxy) and must never use `user_ref` alone to make an authorization or
visibility decision.

### Privacy: anonymous session id

When no `data-user-ref` is given, the drop-in generates a random,
non-personally-identifying UUID once per browser and persists it in
`localStorage` under the key `__copilot_session_ref__` so it stays stable
across reloads; it is used as both `session_ref` and the `user_ref` fallback.

## Dev harness

`npm run dev` serves `index.html`, which mounts the widget against
`http://localhost:8000` for local testing against a running backend. This
harness is not shipped in the built bundle.

## Preact

The widget ships on `preact/compat` via Vite aliases in both build configs
(`vite.config.ts`, `vite.config.auto.ts`) — component source still imports
from `react`/`react-dom` and is unchanged. Swapping React + ReactDOM for
Preact (and adding `marked` for markdown rendering) shrank the embed bundle:

| `dist/copilot-embed.iife.js`      | raw       | gzip      |
| ---------------------------------- | --------- | --------- |
| React 19 (before)                  | 593.97 kB | 180.10 kB |
| Preact + marked                    | 70.21 kB  | 23.69 kB  |
| + SSE streaming client + theming   | 74.34 kB  | 25.10 kB  |

Tests run through the same aliases (`@testing-library/preact`).

## Streaming architecture

`api.ts`'s `createApiClient()` owns the streaming-vs-fallback decision entirely — `CopilotWidget`
only ever calls `chatStream()` and reacts to `onToken`/`onResult`/`onError` callbacks; it has no
knowledge of whether a given turn actually streamed. Internally, `sse.ts`'s `createSSEParser()` is
a pure buffering parser (independently unit-tested) that reassembles `event:`/`data:` blocks across
fetch-stream chunk boundaries; `chatStream()` reads `res.body` via `getReader()`, feeds chunks
through the parser, and dispatches `token`/`result`/`error` messages. A malformed individual message
is skipped rather than aborting the stream. Once a 404/405 is seen from `/v1/chat/stream`, that
client instance remembers it for its lifetime and uses `/v1/chat` for every subsequent message — so
the widget behaves identically against a backend that hasn't shipped the streaming endpoint yet.
