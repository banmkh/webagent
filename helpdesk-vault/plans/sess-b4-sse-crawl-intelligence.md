---
slug: sess-b4-sse-crawl-intelligence
branch: feature/sess-b4
status: shipped
---

# Plan — SSE endpoint + crawl intelligence + observability fixes (round 4)

Implementation record for TASK B4 (worktree B, `feature/sess-b4`, branched from `main`).
Backend only — `src/copilot/**`, `tests/**`, `db/**`, `docker-compose.yml`, `pyproject.toml`,
`docs/`. Never `widget/**`; `docs/contracts/**` is read-only (contract changes go through the
manager). No new runtime dependencies (stdlib + existing extras only).

## Work items

1. **SSE streaming — `POST /v1/chat/stream`** (`app.py`). Implements `docs/contracts/streaming-v1.md`:
   `token` deltas on the L1 question path, then exactly one terminal, AUTHORITATIVE `result` (same
   shape as `/v1/chat`, incl. `plan.plan_id` for L2/L3), or a terminal `error`. Same
   `verify_service_token` auth + request model. Action/other intents emit no tokens.
2. **Crawl intelligence** — three DROP-ONLY, deterministic, offline gates (zero LLM calls in the
   crawl path):
   - **2a** `DEFAULT_EXCLUDE_PATHS` lexicon + `use_default_scopes` in `crawl/urlfilter.py`
     (reason `"default scope"`).
   - **2b** Post-fetch quality gate in `crawl/extract.py` — main-content extraction
     (`<main>`/`<article>`/`role=main`) + thin-content / anchor-ratio drop (reason `"quality gate: …"`).
   - **2c** Embedding-centroid `KnowledgeClassifier` in new `crawl/knowledge_score.py`
     (reason `"low knowledge score …"`).
   - **2d** `force` flag bypassing the content-hash short-circuit.
3. **Observability** — `classify`/`generate`/`evaluate` nodes log the exception TYPE on their
   silent fallbacks (never the message; it may embed prompt/key fragments).
4. **Chunker max-size split** — `MAX_CHUNK_CHARS`/`MIN_TAIL_CHARS` in `knowledge/chunker.py`.
5. **Crawled-corpus citation URLs** — `Chunk.url` field; `PgKnowledgeIndex` joins `document.url`;
   `retrieve_node` prefers a chunk-provided url over the `KB_SOURCE_BASE_URL` derivation.
6. **STRETCH** — one-level `<sitemapindex>` recursion in `discovery.py`, same-domain, fetch-capped.

## Design decisions (locked)

1. **v1 streaming = chunk the final answer.** The contract explicitly permits chunking for v1, and
   the LLM client is non-streaming while the critic loop must complete before the answer is
   authoritative. So the graph runs to completion (identical to `/v1/chat`) and the final answer is
   split into whitespace-preserving word-group deltas that re-concatenate exactly. `result` is the
   post-critic outcome; tokens and result always agree here (contract-valid — the client treats
   `result` as truth regardless). True per-token streaming is a later slice.

2. **One shared chat core.** `_run_chat_and_persist(req, request, cid)` runs the graph and persists
   the L2/L3 plan; both `/v1/chat` and `/v1/chat/stream` call it, so the `result` payload is
   byte-for-byte identical. It raises `_ChatError(code, message)`; the plain endpoint maps that to a
   JSON 500, the stream to an `error` event. Auth runs in the dependency BEFORE the stream opens, so
   a 401 is a plain JSON response, never a half-open stream.

3. **Gates are injectable seams with production defaults.** `crawl_site` gained
   `use_default_scopes` / `quality_gate` (default True) and `knowledge_gate` (default False — it
   costs one embed/probe and needs a real embedder; the app enables it from `CRAWL_KNOWLEDGE_GATE`).
   Off ≡ Layer-1 verdict, which trivially satisfies "only narrows". This mirrors the existing
   fetch/sink/embedder DI seams and keeps the offline fixture tests calling `crawl_site` unchanged
   except where they opt a gate in.

4. **Fail-neutral everywhere.** Every gate call is wrapped: a per-page exception keeps the page
   (Layer-1 verdict); a `KnowledgeClassifier` construction failure disables the gate for the whole
   crawl. Never "drop everything". Every drop is recorded through the existing
   `result.filtered`/`urls_filtered` plumbing the dashboard already renders.

5. **Knowledge gate is pure-python, zero-cost.** `KnowledgeClassifier` embeds 8 keep/drop prototype
   sentences ONCE (reusing the crawl embedder), mean-pools two centroids, and scores each page with
   one probe embed: `cos(probe, keep) − cos(probe, drop)`. Drops only when `score < −margin`
   (borderline pages kept). Cosine/mean-pool are hand-rolled (no numpy dependency added).

6. **Quality gate defaults on; toy fixtures made realistic.** Because the post-fetch gate is
   always-on in production, the two pre-existing crawl e2e fixtures (whose ~40-char bodies would trip
   the thin-content floor) were lengthened to realistic prose. `MIN_CONTENT_CHARS=200`,
   `MAX_ANCHOR_RATIO=0.6` — module constants with rationale.

7. **Citation url via query-time join, no schema change.** `document.url` already exists;
   `PgKnowledgeIndex` always JOINs `document` and carries the url on `Chunk.url` (default `""`).
   The in-memory/file corpus leaves it `""` and falls back to the base-url derivation. No migration.

8. **Sitemap-index recursion is bounded.** `discover_urls` follows a `<sitemapindex>` exactly one
   level, same-domain only, capped at `MAX_SITEMAP_FETCHES=10`, so a hostile/nested sitemap cannot
   cause unbounded or cross-domain fetching. A depth-1 doc that is itself an index has its `<loc>`s
   added as pages (fetched, then skipped as non-HTML) — the one-level cap.

## Non-negotiables preserved
Confirm-path invariants (level non-downgrade, IDOR arg rejection, fresh-context re-derive, single-use
claim, L3 lock) live in `actions.py`/`guardrails.py`/`graph.run_confirm`, none of which this slice
touches. SSRF/same-domain/robots Layer-1 stays fail-closed; no gate re-admits a dropped URL. The SSE
endpoint reuses the same auth gate as `/v1/chat`. No LLM call anywhere in the crawl path.

## Acceptance
- `python -m pytest` green offline (232 passed + 6 Pg-skipped); 238 passed against live pgvector.
- `docker compose build` green — builder-stage pytest = CI (232 passed, 6 skipped in-image).
- No new required dependencies. `docs/contracts/streaming-v1.md` implemented, not modified.
- Reviews (`docs/plans/sess-b4-reviews/`): security PASS; code + design review findings
  (1 HIGH each) resolved or raised to manager — see each report's Resolution section.

## Contract question raised to manager
`streaming-v1.md` server rule 1 says "stream tokens as they arrive from the LLM"; this v1 ships
chunk-the-final-answer (TASK.md item 1 sanctions it — the LLM client is non-streaming and the critic
must finish first). Client-observable behavior is compliant. The contract text should be amended on
`main` to describe the v1 chunking strategy; not edited here (pinned/manager-owned).
