---
type: widget
tags: [widget, rendering, markdown, theming, xss, security]
updated: 2026-07-15
status: current
sources: ["widget/src/CopilotWidget.tsx", "widget/src/messages.tsx", "widget/src/markdown.tsx", "widget/src/url.ts", "widget/src/color.ts"]
---

# Rendering & Theming

**TL;DR:** `CopilotWidget` renders one view per `AgentResult` status, but only the most recent turn is interactive — earlier confirm/verify prompts render as inert summaries. Model-generated text goes through a hand-rolled markdown renderer that walks the `marked` lexer into JSX, renders raw HTML as escaped literal text, never emits `<img>`, and allowlists link URLs. Theming is a single validated accent color set via a CSS custom property. Together these enforce a hard set of XSS invariants.

## CopilotWidget

`CopilotWidget({ api, hostContext, accent?, position?, title? })` (`widget/src/CopilotWidget.tsx:25`) is the root component.

- `accentColor = safeColor(accent) || '#4f46e5'` — an invalid accent falls back to the default indigo.
- `headerTitle` defaults to `'Co-pilot'`.
- `lastTurnIndex` marks the single **live** turn; only the most recent turn hosts an interactive confirm/verify control (see below).
- An effect sets `--copilot-accent` via `element.style.setProperty` (`widget/src/CopilotWidget.tsx:42`).
- On unmount, any in-flight stream is aborted (`widget/src/CopilotWidget.tsx:48`).

**Handlers:**

- `handleSend` (`:59`) — guards empty input and the `pending` state, aborts the prior `AbortController`, then calls `api.chatStream` with the dispatch handlers. See [[wiki/widget/streaming-client]].
- `handleConfirm` (`:81`) / `handleVerify` (`:88`) — dispatch `confirmSent` then call `api.confirm`.
- `handleCancel` (`:95`) — dispatches `cancel`.

**Layout / a11y:** the toggle button sits at `z-index: 2147483000` and the panel is `340px` wide, `maxHeight 480`, inline-styled. `ProgressDots` uses `aria-live="polite"` (`:21`); the error banner uses `role="alert"`. The textarea and Send button are disabled while `pending`.

## Per-status rendering

`AgentResultView` (`widget/src/messages.tsx:163`) switches on `status`. The rendered forms:

- **Answered** (`widget/src/messages.tsx:37`) — renders the answer through `Markdown`, then `dedupeCitations` → a `CitationLink` list.
- **NeedsClarification** (`:55`) — the `question` in a `pre-wrap` block.
- **NeedsConfirmation** (`:66`) — `action_name` plus `JSON.stringify(action_args)`, with Confirm/Cancel buttons; Confirm fires `onConfirm(plan.plan_id)`.
- **NeedsVerification** (`:91`) — a `consequences` list, a code input, and Verify/Cancel buttons.
- **Executed** (`:120`) — renders each step's **returned data**, not just its status. A successful
  step with a body goes through the host-agnostic `ResultData` renderer (a list payload — array or
  `{items|data|results|games}` — becomes titled rows with an optional genre/price detail; an object
  becomes key/value lines; otherwise pretty JSON). A success with no body (writes like `topup`)
  shows "Done."; a failed step shows its status code + error. This is what makes read actions
  (`list_games`, `get_balance`, `list_owned`) usable — before, the caller saw only `action: ok`.
- **RefusedOrBlocked** (`:136`).
- **CancelledTurn** (`:140`).
- **StreamingAnswer** (`:148`) — re-lexes the accumulated text on each render.

### Live vs. non-live prompts

Only the most recent turn is interactive. For an older `needs_confirmation` / `needs_verification` turn, `AgentResultView` renders a **non-interactive summary** ("Confirmation requested: …") instead of live buttons. This prevents a stale plan from being confirmed after the conversation has moved on — a confirm must act on the current plan or not at all. This pairs with the reducer's `cancel` semantics in [[wiki/widget/streaming-client]] and the single-use plan guarantee in [[wiki/security/sensitivity-model]].

### Citations

`CitationLink` (`widget/src/messages.tsx:6`): the label is `title ?? source ?? url ?? '(source)'`. It renders an anchor **only if** `safeHref(url)` is non-null; otherwise it renders the label as plain text. Anchors get `target="_blank" rel="noopener noreferrer"`.

`dedupeCitations` (`widget/src/messages.tsx:21`): first-occurrence-wins keyed by `source`; citations with no `source` are always kept. This collapses repeated citations of the same KB document to one link while preserving distinct anonymous sources.

## The markdown renderer

`Markdown({ text })` (`widget/src/markdown.tsx:77`) runs the `marked` **lexer** and walks the resulting token tree into JSX via `renderTokens` — it never uses `marked`'s HTML output and never sets `innerHTML`. This is the core XSS defense, working together with `url.ts`.

`renderToken` (`widget/src/markdown.tsx:23`) handles token types:

- `space` → `null`
- `heading` → `h1`–`h6`, clamped to the valid range
- `paragraph`
- `list` → `ol`/`ul` with `li` children
- `code` → `pre > code`
- `strong` / `em` / `codespan` / `text`
- `link` → an anchor **only when** `safeHref` is non-null (otherwise the children render bare, with no anchor), `target="_blank" rel="noopener noreferrer"`
- `image` → **ALT TEXT ONLY** — never an `<img>` element

Any default/unknown token type, **including `html`**, routes to `renderRaw` (`widget/src/markdown.tsx:11`), which renders `token.raw` as a JSX text child. Because JSX auto-escapes text children, raw HTML appears as **literal escaped text** on screen — it is never parsed as markup. Blocking `<img>` specifically closes the classic `<img src=x onerror=…>` exfiltration/beacon vector.

## URL and color allowlists

`safeHref` (`widget/src/url.ts:1`) parses with `new URL(...)`; it returns the normalized string **only** for `http:` / `https:` schemes. `javascript:`, `data:`, and unparseable inputs return `null`. Every anchor in both the markdown renderer and citations gates on this.

`safeColor` (`widget/src/color.ts:8`) accepts a hex color (`#rgb` / `#rrggbb` / `#rrggbbaa`), a named color (`[a-zA-Z]{3,20}`), or a functional color (`rgb()` / `rgba()` / `hsl()` / `hsla()`) whose contents match a `[\d.%,\s]` charset; anything else returns `null`. This blocks `url(...)` payloads and CSS breakouts. The validated value is applied **only** via `style.setProperty('--copilot-accent', …)` — never string-interpolated into a stylesheet.

Host-supplied `data-accent`, `data-position`, and `data-title` (from [[wiki/widget/embedding]]) flow through these guards: accent through `safeColor`, and the title is escaped as normal JSX text.

## XSS and behavior invariants

The full invariant set enforced by this module (and asserted by the test suite in [[wiki/ops/testing]]):

1. **No HTML injection anywhere** — no `dangerouslySetInnerHTML`, no `innerHTML`. A static test asserts these strings never appear in source.
2. **No `<img>` from model content** — blocks `onerror`-based exfiltration.
3. **URL allowlist** — `http`/`https` only, everywhere a link can appear.
4. **Color allowlist** — validated, applied via `setProperty` only.
5. **Shadow DOM isolation** — see [[wiki/widget/embedding]].
6. **No auto-send / no auto-confirm** — mounting the widget never issues a request; confirming/verifying is always an explicit user action. The client holds **no** action registry (`ai-actions.json` is not consumed client-side); all gating is server-driven via the `AgentResult.plan` and `/v1/confirm`.

These invariants and their server-side counterparts are catalogued in [[wiki/security/guardrails]].

## See also

- [[wiki/widget/streaming-client]] — the `AgentResult` union and reducer feeding these views
- [[wiki/widget/embedding]] — Shadow DOM, accent/title config, no-auto-send
- [[wiki/security/guardrails]] — the full client + server invariant catalogue
- [[wiki/security/sensitivity-model]] — why confirm/verify prompts are server-driven and single-use
- [[wiki/concepts/abstain-and-critic]] — why streamed tokens are provisional
- [[overview]]
