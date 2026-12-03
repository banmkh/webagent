---
type: concept
tags: [extension, open-web, mv3, service-worker, content-script, loop, security, e2e]
updated: 2026-12-03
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

## Site permission: per account (2026-11-21)
- **The rule.** WebAgent works on a site only if (a) Chrome granted the host permission **and** (b) the site is in the signed-in account's own allow list. Chrome permissions are per browser profile; the account list lives in `chrome.storage.local.siteGrants`, keyed `account:<username>` or `guest:<token_id>`.
- **Effect.** Account A allowing a site never allows it for account B on the same Chrome. B sees "Allow on this site" again; Chrome does not prompt a second time, and the click records B's own consent.
- **Grant handling.** `granted` is accepted only if Chrome really holds the permission. Bench origins are pre-granted for every account (bench build only).
- **Site status.** The worker computes `PanelState.site {origin, granted, denied, readText}`, because only it knows the account. It does so on `hello`, on tab activation or navigation, and after sign-in, sign-out or a grant.
- **Panel banner.** The panel shows the status **as soon as a site is opened**: an "Allow on this site" banner, a "does not work on …" notice for denied categories, or nothing when allowed. It no longer waits for a first message.

## Panel look (2026-11-21)
- **Components.**
  - a gradient header (site host, avatar, quota meter);
  - a welcome card with suggestion chips;
  - bubbles with a bot avatar and a step timeline;
  - a typing indicator (not a `.turn`) and citation chips;
  - icon cards for confirm and hand-off, plus a rounded composer with a send/stop button.
  - since 2026-11-29 a "Critical step (L3)" card for payment / password-change / delete-account steps: a code box where the user types `000000`; a wrong code keeps the card with an error, too many wrong codes end the turn ([[wiki/concepts/dom-agent/level-rules]]).
- **Icons.** They come from fixed SVG path data built with `createElementNS`; there is still no `innerHTML` anywhere.
- **Colours** (`theme.ts`): six preset gradients or any custom accent (its partner is rotated 40° in hue), plus Auto / Light / Dark.
  - Header ink is chosen for the best worst-case contrast across both gradient ends; every preset keeps at least 3:1 (tested).
  - The theme is saved in `storage.local.theme` and shared by the panel and the options page. It is applied through CSS custom properties only.
- **Future.** A user-uploaded picture as the panel background (roadmap).

## Reliability lessons (2026-11-21)
- **Idle worker.** MV3 stops an idle worker (~30 s), which disconnects the panel port. The panel now reconnects on demand and sends `hello` before the queued command. Before this, Send silently did nothing.
- **Stale state over `await`.** Never write `panel = { ...panel, x: await f() }`: the spread captures the panel *before* the await and erased turns added by a concurrent command (a `hello` racing a `start` dropped the reply). Always await first, then merge; this is `refreshSite()`, covered by a concurrency test.
- **Unexpected errors.** Any command error is logged and shown as a notice; the panel unblocks.
- **E2E isolation.** Each e2e or bench browser loads a private copy of the build, so another `build:bench` cannot swap the extension mid-run.

## From real 👎 feedback (2026-11-23)
Two 👎 votes came from vague shopping requests ("đồ dạ hội nam, ngân sách 1 triệu", "đang ốm cần đồ bồi bổ"). They were classified as page questions and abstained with "not found on this page".
- **Task rules:** a vague need (an occasion, a budget, "not sure what to buy") opens the matching category and its price filter; the search box is used only with short product words, never the whole sentence. When the list shows, finish with a few concrete picks (name and price).
- A mid-loop **outlier after real steps** becomes "done" with the steps done so far ("Những gì đã làm: …"), instead of "I didn't understand".
- **Filter recovery** now also covers a repeated dropdown choice in a GET form, which is then applied.
- **A log-in "done" while a password field is still empty** becomes a hand-off. This was seen once in the regression run: the model answered "done, I never type passwords". `_SECRET_REQUEST` now also matches "log me in" and "sign me in".
- **Over-fitting check.** The original 19-task set on non-shop sites (books, quotes, the-internet) scored 56/57 = 98% with the new rules, against a 94/95 baseline. There was no regression; the single miss was the log-in "done" above, now fixed.

## Chat scroll (2026-11-23)
The panel re-renders from scratch on every state push, and that reset the chat to the top: the user had to scroll down after every reply. `sidepanel.ts` now behaves Messenger-style:
- `scrollState` / `restoreScroll`: a reader at, or within 48 px of, the bottom stays at the bottom; a reader scrolled up keeps their offset; sending a message always jumps to the bottom. The jump is instant, because `scroll-behavior: smooth` is suspended around it.
- `nextUnseen`: turns that arrive while scrolled up are counted (the user's own messages are not), and a "↓ N new messages" pill (`.jump-new`) offers a smooth jump. The pill disappears when the reader reaches the bottom.
- Verified in headless Chrome: the offset is kept across a full repaint (300 px → 300 px), and a reader at the bottom is still at the bottom after a new turn.

## Loop fixes from ShopTest (2026-11-23)
Live use on a test shop showed the loop stopping after every search or filter fill: the model re-planned the same `ui_fill` and the identical-step guard ended the turn. Locally it reproduced 1 time in 3 on deepseek-v4.1-flash.
- **Step note names what was done.** For a v2 snapshot, `app._describe_ui_steps` reads each executed step's STORED plan (owner-checked) and `ui_agent.describe_stored_step` writes `ui_fill: filled "Từ khóa tìm kiếm" = "áo polo" → ok` into the chain note (`chain.tool_results_note`), plus "do NOT fill it again; continue, usually by submitting that form". The widget's own report is never used for this. After the fix: 6/6 correct submits.
- **Repeat fill → submit.** If the model still repeats a fill, `plan._submit_instead_of_refill` binds a click on the first enabled submit of the same form after the filled field (`ui_agent.submit_after_fill`), through every normal rule. No submit, or a refusal → the old "just completed" stop.
- **GET form submit is L1** (extension only): see [[level-rules]] S1-get.
- **Filter groups are read.** `page-model.ts` treats `<summary>` / `<legend>` as section headings, so a collapsed "Thương hiệu" group becomes its own rankable section.
- **Fixed replies follow the user's language.** `copilot/i18n.py` `localize` (applied once in `respond_node`) swaps the abstain, "no actions" and loop-stop texts to Vietnamese for a Vietnamese message; LLM text and English users are unchanged.
- Sweep (same day): every remaining fixed text — greeting, default "done" summary, step-limit stop, "didn't understand", missing-arg question — now has a Vietnamese form; `respond_node` also localizes clarifying questions. `tests/test_i18n.py` checks each table key still exists in `src/`.
- "What can I do?" in the extension now answers with `capabilities.EXTENSION_REPLY` (answer from the page, operate the page with confirmation for submits/changes, hand-off for secrets/CAPTCHA) instead of the embedded "site docs / no account actions" text.

## Exploration findings on ShopTest (2026-11-23)
These came from generic requests run through the real extension (bench build, headless Chrome) against a local server on the latest code. A harness played the user's part of each hand-off.
- **Never sign out unless asked.** After a log-in hand-off, the model clicked "Đăng xuất" on the page the user had just signed in to. `plan_node` now stops any click on a logout control (`ui_agent.is_logout_control`: logout / sign out / đăng xuất …) unless the message asks for it (`asks_logout`). The chain note also says that after a `user_handoff` the model should answer "done" if the request is complete and never undo what the user did.
- **Action with no name.** `{"category":"action","action_name":""}` is now treated as outlier, so the hand-off and clarify rules apply (it used to be refused as `unknown_action`). Sign-up requests (`sign up`, `register`, `đăng ký`, `tạo tài khoản`) join `_SECRET_REQUEST`.
- **Form clobbering broke every snapshot on a product page.** ShopTest's `<button name="action">` makes Chrome's `form.action` return that button, not a URL, so `describe()` threw (`e.replace is not a function`) and the loop stopped at once with "page changed". `dom-snapshot.ts` now reads the form method and action from the attributes (`formMethod` / `formAction`, HTML defaults). jsdom does not clobber, so the unit test simulates it. This affects the embedded widget too.
- **Panel fixed texts** (stop reasons, refusal texts) follow the request language (`extension/src/i18n.ts`, same rule as `copilot/i18n.py`).
- **OpenRouter base URL.** An explicit `COPILOT_LLM_BASE_URL=https://openrouter.ai/...` is no longer treated as a local backend (`llm._local_backend`). Treating it as local sent the llama.cpp thinking switch, and DeepSeek returned empty completions.
- **Hand-off can drop the step before it.** ShopTest redirects "add to cart" to the login page, and after the sign-in the item was not in the cart, yet the agent once reported success. The post-hand-off note now says to judge only from the current page and to redo the lost step. Measured: no more false success, and the full flow completed (variant → add → hand-off → redo → confirmation).
- **Summary language.** The v2 rules ask for the "done" summary in the request's language. `ui_invalid_step` has panel texts.
- **Task rules (v2 only, `ui_agent.ui_task_rules`).** Plan the first step of a multi-step goal instead of answering outlier. Shopping requests are page actions. Use sort and filter controls for "cheapest / best rated / brand / under X". Open a result's own link. With 0 results, widen the search before saying "done".
- **Header / footer section.** `page-model.ts` `collectChrome` adds one ≤400-character section, "Header / footer", built from every block outside `<main>` in page order (top bar, header, footer). It is placed last, so on a long page it survives only when it matches the question.
- **Emoji cut → 422.** `.slice()` could split a surrogate pair (📱) and leave invalid Unicode. The server rejected the snapshot, and the panel said "could not reach the server". All cuts now use `extension/src/text.ts` `cut()` (page text, chat history, challenge detail).
- **R6 "card" false positive.** Every ShopTest product tile carries `data-testid="product-card"`, so opening any product was refused as a payment card. The lone word "card" is now checked only on the label and the link or form target; payment words are still checked everywhere.
- **Filter tick → apply.** A repeated tick of a checkbox or radio in a GET form (a filter) becomes a click on that form's submit. Toggles in POST forms are never escalated.
- Measured on the 15-task ShopTest set: 15/30 before → 18/30 with the task rules → **25/30** with the fixes above. Of the 5 misses, 2 are grader-strict ("deals" answered correctly), 2 were the slow-navigation flake, and 1 was `ui_invalid_step`.
- **Ready while still navigating.** `waitForReady` no longer accepts the OLD document as ready while the tab has a `pendingUrl`; that race made a snapshot vanish mid-read ("page changed") right after a sort click. The task rules add: do only what was asked ("I want to buy X" shows the items; cart, checkout, sign-in or order only when asked).
- **Slow navigation (the long-standing nav flake).** Over a slow server, a link click left the old page quiet for over 400 ms, so settle said "none" while Chrome was already loading the next URL. The step then read "(no visible change)" and the repeat guard stopped a working loop. Now, when settle says "none", the worker polls `chrome.tabs.get` for up to 1.5 s (`status: loading` or `pendingUrl`) and treats a started navigation as navigated.
- **Open gaps (not fixed, need a decision):**
  - multi-step goals ("add the best seller to the cart", "open the best rated") are answered as outlier, or the agent clicks a wrong link, instead of planning the first step;
  - "buy a cheap phone" is treated as a question, not as browse + sort;
  - after a search with 0 results the agent says done instead of trying a filter;
  - text in the header and footer (the hotline) is not in the page model;
  - a radio or checkbox inside a POST form is L2 (`post_form`), so choosing a variant needs a confirmation, and one add-to-cart took 3–4 confirmations.

## Generalization fixes from a multi-site suite (2026-11-24)
A 20-task suite generalized from 46 real user requests (news, university, contest site, shop), plus 3 new 👎. Plan and root causes: `helpdesk-vault/plans/webagent-generalization-plan.md`.
- **Page reading** (`extension/src/page-model.ts`):
  - `mergeHeadlines`: a run of heading-only sections (a news front page) becomes one section instead of using up the 12 slots.
  - When no section shares a word with the question (another language, or "summarize this page"), `selectSections` reads the page in order up to the budget instead of stopping after 4.
- **Page answers** (`nodes/generate.py` `_build_evidence_messages`): a broad request ("news on X", "summarize / translate") is answered from what the evidence shows. `<ABSTAIN>` only when nothing relates.
- **Task rules** (`ui_agent.ui_task_rules`, v2 only):
  - typos are read as the closest real words;
  - summarize / translate / "news on X" are questions about the page;
  - an answer on another page → act first;
  - statistics over items → open the list, then compute;
  - check what a search box searches;
  - several items → one at a time;
  - do not open item after item.
- **Loop stops** (`nodes/plan.py` `_is_cycle`, `_ui_stop`):
  - an A→B→A click, or the same control clicked a third time without a count, stops the loop;
  - every repeat/cycle stop on a v2 page with text is routed `build_plan → plan_answer` (`graph._after_build_plan`) and answers from the current page, given the server-described steps already done. The fixed line stays as the fallback when the answer abstains.
  - `app._describe_ui_steps` now also returns `ui_prior_steps`.
- **Count regex** (`asks_repetition`): only 2–99 counts; "1 bộ" and prices no longer switch the repeat guards off.
- **Step note** (`chain.tool_results_note`): "Count so far: clicked "Add to cart" ×2".
- **Measured locally** (deepseek-v4.1-flash, 2 reps):
  - news topic / typo / summarize-translate: 0/6 → 5/6;
  - "shop nào bán polo rẻ nhất": 0/2 → 1/2;
  - contest-site problems by topic: 0/2 → 2/2;
  - 👎 "1 bộ trang phục nam": 0/3 → 2/2;
  - 👎 "đồng hồ và trang sức": 3/3;
  - 👎 "Baso … tổng lượt bán": 2/2, correct sum.
  - Shop filter controls: unchanged, 10/10.
- **Site-neutral rules (2026-11-24, user: "optimize for every site, never for one website"):**
  - `ui_task_rules` is written in neutral terms (items, list, section, constraints) with examples from several kinds of site.
  - `tests/test_extension_chat.py::test_v2_prompts_carry_no_site_specific_words` fails if a v2 prompt names a site, a site's labels or its products.
  - Every fix is A/B-checked on held-out sites never used for tuning (VnExpress, Wikipedia vi/en, Hacker News, MDN, books/quotes.toscrape).
- **One retry after a model mistake** (`plan._retry_after_mistake`, graph `build_plan → classify`):
  - applies to `ui_invalid_step` / `ui_unknown_element` / `ui_cross_origin` on v2: the model is told what was wrong ("ui_fill types into text fields …", "that link leaves this website …") and gets ONE more classify call;
  - the refused step itself is never executed;
  - level and sensitive-field refusals are never retried.
- **Page re-read in the page's language** (`STATUS_REREAD`, `answer_plan.reread_state`, `loop.ts` `onResult`):
  - classify's `answer_plan` carries `page_query`: 3–6 keywords in the PAGE's language, cleaned and capped at 120 chars in `validate_plan`;
  - when the page answer finds nothing (no evidence or `<ABSTAIN>`) on a v2 page, the server returns `{"status":"reread","query":…}` once per request;
  - the loop re-snapshots the same page with `message + query` as the text-selection query, adds a `page_reread` tool result (one step of the cap) and asks again;
  - read-only: no element, no DOM action, the level rules untouched;
  - targets a question in one language on a long page in another (a Vietnamese question on an English article).
- **Collapsed menu links** (`widget/src/dom-snapshot.ts` `menus` option, extension only):
  - real links inside `nav`/`header`/menu roles that are hidden by a closed hover/click submenu are listed in document order, next to the menu item that opens them, at most `MENU_LINKS_MAX` = 80 per snapshot. At the end of the list, a capped render cut them off (IUH: e282 of 289);
  - `#`, `javascript:` and `[hidden]` links are skipped;
  - `.click()` on the link activates its href;
  - the embedded widget payload is unchanged (option off).
- **Same-page links are marked** (`ui_page_model._element_suffix`): a link whose route is the page shown (a `href="#"` menu toggle, a home link on the home page) renders "(links to this same page: opens nothing new)".
- **Enter in a text field** (`ui_agent.is_enter_submit`, v2 only):
  - `ui_click` on a one-line text/search input = press Enter. Level: L1 `get_form_submit` in a same-origin GET form, otherwise L2 `enter_in_field`;
  - the executor (`dom-actions.ts` `pressEnter`) dispatches keydown/keypress/keyup, then `form.requestSubmit()` unless the page cancelled the keydown;
  - for embedded v1, R4 still refuses it.
- **Rebind a re-rendered element** (`dom-actions.ts` `rebound`, `rebind` option, extension only):
  - when the planned element was detached (a news site re-renders its header after load), the step acts on the one connected element with the identical full description;
  - several identical links (same label, same live href) are one destination, so the first is used;
  - buttons and fields are never guessed between two;
  - when the old node was already garbage-collected (no description left), a LINK is found again by its stored preimage (tag|type|role|label|href). This was seen as a flaky "page changed" on VnExpress; after the fix the probe passed 4/4.
- **Step limit → continue**: the step-limit stop now says the steps above are done and to type "continue" / "tiếp tục"; a v2 task rule reads that as "keep working on the earlier request from the page shown now".
- **Echoed prompt markup** (`<EVIDENCE>`, `<QUESTION>`) is dropped from page answers.
- **Held-out sites** (never used for tuning: VnExpress, Wikipedia vi/en, HN, MDN, books/quotes.toscrape), 12 tasks × 2: `cc94a06` 14/24 → 16/24 (rules + page reading) → 18/24 (+ re-read). Follow-up fixes:
  - IUH menu 0/4 → 2/2;
  - VNOI problems by topic 0/2 → 2/2;
  - VnExpress section 0/4 → 1/2.
- **Still open:**
  - "add 2 items then open the cart" loses count (plan item 3, goal checklist);
  - composite "2 items + pay" exceeds the 8-step cap (plan item 4).

## Topic filters behind select widgets (2026-11-24, from a real 👎)
**Case.** A user asked for "problems on binary search" on a contest site. The agent typed the topic into the problem *name* search and opened the one problem whose title contained it. The page did have a problem-type filter, but the model never saw it. These are general causes, and the fixes are not tied to that site:
- **Widget-hidden selects.** select2, chosen, tom-select and choices hide the native `<select>` (with `aria-hidden="true"` or `display:none`) and draw a widget next to it. The snapshot skipped those selects as hidden. The new extension opt-in `widgets` (`dom-snapshot.ts` `isWidgetSelect`) lists such a select when its parent and the next sibling (the widget) are visible.
  - Its label falls back to the widget's placeholder or text.
  - It keeps up to `OPTIONS_MAX_WIDE` = 120 options; the widget default stays 50, and the server model now accepts 120.
  - `ui_select` sets the native value and fires `change`, which select-widget libraries listen to.
- **Checked on other sites (2026-11-25):** the official demo pages of four select-widget libraries.
  - Snapshot:
    - select2 (`aria-hidden`): all listed.
    - chosen (`display:none`): 16/16 listed.
    - tom-select (clip only): already listed before this change.
    - choices.js: **0/22** at first. It marks the `<select>` itself `[hidden]`. Fixed: only a hidden *ancestor* excludes the select; `data-placeholder` is used as its label.
  - Execution: setting the native value updated only select2 and tom-select on screen. With the executor option `widgets` (extension only), `dom-actions.ts` `syncWidget` now does two things: it fires chosen's `chosen:updated`, and when the widget still does not show the choice, it opens the widget and clicks the dropdown entry whose text matches (`[role=option]`, `[role=treeitem]`, `[data-choice-selectable]`, `li.active-result`). The native value is then re-asserted to the approved option.
  - Result: agent tasks on the four demos went 1/4 → 7/8. The miss was an ambiguous "first box" that picked a plain select above the select2 one.
  - DMOJ, a real filter site, sits behind a Cloudflare challenge, so it was not used.
- **Script links.** An `<a>` with no `href` but `cursor:pointer` ("Go", "Apply") is now listed under `widgets`. The server levels it L1 `script_link` for v2, when it is outside a form or in a GET form; a POST form stays L2 `post_form`.
- **Option labels in the prompt.** v1 listed the first 20 option *values* (`31`), which mean nothing to the model. v2 (`ui_page_model._options_text`) lists every option's visible text within a 2400-character budget. Embedded v1 is unchanged.
- **Rules.**
  - New: a topic, category or type is a filter. Choose it in the page's filter select or filter links, then apply. A name search box is not a topic search. If this page's filters are for other things, open the right section first.
  - "A topic" was removed from the vague-need rule, which had sent topics into the search box.
- **After a select.** `chain.tool_results_note` now says: the option stays selected, do not select it again, and apply it with the form's button or Enter.
- **Retry hint.** For `option_missing`, the hint now names the value the model tried and asks for an option exactly as listed, or another control or section.
- **Option text shown to the user.** For id-valued lists, the bound step keeps the option's text as `option_label` in the frozen spec. Confirm cards (`Select "Binary search" in …`) and step lines (`describe_stored_step`) show that text instead of `31`. The executor still sets the real value. Found in the live AWS check.
- **Data tables** (`page-model.ts` `dataTableHeading`).
  - A table with a caption or header cells becomes its own section, named by the caption or `Table: col | col`. Layout tables are not affected.
  - Before, a results table with no heading above it was read as part of the sidebar's "Hot problems" section.
  - Table text is read from the first row with up to 1000 characters (`TABLE_WINDOW`), not a window around a matching word.

**Measured locally** (`deepseek-v4.1-flash`):
- the user's own request: 0 → 6/6 runs (one more run had a correct path but the site returned a network error);
- the same request starting from the contests page: 0 → 4/6. That start remains flaky: the model sometimes uses that page's contest-tag filter.
- Shop filter tasks: 8/8.
- Held-out sites: 10/12 (the known MDN modal and news typo failures).

**Live on AWS** (`12b6a1d`): the user's own request 2/2, answering with the filtered table's problems; the same request from the contests page 1/2. In the failed run the model proposed "Virtual join". That step was L2 `submit_control`, so a real user gets a confirm card; the bench auto-confirms.

## Sliders, filter order and old workers (2026-12-02, from a real 👎)
**The vote.** On a contest site (DMOJ) the user asked for ad-hoc problems with points from 0 to 2, highest first. The point range is a two-thumb slider, which was not in the snapshot, so the model typed "0" and "2" into one text field, twice, and the turn ended `ui_invalid_step`. A second request in the same session chose a topic, then clicked the sort link before "Go", and lost the filter.

**Sliders.**
- *Snapshot* (`SnapshotOptions.widgets`, extension only): `[role=slider]` thumbs are listed. `dom-snapshot.ts` `sliderLabel` names them from ARIA or the text above the track; two thumbs with one name become "(from)" / "(to)". The label never contains the value, so moving a thumb does not change the preimage.
- *Position*: `range {now,min,max}` is display only. `sliderValue` prefers a numeric `aria-valuetext`, because noUiSlider before 12 puts a percent in `aria-valuenow`; then `min`/`max` are left out.
- *Step*: `ui_fill` with a plain number, both ends in one step (`ui_agent.is_slider`, v2 only). Same levels as a text fill; a number the user did not say still gets a card.
- *Executor* (`dom-actions.ts` `setSlider`): native value for `<input type=range>`; arrow keys for ARIA sliders; else a synthetic drag that finds the position by bisection, since stops may be uneven. It ends on the closest stop; a tie stays inside the asked range. The real value is in the outcome ("to 1.9 (the closest stop to 2)"). It waits with message tasks, not timers, which Chrome throttles to 1/s in a background tab.
- A slider that will not move aborts with `slider_stuck`: the panel asks the user to drag it and type "continue".
- Checked in Chrome on the DMOJ site (noUiSlider 10), noUiSlider's current site, Material UI and Radix. jQuery UI handles have no ARIA role and are still not seen.

**Filter order** (all v2 only, in `nodes/plan.py`):
- `pending_filter_apply`: the last step set a dropdown, tick box or slider in a GET form, and the planned click is a link → the form's apply control is clicked first. Not after typing (the link may be a suggestion), never for a POST form.
- `submit_after_fill` also accepts a scripted apply control (`<a>Go</a>`, "Apply", "Lọc"), not "Clear" / "Reset".
- `_same_choice_again`: the same option chosen again is a repeat even when the widget's label changed.
- `reverses_sort`: a second click on the column just sorted (its label now has ▾ / ▴) is questioned once; the model may insist.

**Two prompt bugs found with the real model:**
- A link with a query (`?order=…`) was marked "links to this same page: opens nothing new". Routes carry no query, so every sort and page-number link looked like the current page.
- `chain.tool_results_note` kept saying "next press apply" after "Go" had been pressed, so the model pressed it again and the loop stopped.

**Confirm used the v1 rules.** `action_from_ui_snapshot` rebuilt the snapshot without `v`, so a confirmed "press Enter in this field" card always ended refused. The frozen spec now has `page_v: 2`; the stored level stays the floor.

**Abstain marker.** An answer that explained first and ended with `<ABSTAIN>` was shown with the marker. It now asks for the re-read when one is left, else the text is kept without the marker.

**Old service worker.** The user's browser ran a worker of 2026-11-23 against files of 2026-11-25: every build was `0.1.0`, and Chrome keeps the installed worker while the version is the same. So the re-read and feedback-context features looked broken. Each build now has its own version, `0.1.<days since 2026-01-01>.<minute, UTC>`, baked into the code (`__WEBAGENT_VERSION__`) and sent as `client_version`. A panel newer than its worker shows "Reload WebAgent" (`data-banner=stale`).

**Result** (local server, live model, 4 tasks on 3 sites): 8/12 with sliders and apply-first only, 14/16 after the two prompt bugs, 16/16 with the sort check. About $0.23 in total. Small sample, and two of the sites were used while fixing.

## First step given up, and several options (2026-12-03, from a real 👎)
**The vote.** On the contest list the user asked for problems on "binary search or two pointers, under 30 points, descending" and got "I didn't understand". The feedback case showed the model had understood: it answered `action` with an empty `action_name`. Replayed live, it also answered `outlier` ("this page is the contest list") in most runs.

- **One more try for a first step.** On a v2 page, an unnamed action, or `outlier` before any step, goes through `_retry_after_mistake` (`no_step`) instead of ending the turn. A second `outlier` asks the user as before. A log-in request on a page with a secret field keeps its hand-off with no extra call. Cost: one extra classify call on a message that really is unclear.
- **The correction is placed last.** `ui_retry_hint` is a system message right before the user turn. Inside the executed-steps note the model read past it and repeated the same mistake.
- **Multi-choice selects.** `<select multiple>` is marked `multiple` in the snapshot (extension) and "multi-choice" in the prompt. `ui_select` takes a list there and sets exactly those options; the card shows all of them. `merge_choices` keeps the first option when the model picks them one step at a time; before, the second replaced the first. A part of what was just chosen counts as a repeat.

**Result** (live model, local server): the user's request 5/5, the 2026-12-02 one 5/5, a topic request on another judge started from its contest list 4/5 (one run stopped on an external link). About $0.20 over four rounds.

## "No visible change" looks at what is shown (2026-12-03, from a real 👎)
On YouTube the loop opened "More actions", clicked "Add to queue" and stopped with "the last two steps changed nothing", although both had worked. `settle.ts` `textSignature` compared all text nodes, hidden ones too, and YouTube keeps a menu it has shown once in the page and only switches it to visible. The signature now holds **visible** text (`checkVisibility`) and visible control state (`aria-expanded/pressed/checked/selected/current`, ticked boxes, dialogs, menus, players), open shadow roots included. Reproduced on youtube.com by reopening one menu: old `none`, new `dom`; an idle page stays equal; 3–8 ms per call. A step whose only effect is not shown at all (saved on the server) still reads as no change.

## Same-site new-tab links, changed labels, toggles (2026-12-03, from a real 👎)
On a docs site (openrouter.ai) "find the image models" ended with "that link leads to another website". The "Models" link is same-origin but written `target="_blank"`, and R3 refused every such link. All below is extension / Page Model v2 only.

- **R3.** A same-origin `<a target=_blank>` outside a form is rated like a plain link (`ui_agent._opens_in_same_tab`) and `dom-actions.ts` opens it in the current tab, since the loop follows one tab. Another origin is refused as before, on the server and again in the executor. `ui_read` may use such a link too.
- **The element changed before the step ran** (`page_changed`: the tab said "Image0" until its counter loaded). The preimage check still stops the step; the loop now takes a new snapshot and lets the server plan again, with a new card if one is needed. At most twice in a row, within the step cap.
- **Toggle state.** `on` marks ticked boxes, radios, switches, selected tabs and pressed buttons ("ON" in the prompt), because the model ticked "Image" and then clicked it again. Not part of the preimage.
- **Two mistakes after real steps** end in an answer from the current page (`plan._ui_stop`), not in an error line. On the first step they are still a refusal.

**Result** (live model, 3 requests on that site): 4/9 → 8/9 → 12/12, about $0.12. The check only tests that the right page was reached; several final answers still listed the filters rather than the models.

## Late navigations and false "human verification" (2026-12-03, from the WebVoyager pilot)
Found with 4 pilot tasks that are not in the benchmark sample ([[webvoyager-benchmark]]).
- **Lure phrases narrowed.** `ui_challenge.CHALLENGE_PHRASE_RE` (and its twin in `challenge.ts`) matched the bare words "terminal", "powershell" and "press ctrl", so the Hugging Face home page was refused because of one model name; airport terminals and "Press Ctrl+K to search" would be too. It now needs the instruction a lure gives: open / launch / run a terminal or PowerShell, press Win…, press Ctrl+V or Cmd+Space, Win+R, paste this command. CAPTCHA selectors, titles and the human-verification phrases are unchanged.
- **The document was replaced while the server was thinking.** The step never reached the new page (`no_snapshot`, "receiving end does not exist"): the driver reports `page_changed`, and the loop reads the page again. Nothing is recorded as done. A dropped channel during a step stays an error, because the step may have run.
- **Reading the page is retried once** after a late navigation (read-only).

## Going on when the page does not answer, and reading a page once it is filled (2026-12-03, from WebVoyager)
Round 1 of [[webvoyager-benchmark]] failed mostly by stopping early (14 of 46) and by not reading the result (12 of 46).

**Going on** (`nodes/explore.py`, v2 only)
- The page answer abstains, ends with `<PARTIAL>`, or itself says something is missing (`admits_gap`, also for a "done" summary) → the graph goes back to classify once with `EXPLORE_HINT`, asking for one step toward the missing part.
- The part already found travels with that step as `found`: server → extension → next request's `tool_results` → evidence `[n1]`. It is as untrusted as page text. `explore: true` marks such steps; at most `EXPLORE_MAX` = 4 per user turn, inside the 8-step cap.
- Safety: only an L1 page step, or typing search words the user did not write (L2, with its card). Anything else returns the answer there was. Another site is never opened, so an answer on a help subdomain stays out of reach.
- Never for a question about "this page" or a selection.
- Asked once more instead of ending: the same click again (`just_done`), and giving up after real steps (then the page is answered from, not "Done so far").
- A page whose text was sent whole is not re-read.
- Repaired in code, without a call: a question whose plan is broken JSON; typing into a dropdown or choosing in a text field (`fit_tool`). A mostly Chinese answer to a question with no Chinese is asked again once.

**Reading** (`settle.ts`, `content.ts`, `service-worker.ts`)
- After a page load the loop used to read as soon as the document was parsed. Now `arrive` waits for a quiet page, and up to 4 s more while a visible placeholder (skeleton, spinner …) is on screen.
- A site that swaps pages itself changes the URL first: wait up to 3 s (1 s for `#…`) until the text is no longer the old page's.
- The first read after a page opened (`fresh`) is repeated for up to 4 s while the page itself says almost nothing (< 250 characters without header and footer).
- Hidden spinners no longer hold a wait.

**Deploy order:** server first. An older server rejects the longer `main_text` with 422; an older extension works with the new server.

**Cost:** a question the site cannot answer now takes about 20 s and 15 calls instead of 2 calls (`books_missing_q`). The own 19-task set: 38/38, median 4.5 s.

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

## Benchmark after PR3 + PR5′ (2026-11-21, server `f31e59d`)

Same harness as the first run, with 19 tasks × 5 reps. The 5 new tasks are page questions (price, stock, UPC, birth date, who said a quote) plus one unanswerable question that must abstain. Raw results are in local `bench-results/ext-bench-2026-11-21-pr5/`.

**Totals:** 92/95 runs succeeded (97%, 95% CI 91–99%). The whole run cost **$0.047**: a median of $0.0004 and 4.0 s per run, with 189 LLM calls.

| task group | first run | this run |
|---|---|---|
| single actions | 45/45 | 55/55 (includes both next-page tasks) |
| "go to the next page" | 1/10 | **10/10**: the navigation-repeat guard stops after one click |
| page question | 0/5 | **25/25**, every answer cited, for example "22 copies are in stock [f6][s2][s4]" |
| unanswerable on the page | none | **5/5**: "I couldn't find that on this page." |
| password hand-off | 9/10 | 7/10 |

The three hand-off misses are open bugs.

- **`quotes_login_handoff`, 2/5.** The request was "Log me in with username demo and password demo123". The classifier returned "I didn't understand your request", so nothing was filled. This is safe, but it is the wrong reply: the agent should hand the password over to the user.
- **`internet_login_handoff`, 1/5.**
  - The agent filled only the username, then planned an L2 click on "Login" without handing off the password. The bench auto-confirmed that click.
  - Nothing typed a password, and the final URL stayed on `/login`. The security invariant held.
  - The final answer still claimed "You're logged in… filled in the username and password". The claim was false; this is a hallucination.
  - **Fixed (2026-11-21), three fixes:**
    - **R2b** (see [[wiki/concepts/dom-agent/level-rules]]): a submit of a form with a secret field is now a hand-off.
    - **Classifier fallback:** when the classifier returns outlier for a log-in/password/card request (EN or VI) on a page with a secret field, the server returns `refused / ui_sensitive_field`, so the panel hands off instead of saying "didn't understand" (`nodes/classify.py`).
    - **`ui_secret_rules()` prompt rule:** "fill only the non-secret fields" and "never claim an unseen log-in / payment". It is sent only with v2 snapshots, so the embedded v1 prompt stays byte-pinned.

## Benchmark after the log-in fix (2026-11-22, server `bc13f4d`)

Same 19 × 5 harness; the raw results are in local `bench-results/ext-bench-2026-11-21-r2b/`.

**Totals:** 94/95 (99%, CI 94–100%) for $0.047.
- Hand-off is now **10/10**, up from 7/10: `quotes_login_handoff` 5/5 and `internet_login_handoff` 5/5.
- Page answers 25/25, abstain 5/5, next-page 10/10.

**One new miss (open, looks flaky).** In 1 of 5 `internet_nav_multi` runs, the click on "Dropdown" was reported as "no visible change". The URL did change to `/dropdown`, so navigation was not detected. The repeat guard then stopped the loop before the select step. This task was 5/5 in both earlier runs. Suspect: `navigatedSince` polling missed a fast load. Watch it in the next run before changing anything.

Related: [[wiki/concepts/open-web-extension/accounts-and-quota]], [[wiki/concepts/dom-agent]], [[wiki/concepts/tool-chaining]].
