# Security Review

## Status
PASS

## Findings
None at MEDIUM or above.

- **LOW** `widget/src/markdown.tsx:11-17,44-49,54-55` — `marked`'s lexer-produced tokenizer uses regex-based scanning (`lexer.ts`/`Tokenizer.ts` internals); pathological input (e.g. deeply nested emphasis/backtick runs) could in principle trigger slow regex backtracking or renderer recursion depth (`renderTokens`/`renderToken` mutual recursion over `token.tokens`), hanging or crashing the widget's own tab on an adversarial/prompt-injected LLM answer. This is a client-side DoS confined to the widget's iframe/shadow tree, not a cross-origin or host-page compromise. No action required to pass this gate; if answer length is unbounded end-to-end, consider a sane max-length truncation before calling `lexer()` as defense-in-depth.
- **LOW** `widget/src/url.ts:1-11` — `safeHref` allows any `http:`/`https:` URL including ones pointing at internal/link-local hosts; clicking opens `target="_blank" rel="noopener noreferrer"` (no `opener` leak, no `javascript:`/`data:` bypass — verified `new URL` protocol normalization strips tabs/newlines and lowercases scheme, so `java\tscript:` style bypasses are not possible). This is standard, low-risk "open a link" behavior gated behind an explicit user click, not auto-navigation/SSRF.

## Passing
- `marked` used strictly via `lexer()` — `marked.parse()`/HTML string generation is never invoked, so marked's own HTML-serialization/XSS surface (relevant to past marked CVEs) is not exercised at all.
- Every token type is either explicitly whitelisted into a fixed JSX element (`heading` clamped to `h1`-`h6`, `paragraph`, `list`/`ol`/`ul`, `code`, `strong`, `em`, `codespan`, `text`, `link`, `image`) or falls through to `renderRaw`, which renders `token.raw` as a JSX **text** child — never parsed as markup, confirmed for both block-level (`<script>`) and inline (`<b onclick=...>`) raw HTML tokens by `markdown.test.tsx`.
- All model/backend-controlled strings (`token.text`, citation `title`/`source`/`url` labels) sit in JSX text position; Preact (via `preact/compat`) auto-escapes text children identically to React — confirmed by the codespan/raw-HTML tests passing after the Preact swap.
- `safeHref` (both `link` and `image`/citation paths, single implementation in `url.ts`, now shared instead of duplicated) allowlists only `http:`/`https:`; `javascript:`, `data:`, and unparsable URLs are rejected and degrade to plain text/span, covered by dedicated tests.
- No `<img>` rendering path exists at all (image tokens render alt text only) — eliminates `onerror`/`src`-based XSS vector entirely.
- No attribute-position interpolation of untrusted strings anywhere (no `title=`, no `style=` built from token content, no dynamic tag names besides the clamped `h1`-`h6`).
- Static-guard test (`markdown.test.tsx:96-106`) greps all non-test `src/**/*.{ts,tsx}` for `dangerouslySetInnerHTML`/`innerHTML` at build/test time — corroborated independently by a manual grep across `widget/src` finding zero occurrences outside test files.
- Citation de-dupe (`messages.tsx`) is a pure client-side display grouping by `source`; introduces no new trust boundary or injection surface.
- `vite.config.ts`/`vite.config.auto.ts` React→Preact aliasing is dev/build-only tooling; verified it doesn't change the escaping model (Preact text children are always `createTextNode`, never parsed).

## Out of scope / assumptions
- Did not audit `marked@18.0.5`/`preact@10.29.3` transitive dependency trees for supply-chain provenance beyond version pin sanity (both are widely-used, actively maintained packages; no `npm audit` run in this sandbox — recommend running it in CI).
- Did not re-review backend-side prompt-injection/answer-generation controls (`src/copilot/**`) — out of the stated `widget/**` scope for this diff.
- Assumed `Citation.url`/`title`/`source` originate from the same trust boundary as `answer` (backend-controlled, potentially attacker-influenced via RAG content) and are handled identically — confirmed `CitationLink` also uses `safeHref` and JSX text position for the label.
