# Code Review

## Status
FAIL (one HIGH-severity correctness bug undermines the primary purpose of item 2b;
recommend fixing before EVALUATE even though it is not a hard-invariant violation)

## Findings

- **HIGH** `src/copilot/crawl/crawler.py:178` (`passes_quality_gate(res.text, text)`) and
  `src/copilot/crawl/extract.py:104` — the post-fetch quality gate computes
  `anchor_text_ratio` over the **whole raw page HTML** (`res.text`/`html`), not the
  main-extracted region used to build `text`. On any page that uses semantic
  `<main>`/`<article>` markup with a normal sitewide nav/sidebar/footer (the exact
  case `extract_main_html`/`main_only=True` was built to handle), the ratio is
  dominated by chrome links outside `<main>` even though the `<main>` content itself
  has zero/low link density. Reproduced: a 701-char pure-prose `<main>` body with a
  60-link `<nav>` outside it is dropped as `"navigation shell (link ratio 0.66)"`
  even though `anchor_text_ratio(extract_main_html(html))` is `0.0`. This defeats
  gate 2b's purpose for the most common real-world layout and will over-drop
  legitimate documentation pages. Fix: compute the ratio on the same main-extracted
  fragment used for `text` (e.g. `passes_quality_gate` should receive/derive the
  main-only HTML, not the raw page), or pass `extract_main_html(html) or html` in.

- **MEDIUM** `src/copilot/knowledge/chunker.py:35-60` (`_split_body`) — the paragraph
  packer only inserts a split point *between* paragraphs; a single paragraph (no
  blank-line break) larger than `MAX_CHUNK_CHARS` is emitted whole and exceeds the
  cap. Reproduced: a 3499-char single-paragraph section produces one 3499-char
  chunk (`len(c.text) <= MAX_CHUNK_CHARS` is false). The module docstring/PR intent
  ("a section larger than MAX_CHUNK_CHARS is split further... keeps a chunk within
  a couple hundred tokens") is not actually guaranteed. Consider a hard fallback
  split (e.g. on sentence or fixed-width boundaries) when a single paragraph alone
  exceeds the cap.

- **LOW** `src/copilot/app.py:157-168` (`_token_pieces`) — `re.findall(r"\S+\s*", text)`
  drops any whitespace that precedes the first non-space character, so a `text`
  with leading whitespace would NOT reconstruct verbatim via `"".join(pieces)`.
  Currently unreachable because `generate_node` always does `answer = raw.strip()`
  before this is called, but the function's docstring promises verbatim
  reconstruction unconditionally — worth a comment or an explicit strip/guard so a
  future caller doesn't rediscover this the hard way.

- **LOW** `src/copilot/crawl/discovery.py:16` (`MAX_SITEMAP_FETCHES`) /
  sitemap-index recursion — this is a feature (item "6", per the new tests' own
  section header) not listed among the 5 items in this round's scope description.
  It's well-isolated, same-domain gated, and tested, but flag for plan-adherence
  sign-off since it wasn't itemized.

- **LOW** `src/copilot/app.py:205-214` (`event_stream`) — only the initial
  `await _run_chat_and_persist(...)` call is guarded by try/except; the subsequent
  `_token_pieces` loop and final `yield _sse("result", result.to_dict())` are not.
  In the current code paths these are deterministic and effectively can't raise
  (chat/stream never carries `ExecutionResult`, since `run_chat` only builds plans),
  so this is defense-in-depth rather than a live bug — but the contract's "never
  leave a stream open without a terminal event" rule (server rule 3) is only
  partially enforced structurally. Consider wrapping the whole generator body.

## Passing
- `_run_chat_and_persist` cleanly de-duplicates the `/v1/chat` and `/v1/chat/stream`
  logic; `test_stream_result_matches_plain_chat` proves byte-for-byte parity with
  `/v1/chat`, matching the pinned contract.
- Auth (`Depends(verify_service_token)`) runs identically on both endpoints and
  correctly short-circuits before the stream opens (`test_stream_401_without_token`).
- Crawl gates correctly fail NEUTRAL on both construction and per-page exceptions
  (`test_crawl_knowledge_gate_construction_error_disables_gate`,
  `test_crawl_knowledge_gate_scoring_error_fails_neutral`), and every drop path
  increments `urls_filtered`/`filtered` via the shared `drop()` helper — no gate
  can silently vanish a page from accounting.
- `force` correctly bypasses only the content-hash short-circuit
  (`crawler.py:207`), leaving the gates and hash computation untouched.
- `KnowledgeClassifier` makes zero network/LLM calls (pure embedder + cosine),
  matches the "ZERO LLM calls in the crawl path" invariant.
- `document.url` JOIN in `pg_index.py` is safe (chunk.document_id is `NOT NULL
  REFERENCES document(id)`), so switching from a conditional to an unconditional
  JOIN cannot silently drop rows.
- Observability logging in `classify.py`/`generate.py`/`evaluate.py` logs
  `type(exc).__name__` only, verified never to leak the exception message
  (`tests/test_node_observability.py` asserts a secret-bearing message is absent).
- `DEFAULT_EXCLUDE_PATHS` / `use_default_scopes` and the quality/knowledge gates are
  all provably drop-only (tests confirm `use_default_scopes=False` /
  `quality_gate=False` / `knowledge_gate=False` restore full admission — no gate can
  re-admit a Layer-1 drop).

## Notes for follow-up
- Once the HIGH finding is fixed, re-run `test_crawl_quality_gate_drops_nav_shell`
  plus a new case with a real `<main>` + heavy sitewide nav to lock in the fix.
- Consider asserting `Chunk.url` propagation end-to-end for the crawler's own
  `sink.replace_document` path (currently only exercised via `PgKnowledgeIndex`
  retrieval and the ingest test, not a crawl-then-retrieve round trip).

---
## Resolution (author, post-review)
- **HIGH (quality-gate anchor ratio over whole page)** — FIXED. `crawl_site` now
  isolates `main_html = extract_main_html(res.text) or res.text` once and passes it
  to BOTH `html_to_text(..., main_only=False)` and `passes_quality_gate(main_html, text)`,
  so text and anchor ratio measure the same region. Regression test added:
  `tests/test_crawl_gates.py::test_crawl_quality_gate_keeps_article_despite_sitewide_nav`
  (clean `<main>` article + 40-link sitewide `<nav>` → kept, urls_filtered == 0).
- **MEDIUM (single over-cap paragraph emitted whole)** — FIXED. `chunker._split_body`
  now sub-splits any paragraph exceeding the cap on whitespace via `_wrap_oversized`
  (hard-slices a pathological over-cap token). Test added:
  `test_chunk_markdown_splits_single_oversized_paragraph`.
- **LOW (_token_pieces leading whitespace)** — FIXED. Regex changed to `\s*\S+\s*`
  so reconstruction is verbatim for any input. Test: `test_token_pieces_reconstruct_verbatim`.
- **LOW (partial SSE error guard)** — FIXED. The whole `event_stream` body is now
  wrapped, so server rule 3 (always a terminal event) holds structurally.
- **LOW (sitemap-index recursion not itemized)** — NOT A DEVIATION: it is TASK.md
  item 6 ("STRETCH: nested sitemap-index recursion"), in scope. Same-domain + fetch-capped.
- **Follow-up (Chunk.url crawl→retrieve round trip)** — url propagation for crawled
  content is via the `document.url` JOIN in `PgKnowledgeIndex`, covered by
  `test_pg_integration.py::test_vector_search_surfaces_document_url`.
