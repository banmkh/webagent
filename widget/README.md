# Co-Pilot Widget

Embeddable floating chat widget for the co-pilot agent backend (`POST /v1/chat`,
`POST /v1/confirm/{plan_id}`). Ships as a single library bundle with React and
ReactDOM included (the host page does not need to provide React).

## Build

```sh
cd widget
npm install
npm run build   # tsc -b && vite build -> dist/copilot-widget.js (+ .umd.cjs)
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

- Sends messages to `POST /v1/chat` and renders plain-text answers
  (`white-space: pre-wrap`, no markdown rendering) with citation links.
  Citation URLs are validated (`http:`/`https:` only) before being rendered
  as anchors; anything else renders as plain text.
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

## Dev harness

`npm run dev` serves `index.html`, which mounts the widget against
`http://localhost:8000` for local testing against a running backend. This
harness is not shipped in the built bundle.

## Follow-up: Preact

The current bundle includes React + ReactDOM (~215 kB gzip) to keep this
slice simple. A follow-up should evaluate swapping to `preact/compat` (via a
Vite alias) to shrink the shipped bundle for embedding on third-party sites,
without changing `CopilotWidget.tsx` / `messages.tsx` source.
