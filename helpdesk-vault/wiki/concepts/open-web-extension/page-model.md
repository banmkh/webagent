---
type: concept
tags: [extension, page-model, perception, pii, prompt-injection, open-web]
updated: 2026-11-21
status: current
sources: ["src/copilot/ui_page_model.py", "src/copilot/ui_agent.py", "src/copilot/app.py", "extension/src/page-model.ts", "extension/src/pii.ts", "extension/src/content.ts", "tests/test_page_model.py", "extension/src/__tests__/page-model.test.ts", "extension/src/__tests__/pii.test.ts", "helpdesk-vault/plans/open-web-extension-plan.md", "helpdesk-vault/plans/page-aware-planner-aws.md"]
---

# Page Model v2: the agent can read the page (PR3)

**TL;DR:** a v1 snapshot lists only the page's **controls**. The agent could click "next" but could not answer "how much is this book?": the live bench scored 0/5, because the question fell through to the KB and the agent abstained. In v2 the extension also sends what the page **says**: `main_text` sections, structured `facts` and the user's `selection`. These are PII-masked on the client and rendered as untrusted data inside the snapshot fence.
- v2 is extension-only. The embedded widget and its pinned v1 path are untouched.
- PR3 is perception only: the page text now reaches the planner prompt. Answering from it with citations: [[wiki/concepts/answer-planner]] (PR5′).

## What the extension sends (`extension/src/page-model.ts`)

| field | content | limits |
|---|---|---|
| `page_type` | heuristic: challenge, error, login, checkout, product, listing, article, search, form, other | `challenge` → refused, 0 LLM calls |
| `regions` | landmarks (banner, navigation, main, aside, footer, dialog, labelled form or section, iframe); each element gets a `region` index | ≤30; another-origin iframe → `unsupported` |
| `main_text` | `<main>` (or the body without nav/header/footer/aside), split at headings | ≤24 sections, ≤6000 chars (12 / 2000 until 2026-12-03); an image outside a link gives its alt text |
| `facts` | JSON-LD Product/Offer, Event, Article; `<time datetime>`; `itemprop=price`; `<dl>`; 2-column table rows; breadcrumb | ≤20; label ≤80, value ≤200 |
| `selection` | the text the user highlighted | ≤500 |

- **Query-biased selection.** When the page is over budget, the lead section is always kept and the rest are ranked by overlap with the user's message (diacritic-folded). Each long section contributes a window around the first hit, so a number deep in a long section survives.
- **Never read:**
  - form-control values, buttons and options;
  - text that is hidden or visually hidden (`hidden`, `aria-hidden`, display or visibility none, opacity 0, font-size 0, clip, off-screen);
  - scripts and styles;
  - other-origin frames.
- **PII** (`pii.ts`, plan §3.4):
  - **masked:** emails, phone numbers (9–15 digits), SSN-like ids, cards (Luhn), IBANs, JWTs, long tokens, `key=secret`;
  - **never masked:** prices (currency mark or 3-digit grouping);
  - **left as is:** values the user typed in the chat;
  - **not handled (residual):** free-text names and addresses.
- **Per-site off switch:** the panel toggle "Read page text on <host>" (`pageTextOff` in `chrome.storage.local`). When off, only the structure is sent.

## What the server does with it (`src/copilot/ui_page_model.py`)

- **Who gets v2.** `app.py` keeps the raw body (`ChatRequest._dom_snapshot_raw`, because the v1 model drops unknown keys). It calls `parse_v2` only when the policy is `extension` and the body has `v:2`. `parse_v2` runs the v1 parse first (origin policy, refs, challenge labels), then adds the v2 fields.
- **Rendering.** `render_snapshot_note` delegates to `render_v2`, inside the **same nonce fence**. It adds `page type`, a `Regions:` line and the element suffix `in=rN shadow frame=N`, then:
  - `SELECTED BY THE USER`;
  - `FACTS … [fN]`;
  - `PAGE TEXT … [sN]`.

  Page text is budgeted first; elements get the remainder of the 16k cap.
- **Trust.** Fence tokens (`<<<`, `>>>`) are stripped from every v2 string. No v2 field feeds a level, preimage, fingerprint or spec; tests inject into a section, region label, title or fact and the level stays ≥ L2. A ClickFix phrase in section text → `ui_challenge_page`.
- **Privacy.** Page text lives only in request state. It is not in trace lines below `COPILOT_TRACE=full` (tested), not in the usage log, and not in any stored plan.

## Contracts and tests
- `tests/fixtures/ext_snapshot_v2_books.json` is written by the TypeScript test from a books.toscrape-like page and parsed by `tests/test_page_model.py`. Both sides agree, and the "Tipping the Velvet £53.74" section survives.
- **Server:** 30 tests (limits → 422, normalisation, fence stripping, budget, challenge, injection, trace privacy).
- **Client:** 16 page-model tests and 4 PII tests.

Related: [[wiki/concepts/open-web-extension/extension-runtime]], [[wiki/concepts/dom-agent]], [[wiki/concepts/dom-agent/level-rules]].
