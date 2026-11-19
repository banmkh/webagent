# Explore summary: open-web-extension (wiki-explorer, 2026-10-29, base d529c46)

**Scope:** read the plan, the wiki index, and the backend and widget code. Not opened: `dom-agent/level-rules.md`, `guardrails.md`, `tool-chaining.md`. The architect should read those.

## 1. Seams for each decision

### D1: personal token → `user_ref`
- **Today:** no hook. `verify_service_token` (app.py:64) is one shared bearer. `verify_admin_token` (:83) checks the same token with a constant-time compare.
- **Where identity is set:** `_chat_and_persist` (app.py:551-590).
  - Dispatch mode: `verify_user_token` (auth.py:31) sets identity, and the result overrides `hc["user_ref"]`.
  - host_delegated mode: `host_context.user_ref` is trusted verbatim, behind the service token (config.py:192).
- **`session_ref`:** client-supplied, and it owns the plans (`store.get_plan(plan_id, session_ref)`, app.py:492). In extension mode it must come from the token.
- **Repeated auth blocks:** `/v1/confirm` and `/v1/revise` copy the same auth logic (app.py:776-870). A new auth mode has to be applied in all three places.

### D2: origin policy
- **Seam:** `origin_allowed(origin, cfg)` (ui_agent.py:66). Only `parse_snapshot` (:178) calls it, and it takes the config only. Its signature must grow to take a per-request policy.
- **Confirm path:** never calls `origin_allowed`. The frozen spec carries `origin`, and `action_from_ui_snapshot` (:674) re-derives levels only. If the denylist changes between chat and confirm, nothing catches it. The seam must be added there too.
- **Config conflict:** `validate_config` (config.py:204) requires `COPILOT_SITE_ORIGIN` in production whenever the UI agent is on. Extension mode needs an explicit carve-out.

### D3: cross-origin hop
- **Current rule:** R3 (ui_agent.py:412-418) refuses any off-origin `href`, `target_blank` or form action with `ui_cross_origin`.
- **What changes:** pause-and-ask needs a new outcome that is not a refusal. It is client-side only; the server never plans across origins.
- **Loop state:** `UiLoopContext.registry` (widget/src/ui-agent.ts:15) holds `Map<ref, WeakRef<Element>>`. That can be neither serialized nor kept across a navigation. A loop in the service worker can carry only `message`, `history`, `toolResults` and `step`, and each page must re-snapshot and rebuild the registry.

### D4: Page Model v2
- **Model:** `DomSnapshotModel` (ui_agent.py:116) uses `extra="ignore"`, so v2 fields are silently dropped until they are added to the model. It has no version field.
- **Parsing:** `parse_snapshot` (:168-232) whitelists fields.
- **Rendering:** `render_snapshot_note` (:748) is the only renderer. It caps output at 16 000 chars and wraps it in a nonce fence.
- **Total cap:** the model validator caps the whole snapshot at 64 000 chars (:134).

### D5: page-grounded Q&A
- **Routing:** `classify_node` (nodes/classify.py:265-275) decides the category. Questions go through `_after_classify` → retrieve (graph.py:73-79).
- **Prompt:** a request that carries a snapshot gets the 512-token UI prompt plus `ui_rules_block`.
- **Gap:** there is no page-Q&A category.

## 2. Shared widget modules in an MV3 context

### `dom-snapshot.ts`
- Exports `takeSnapshot(doc, opts)`, `describe`, `normalizeLabel`, `detectSensitive` and `preimage`. It has no imports.
- Reads `doc.defaultView.location` (:246, :271).
- Uses `querySelectorAll` and `closest`, so it sees **no shadow DOM and no iframes**.
- Hidden elements are detected through computed style.
- Limits: 400 elements, 48 000 chars.

### `dom-actions.ts`
- `executeUiStep(tool, args, registry, {doc, win, expectedOrigin, frozen})` takes `doc` and `win` as arguments, so it works in a content script.
- `setNativeValue` uses `win.HTMLInputElement.prototype`. In the content script's isolated world that is a separate prototype copy. **Verify that React-controlled inputs still receive the value.**
- `settle` is a fixed `setTimeout`. There is no navigation handling, no MutationObserver and no "no-effect" detection.

### `ui-agent.ts`
- Defaults to the global `document` and `window` (:75-76), and excludes `#copilot-host-root`.
- `UiChatClient` is injectable, so a proxy over `chrome.runtime.sendMessage` can replace it.
- `drive()` reads `win.location.pathname` after each step. After a click that navigates, this runs against a page that is unloading.
- `runUiLoop` / `resumeAfterConfirm` assume one page lifetime.

### `api.ts`
- `fetch`, `ReadableStream` and `TextDecoder` all exist in a service worker.
- It sends `Bearer ${serviceToken}`. Reusing that slot for a personal token would conflate the two token types.

### Build
- `widget/vite.config.ts` has a single lib entry plus the react→preact alias.
- `tsconfig.json` sets `include: ["src"]`.
- `extension/` needs its own tsconfig with `@types/chrome`, and relative imports from outside `src` must pass `tsc`.

## 3. A page source for D5 without touching the admin KB

- **Inputs are plain data:** `retrieve_node` (retrieve.py:16) calls the global `get_knowledge_index().retrieve(query)`. `generate_node` (generate.py:81) builds `[title]\ntext` chunks from `rag_results` and uses an `<ABSTAIN>` sentinel. Both read plain dicts (`rag_results`, `citations`), so a branch can supply them for one request.
- **Where to build it:** a request-only `state["page_source"]` can be built in `_chat_and_persist`, next to `state["dom_snapshot"]` (app.py:627).
- **Scores matter:** `_after_generate` (graph.py:89-96) skips the critic when the top score is at least `eval_strong_score`. A page source has to set its score on purpose.
- **Critic:** `evaluate_node` (evaluate.py:56) fails open and allows up to `eval_max_attempts` regenerations.
- **Citations:** shaped `{source,title,url}`. Citing a section of the page needs section ids in v2.
- **Injection:** page text is untrusted CONTEXT. The generate prompt has no catalog or tools, so it cannot call anything.
- **Framing:** generate.py:33 says "knowledge base". It needs a page-aware variant.

## 4. Personal-token auth

- **Dependency:** replace `Depends(verify_service_token)` on `/v1/chat`, `/v1/chat/stream`, `/v1/confirm` and `/v1/revise` with a dependency that returns a resolved Principal. The bearer is one of:
  - the service token (existing trust);
  - a personal token (hash lookup → user);
  - none.
- **Extension mode is explicit:** it IGNORES `host_context.user_ref`, `session_ref` and `roles` from the request body and takes them from the token record. This mirrors how a verified JWT overrides `hc["user_ref"]` (app.py:577-578).
- **Rules:**
  - personal tokens are never accepted by `verify_admin_token`;
  - the service token is not accepted on the extension path;
  - only the hash is stored, compared in constant time, and never logged.
- **CORS:** a service worker with `host_permissions` is not subject to CORS. A fetch from a side-panel page needs `chrome-extension://<id>` in `COPILOT_CORS_ORIGINS`.
- **Gap:** there is no endpoint to mint tokens and no token store. Check store.py and db.py.

## 5. Risks

- The registry cannot be serialized, so the D3 loop needs a redesign, not a wrapper.
- Refs `e1..eN` are assigned per snapshot. Frames and shadow DOM need a ref scheme, and `REF_RE` (`^e[1-9][0-9]{0,3}$`) restricts the format.
- The `_last_ui_step` repeat guard (app.py:484) depends on plans being owned by `session_ref`. A navigated page must keep the same session.
- `wiki/concepts/dom-agent.md:60` lists "Full-document navigation ends the loop" as a residual risk. D3 changes that.
- Content scripts cannot see the page's JS world. The `click()` from the isolated world needs checking, and so does CAPTCHA/challenge-page detection.
- The confirm card has to render in the side panel. The `host-root` exclusion no longer applies, and a process boundary replaces the shadow-root risk.
- `CLAUDE.md` §4–§5 lists DOM grounding as deferred. Un-deferring it requires a doc and wiki update in the same PR.

## 6. Test infrastructure

- **pytest** (`tests/conftest.py`): `FakeEmbedder` and the `kb_config` / `kb_index` fixtures.
- **pytest** (`tests/test_ui_chat.py`): the `ui_env` autouse fixture, a `client` (TestClient), helpers `chat`, `confirm`, `el`, `shop_snapshot`, `llm_action` and `widget_result`, and the LLM mocked with `unittest.mock`.
- **Shared fixture:** `tests/fixtures/ui_label_normalization.json`.
- **vitest:** jsdom with globals. jsdom has no layout and no `chrome.*`, so the extension needs a `chrome` stub and its own vitest config.
- **No Playwright:** real sites are checked manually with an unpacked load.
