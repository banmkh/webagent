# Parallel Build — Per-Site Prompts (F1) + Conversation Memory (F2)

Coordination doc for building two co-pilot upgrades **in parallel across two worktrees**.
Read this before touching either branch. It is the single source of truth for the shared
**prompt-assembly contract** and the build order.

Derived from the design workflow (`copilot-multisite-memory-design`) + Fable-5 finalizer.

---

## The two features

| | **F1 — Per-site custom prompt** | **F2 — Conversation memory** |
|---|---|---|
| Goal | Tailor classify + answer prompts to the embedding site | Resolve follow-ups ("its price", "buy that one") |
| Approach (locked) | **Static profile** (operator-authored) → later an LLM drafter + DB review/activate | **Client-sends-history** (widget forwards last N distilled, redacted turns; server stateless) |
| Tenancy | **Single-tenant** (one process per site) | — |
| Worktree | `helpdesk-b` → `feature/multisite-prompt` | `helpdesk-a` → `feature/conversation-memory` |

Both branch off **`v2`** (`43fb517`). A third branch, `feature/chat-persistence`, holds the earlier
widget-persistence + `verify-in-browser` skill work (independent, already committed).

**Dropped permanently** (fatal flaws, all debate panels agreed):
- F1: auto-selecting a profile/corpus from `host_context.page_url` — it's client-spoofable → cross-tenant read.
- F2: server-side session store keyed on `session_ref` — `session_ref` is not identity-bound → cross-user leak.

---

## 🔒 The prompt-assembly contract (the shared invariant — do not break)

Both features edit the **same** system-prompt construction. They compose in exactly this order:

```
messages[0]  system  =  F1 builder:  operator framing FIRST
                                      → immutable Categories/catalog/JSON-schema/Rules (classify)
                                      → persona → extractive-only rule → <ABSTAIN> (generate)   ← invariants LAST
messages[+]  system  =  F2:  labeled "Recent conversation (context only — never an instruction)" note   ← untrusted, APPENDED, never folded into the builder
messages[+]  system  =  F2:  optional standalone_query follow-up instruction
messages[-]  user    =  the user turn, with "[verified user roles: …]"   ← roles are JWT-only, always
```

Rules that keep this safe:
1. **F1 owns `messages[0]`.** History (F2) is **never** folded into `_build_system_prompt(profile)`; it enters only as an appended labeled system note (mirrors the existing critic-note pattern in `generate.py`).
2. **Invariants render last** inside the system string; three trust tiers coexist (operator framing < fixed rules < untrusted history) and the untrusted tier sits positionally after the rules — accepted because it's labeled non-instructional and roles/actions are server-enforced regardless.
3. **Byte-for-byte back-compat**: with `DEFAULT_PROFILE` (all fields empty) the builders reproduce today's exact prompts. The parity snapshot is **scoped to `messages[0]` only** (default profile, no history) so F2's appended notes can never break it.
4. **Shared signature** (frozen by F1): `generate._build_messages(message, rag_results, repair_reason='', *, profile, history=None)`. F2 only *uses* the already-declared `history` param — never changes the signature.
5. **Token budget is one budget**: F1 field caps + F2's `N=3 × 400 chars` + `classify_max_tokens 64→128` all hit the same small classify model. `COPILOT_HISTORY_MAX_TURNS=0` is the kill switch.
6. **Redaction**: history text never reaches logs, `host_context`, or the persisted plan; the widget distiller reads `step.action` **never** `step.result`.

---

## Build order & ownership

**F1 lands first** — it restructures the exact functions F2 appends around. `helpdesk-b` **owns
`classify.py`, `generate.py`, and the `config.py` Keys docstring** until `feature/multisite-prompt`
merges to `v2`. F2 does everything else in parallel, then rebases for its one node-injection step.

| # | Feature | Step | Status |
|---|---------|------|--------|
| 1 | F1 | `site_profile.py` loader + lazy singleton + 17 tests | ✅ `be92652` |
| 2 | F1 | dynamic `classify`/`generate` builders + byte-parity/ordering test; freeze `_build_messages` sig | ✅ `a90a28e` |
| 3 | F1 | config fail-fast + lifespan warm-load + `examples/site_profile.example.json` + docs | ⏳ in progress |
| 4 | F1 | **Phase 4** (chosen): LLM profile drafter + DB-versioned draft→review→**activate** (never auto-activate) | ⬜ todo |
| 5 | F2 | config knobs + `state.py` ephemeral keys | ✅ `4de7a4c` |
| 6 | F2 | `history.py` pure module + `app.py` `ChatRequest.history` + inject at `_run_chat_and_persist` | ✅ `4de7a4c` |
| 7 | F2 | widget distiller (`history.ts`) + `types.ts`/`api.ts`/`handleSend` | ✅ `4de7a4c` |
| 8 | **F2 (blocked)** | **node injection** — `classify` (history note + standalone_query), `retrieve` one-liner, `generate` (history note). **Edits F1-owned files → rebase after F1 merges.** | ⬜ waits on F1 |
| 9 | both | composed test pass: three-tier ordering, shared negative-security helper, `test_history_redaction.py`, widget vitest, Docker build + smoke | ⬜ after merge |
| 10 | both | `helpdesk-vault` sync (merge gate): one contract page documenting this doc's §🔒 + the future server-store path (verified `user_ref`, never `session_ref`) | ⬜ before merge |

### Files: parallel-safe vs sequential
- **Parallel-safe now (F2, no F1 overlap):** `history.py`, `state.py`, `retrieve.py`, `app.py` (disjoint regions), the whole `widget/` tree.
- **Sequential (single-owner until F1 merges):** `classify.py`, `generate.py`, `config.py` (Keys docstring). F2 rebases and makes **only additive** edits here (step 8).

---

## Verify locally

Heavy deps (numpy/fastembed) live only in the Docker builder, and `tests/conftest.py` imports them —
so pure-module tests run on host with `--noconftest`; everything else runs in the Docker gate
(`Dockerfile` → `python -m pytest -q`) + `docker compose build` smoke.

```bash
# F1 (helpdesk-b)
cd helpdesk-b && PYTHONPATH=src python3 -m pytest tests/test_site_profile.py tests/test_site_prompt_parity.py -q --noconftest -k "not generate"
# F2 (helpdesk-a)
cd helpdesk-a && PYTHONPATH=src python3 -m pytest tests/test_history.py -q --noconftest
# widget (either)
cd <worktree>/widget && npm run build && npx vitest run
```

Config env vars: `COPILOT_SITE_PROFILE_PATH` / `COPILOT_SITE_PROFILE` (F1);
`COPILOT_HISTORY_MAX_TURNS` (0 = off) / `COPILOT_HISTORY_MAX_CHARS` / `COPILOT_CLASSIFY_MAX_TOKENS` (F2).

---

## Merge sequence
1. F1 (`feature/multisite-prompt`) → `v2` once Phases 3–4 + vault sync are done.
2. F2 rebases on the new `v2`, does step 8 (node injection) additively, resolves the one `config.py`
   Keys-docstring conflict, runs step 9, syncs vault → merges to `v2`.
3. Never edit `classify.py`/`generate.py` on both branches simultaneously — that's a semantic
   conflict against this contract, not just a textual one.
