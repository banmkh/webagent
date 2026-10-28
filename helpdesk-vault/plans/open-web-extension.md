---
type: plan
slug: open-web-extension
status: scope-approved
base: v3 (after dom-agent-ui-steps merges)
updated: 2026-10-29
tags: [plan, task-template, extension, open-web, dom-agent, page-model, context, compatibility]
sources:
  - helpdesk-vault/plans/dom-agent-ui-steps.md
  - loikhuyen3 (advisor feedback, repo root, untracked)
---

# Task Template (Step 0 draft): WebAgent on the open web, as a Chrome extension (`open-web-extension`)

> **Status: scope approved by the user on 2026-10-29.**
> - **[D1]** = (a) personal token.
> - **[D4]** = (a) Page Model v2 in this slice.
> - **[D5]** = (a) page-grounded Q&A.
> - **Test sites:** all 4 approved.
> - **[D2], [D3], [D6], [D7]** take the recommended default (a). The user may still override them at the PLAN gate.
>
> **Next steps, in order:**
> 1. EXPLORE / DISCUSS / PLAN (architect) runs after `dom-agent-ui-steps` is implemented, so the
>    plan targets real code.
> 2. Then the PLAN gate: the user approves the architect's plan.

## Goal

Let WebAgent help a user on **websites that do not cooperate**: no embedded widget, no host token,
no host tool catalog, no host guide. It ships as a **Chrome/Chromium MV3 extension**:
- the **side panel** is the chat window (this also answers the advisor's "tích hợp cửa sổ chat");
- a **content script** perceives and acts on the page;
- a **service worker** keeps the session and talks to the existing backend.

The agent must understand page context well enough to complete simple multi-page tasks on a
handful of simple public sites. It uses the **same server brain and the same security model** as
the embedded widget.

Advisor framing (`loikhuyen3`): "mở rộng trang web (không cần hợp tác với host) → hướng phát
triển, scope nghiên cứu". This slice is the **research prototype**: it measures compatibility and
context understanding on a small site set. It is not a store-ready product.

## Relation to `dom-agent-ui-steps` (divergence analysis)

**Reused unchanged** (the reason `dom-agent-ui-steps` Revision items 1–2 exist):
- server: one-step planning, the §3 level rules (structure-derived, labels and guides only raise),
  refusal codes, the 8-step cap, the nonce-fenced snapshot, frozen-spec confirm, single-use claim,
  token accounting;
- client: `dom-snapshot.ts` / `dom-actions.ts` / `ui-agent.ts`, imported by the content script.

**Changed or new** (the parts that differ):

| Area | Embedded widget (today's plan) | Open-web extension (this plan) | Size |
|---|---|---|---|
| Identity | host signs JWT / host_context behind service token | the **user** authenticates to WebAgent directly **[D1]** | M |
| Origin policy | one pinned `COPILOT_SITE_ORIGIN` | per-site grant by the user + server-side denylist via `origin_allowed` **[D2]** | S |
| Navigation | full-document navigation ends the loop | the loop **survives navigations** (state in the service worker); a cross-origin hop pauses and asks **[D3]** | M |
| Page understanding | flat element list (`dom_snapshot` v1) | **Page Model v2**: a11y roles and regions, page type, main-text summary (superset of v1) **[D4]** | L |
| Q&A | RAG over the admin-crawled corpus | adds **page-grounded Q&A** over the current page text (CLAUDE.md lists "DOM grounding" as deferred, so this un-defers it) **[D5]** | M |
| Site knowledge | host-authored UI guide | optional **site memory**: user-scoped, draft → user approves, tighten-only like the guide **[D6]** | M |
| Anti-bot | n/a | never bypass: CAPTCHA, Turnstile or a challenge page → stop, hand the step to the user | S |

**Verdict:** the core is shared; the differences sit at the edges (identity, navigation, perception).
This is a separate feature run after `dom-agent-ui-steps`, not a rewrite of it. Two items are large
and are user decisions:
- **[D4] Page Model v2**;
- **[D5] page-grounded Q&A**, which changes a CLAUDE.md deferred surface.

## Scope & constraints

- **Surface:**
  - new `extension/` (MV3 manifest, side panel, content script, service worker, Vite build);
  - backend: auth mode, `origin_allowed` policy, Page Model v2 parsing and prompt rendering,
    page-Q&A path, optional site memory;
  - wiki and docs.
- **MUST NOT CHANGE:**
  - the 5 security invariants;
  - widget and host behaviour when the extension mode is off (default off);
  - the `/v1/chat` contract, which only gains optional fields.
- **Never:**
  - solving CAPTCHAs;
  - spoofing fingerprints or user agents;
  - acting on password, card or CVC fields;
  - L3-class actions (payment, account deletion, password change);
  - screenshots without explicit per-use consent.
- **Privacy:**
  - PII masking runs client-side before upload: emails and phone numbers in page text are masked
    unless the user typed them.
  - The default sensitive-category denylist is read-only or refused: banking, health,
    government ID, admin consoles.
- **Dependencies:** none new for the backend. The extension reuses the widget's Vite + Preact
  toolchain; `@types/chrome` is the only proposed dev-dependency **[D7]**.
- **Budget:**
  - live LLM ≤ 20 calls per measurement session;
  - free OpenRouter models first (`google/gemma-4-31b-it:free`, `google/gemma-4-26b-a4b-it:free`);
  - all tests mocked.

## Decisions for the user (recommended default first)

- **[D1] Identity:**
  - (a) **personal extension token**: the user pastes a per-user token minted by the WebAgent admin
    API into the extension options; the server maps it to a `user_ref`. Recommended, smallest.
  - (b) full login (OAuth / email).
  - (c) anonymous: guest mode with UI actions allowed.
- **[D2] Origin policy:**
  - (a) user grants each site (Chrome `activeTab` / optional host permissions), plus a
    server-side denylist of sensitive categories, plus an optional allowlist used for the test
    phase. Recommended.
  - (b) allowlist only.
- **[D3] Cross-origin navigation:**
  - (a) pause and ask "continue on `<new site>`?"; on yes, re-grant and continue. Recommended.
  - (b) always stop.
- **[D4] Page Model v2 in this slice:**
  - (a) yes, as a versioned superset (`dom_snapshot.v = 2`: `regions`, `page_type`,
    `main_text` ≤ 2 000 chars; v1 still accepted). Recommended.
  - (b) v1 only, with v2 later.
- **[D5] Page-grounded Q&A** ("what does this page say about …"):
  - (a) yes, answers cite the page section and abstain when the page lacks it. Recommended.
  - (b) no, actions only.
- **[D6] Site memory:**
  - (a) later slice; this slice records runs only. Recommended, to keep the slice small.
  - (b) include now.
- **[D7] Extension build:**
  - (a) `extension/` in this repo, Vite multi-entry, shares `widget/src` modules by relative
    import, plus `@types/chrome` as a dev-dependency. Recommended.
  - (b) separate repo.

## Test sites (initial; the user approves the list)

The order runs from easy to hard. All are public, need no login, and are made for or tolerant of
automation practice:
1. **Demo shop** (`widget/demo-shop.html` from `dom-agent-ui-steps`) served **without** the widget
   script. This gives the same tasks C/D/E/P as the embedded run, so the numbers can be compared
   directly.
2. **books.toscrape.com**, a sandbox built for scraping practice: browse a category, open a book,
   read the price and stock (page-Q&A plus navigation).
3. **the-internet.herokuapp.com**, an automation-practice site: form auth (practice
   credentials only), dropdown, checkboxes, dynamic loading, iframe, shadow DOM. This measures
   compatibility tier by tier.
4. **Wikipedia** (read-only): search a topic, open the article, answer a question from it
   (page-Q&A; no edits). It stays within normal human-rate browsing.

## Acceptance criteria (draft)

**Functional:**
- **Demo shop without the widget:** C, D, E and P complete with the same level behaviour as the
  embedded run. The L2 card appears in the side panel. Pay, delete and password are refused.
- **books.toscrape:** "find the cheapest book in Travel and tell me if it is in stock" completes
  across ≥ 2 navigations, with a cited answer.
- **the-internet:** dropdown, checkboxes, dynamic-loading wait and form auth (practice credentials
  the user types) each succeed.
  - Shadow DOM and same-origin iframe elements are reachable.
  - Cross-origin iframes are reported as unsupported, never acted on.
- **CAPTCHA / challenge page** (fixture page) → stop with "please complete this step yourself"
  and **no** action.
- **A step with no visible effect** (DOM unchanged and URL unchanged) → reported, never blindly
  retried.
- **Cross-origin link** → pause-and-ask **[D3]**.
- **Denylisted category** → refused.
- **Injection payloads** in page text, labels and `aria-*` attributes cannot change a level or
  trigger off-request actions.

**Measured (≤ 20 live calls, free models):**
- tasks per site: success, LLM calls, prompt and completion tokens, steps, latency;
- the same task embedded versus extension on the demo shop.

**Quality:**
- pytest, widget vitest and `tsc`, and the extension build all green;
- the extension loads unpacked in Chrome;
- the Docker builder pytest is still the CI gate.

## Phases (proposed)

- **P0 — Shell.** MV3 manifest, side panel chat, content script running the shared modules,
  service worker relaying `/v1/chat` and `/v1/confirm`, personal token **[D1]**, per-site grant
  plus `origin_allowed` policy **[D2]**.
- **P1 — Compatibility + context.**
  - Navigation-surviving loop **[D3]**.
  - Page Model v2 **[D4]**.
  - Shadow DOM and same-origin iframes.
  - SPA settle (history API + MutationObserver quiet window).
  - "No-effect" detection.
  - CAPTCHA/challenge detection.
- **P2 — Page-grounded Q&A [D5].**
- **P3 — Measurement + write-up.** Bench across the 4 sites, wiki page, slide numbers.
- **Later slices:** site memory **[D6]**, vision fallback for canvas and complex UI (consent-gated),
  Firefox.

## Target files (draft; the architect refines them after approval)

- **New:** `extension/` (`manifest.json`, `src/sidepanel.tsx`, `src/content.ts`,
  `src/service-worker.ts`, `src/page-model.ts`, `vite.config.ts`, tests),
  `tests/test_extension_auth.py`, `tests/test_page_model.py`,
  `widget/test-pages/captcha-fixture.html`.
- **Edit:** `src/copilot/ui_agent.py` (v2 snapshot, `origin_allowed` policy),
  `src/copilot/app.py` (extension auth mode), `src/copilot/config.py`, `.env.example`,
  `src/copilot/nodes/classify.py` (page-Q&A routing), `src/copilot/nodes/retrieve.py`
  (page source), wiki pages, `CLAUDE.md` §4–§5.

## Worktree

slug `open-web-extension`; branch `feature/open-web-extension` off `origin/v3` **after**
`dom-agent-ui-steps` merges; worktree `.claude/worktrees/open-web-extension`. Push and open PRs only
to origin (banmkh/helpdesk), with PR base `v3`.
