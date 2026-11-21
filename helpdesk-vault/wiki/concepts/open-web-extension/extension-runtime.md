---
type: concept
tags: [extension, open-web, mv3, service-worker, content-script, loop, security, e2e]
updated: 2026-11-20
status: current
sources: ["extension/public/manifest.json", "extension/src/service-worker.ts", "extension/src/loop.ts", "extension/src/content.ts", "extension/src/settle.ts", "extension/src/challenge.ts", "extension/src/denylist.ts", "extension/src/api.ts", "extension/src/panel-view.ts", "extension/src/sidepanel.ts", "extension/src/options.ts", "scripts/ext_e2e.py", "scripts/ext_e2e_stub.py"]
---

# Extension runtime (PR2)

**TL;DR:** the Chrome MV3 client of [[wiki/concepts/open-web-extension]]. The **service worker** holds the token and runs one agent loop per tab. An on-demand **content script** snapshots and acts on the page by reusing the widget's DOM modules. The **side panel** is a pure view. Navigation, which the embedded widget cannot survive, is normal here: the worker re-injects and continues.

## MV3 split
- **Service worker** (`service-worker.ts`):
  - the only holder of the `wa_pt_` token (`chrome.storage.local`) and the only caller of the backend (`api.ts`);
  - uses `tabs.get(loopTabId)`, never `tabs.query`;
  - never confirms on the user's behalf.
- **Content script** (`content.ts`, classic IIFE): injected with `chrome.scripting` only into a granted tab.
  - It honours messages only from this extension (`sender.id`, no `sender.tab`) carrying the loop nonce.
  - It snapshots with `deep` + `redact`, and refuses any target inside a challenge widget.
- **Panel** (`panel-view.ts`): `render(state)` writes `textContent` only, so answers containing HTML or markdown images are inert. The token is never part of `PanelState`.
  - Port trust: only `chrome-extension://<id>/sidepanel.html` may connect. A content script's sender URL is the web page's, and web pages cannot connect at all.
- **Options page:** the backend must be https, or http on loopback only. Saving requests that origin's permission, and changing the server signs the user out. "Local sites" lists only private or loopback origins (the server must allow them too).
- **Manifest:**
  - `sidePanel, storage, scripting, tabs`;
  - `optional_host_permissions` only, with a per-site grant button;
  - no `content_scripts` and no `externally_connectable`;
  - CSP `script-src 'self'; img-src 'self' data:; frame-src 'none'`.

## Loop (`loop.ts`)
- Pure `nextAction(state, event) → {state, cmd}` plus a `Driver`.
- Phases: PRECHECK → SNAPSHOT → CHAT → EXEC → SETTLE / AWAIT_LOAD, with CARD and PAUSE as stops.
- Stop reasons:
  - **before any upload:** `origin_denied` and `not_granted` (zero fetches);
  - **navigation:** `origin_left`, `navigation_timeout`;
  - **progress:** `step_limit` (8), `no_effect` (two consecutive), `page_changed`;
  - **server and quota:** `auth`, `quota`, `rate_limited`, `network`;
  - **storage and restarts:** `persist_failed`, `interrupted`.
- **Persistence:**
  - The loop state is saved to `chrome.storage.session` (`loop:<tabId>`) after every transition, never with a fill value.
  - The conversation is saved as `turns`.
  - When the panel says `hello{tabId}`, a fresh worker restores the loop: a card or handoff reappears, and a step that was in flight becomes `interrupted` with 0 resends.
- **Settle** (`settle.ts`):
  - The baseline is taken **at exec time**, so a synchronous change counts.
  - A quiet window of 400 ms, extended while `aria-busy` or a spinner is present, capped at 8 s.
  - Only our per-load nonce overlay is ignored.
- **Navigation detection:** a dropped message channel plus a tab URL or status change (polled up to 1.5 s against the pre-step URL) → AWAIT_LOAD → re-inject.
- **Handoffs:** a challenge or ClickFix page, or `ui_sensitive_field`, shows the trust-warning banner. Continue appends a `user_handoff` tool result.

## Contracts shared with Python
- `tests/fixtures/tool_result_contract.json`: the tool_result shape, checked by the widget, the extension and pytest.
- `tests/fixtures/ext_chat_body_step3.json` (written by the extension test): the extension's real step-3 body, replayed against the app.
- `tests/fixtures/origin_policy_cases.json`: client denylist parity with `ui_origin.py`. The challenge regex is checked equal to `ui_challenge.py`.

## Builds and the e2e smoke
- `npm run build` → `dist/`. `npm run build:bench` → `dist-bench/`, which adds static host permissions for `bench/origins.json` plus the backend, and the panel hook `?tab&autostart&rid` (`rid` becomes the loop id, so correlation ids are `ext-<rid>-s<k>`). A test greps `dist/` to prove the hook is absent.
- `scripts/ext_e2e.py` runs 10 cases against a stdlib stub backend (`ext_e2e_stub.py`) with no LLM:
  - navigation re-inject;
  - a worker stopped at a card, then resumed;
  - a React-controlled input;
  - shadow DOM and srcdoc iframe fills;
  - dynamic loading;
  - a wrong token;
  - captcha and ClickFix pages (0 chat calls);
  - a denied origin;
  - the grant button;
  - no console errors.
- It needs **Chrome for Testing / Chromium**: branded Chrome 137+ ignores `--load-extension`. Without one, every case reports SKIPPED.
- First green run: 2026-11-20, 10/10 three times.

## First live benchmark (2026-11-21)

`scripts/ext_bench.py` ran 14 tasks × 5 reps against the AWS server, with `glm-4.7-flash` planning and free Gemma for classification. The tasks are in `bench/ext/tasks.json`; the raw results are in local `bench-results/ext-bench-2026-11-21/`.

**Totals:** 55/70 runs succeeded (79%, 95% CI 68–87%). The whole run cost **$0.057**: a median of $0.0004 and 4.5 s per run, with 194 LLM calls.

| task group | success |
|---|---|
| single actions (open, filter, tick, select, add, type, navigate + act) | 45/45 |
| password hand-off | 9/10 (the 1 miss: the classifier did not understand the request; nothing was filled) |
| "go to the next page" | 1/10, a real loop bug: every snapshot is a new page, so the planner clicks Next again until the 8-step limit; the repeat guard cannot see it |
| page question ("price of X?") | 0/5, expected: the server is page-blind until PR3/PR5′, so it answers from the KB and abstains |

Related: [[wiki/concepts/open-web-extension/accounts-and-quota]], [[wiki/concepts/dom-agent]], [[wiki/concepts/tool-chaining]].
