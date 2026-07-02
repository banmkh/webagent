# Plan: Preact-compat bundle shrink + safe markdown/citation rendering (feature/sess-a2)

Status: approved (PLAN gate) — see `## Completion checklist`

## Approach
Two independent, sequenced changes inside `widget/**`. (1) Alias React→preact/compat in both
vite configs + tsconfig (build-only swap, zero source edits) and prove the 50 tests stay green.
(2) Add a token-walking markdown renderer (`marked` lexer → JSX elements, no HTML parsing) and
de-dupe citations. Reuses existing patterns (@vitejs/plugin-react stays, safeHref reused); zero
raw-HTML surface.

## Target files (widget/)
- `package.json` — deps: drop react/react-dom, add preact + marked; devDeps: drop @types/react*
  (preact/compat supplies JSX types via alias — restore if tsc needs them); keep RTL/plugin-react/vitest.
- `vite.config.ts` — add resolve.alias (test block inherits it). `vite.config.auto.ts` — same alias.
- `tsconfig.json` — compilerOptions.paths mirroring the alias. tsconfig.node.json untouched.
- `src/url.ts` (new) — safeHref moved verbatim from messages.tsx.
- `src/markdown.tsx` (new) — Markdown({text}) token→element renderer.
- `src/messages.tsx` (edit) — import safeHref from ./url; render answer via <Markdown>; de-dupe citations by source.
- `README.md` (edit) — note Preact + markdown; before/after size.
- Tests: new __tests__/markdown.test.tsx; edit __tests__/messages.test.tsx (safeHref import→../url; answer assertion; dedupe case).
- Untouched: embed.ts (mountCopilot gets a plain <div> inside the shadow root — no createRoot cast), auto.ts, auto-core.ts, CopilotWidget.tsx, host-context.ts, api.ts, types.ts.

## Alias (both vite configs, array form for order)
[{find:'react-dom/client',replacement:'preact/compat/client'},
 {find:'react-dom/test-utils',replacement:'preact/test-utils'},
 {find:'react-dom',replacement:'preact/compat'},
 {find:'react/jsx-runtime',replacement:'preact/jsx-runtime'},
 {find:'react/jsx-dev-runtime',replacement:'preact/jsx-runtime'},
 {find:'react',replacement:'preact/compat'}]
tsconfig paths mirror (react-dom/client before react-dom; react/jsx-runtime before react).

## src/markdown.tsx
`import { lexer } from 'marked'` (fallback marked.lexer). Markdown({text}): empty → <p pre-wrap>{text}</p>;
else renderTokens(lexer(text)). All user strings in JSX text position ({…}) → auto-escaped (Preact).
Block: heading→h{1-6}+inline; paragraph→<p>+inline; list→<ol>/<ul> of <li>+renderTokens; code→<pre><code>{text}</code></pre>;
space→null; html→<span pre-wrap>{raw}</span> (escaped, never parsed).
Inline: strong→<strong>, em→<em>, codespan→<code>{text}</code>, text→tokens?inline:text, link→
h=safeHref(href); h?<a href target=_blank rel="noopener noreferrer">{kids}</a>:<span>{kids}</span>.
Unknown token → <span pre-wrap>{raw}</span>. NO <img>. NO dangerouslySetInnerHTML.

## messages.tsx
Answered: <Markdown text={result.answer}/> replaces pre-wrap <p>. Citations: Map<string,Citation>
first-occurrence-wins by source (citations without source kept), map through UNCHANGED CitationLink.

## Sequenced steps
1. Preact swap: package.json + both vite configs + tsconfig paths; npm i; build+test green (50). Report
   `ls -la dist/copilot-embed.iife.js` + `gzip -9 -c dist/copilot-embed.iife.js | wc -c`.
2. Create src/url.ts; repoint messages.tsx + test import.
3. src/markdown.tsx; wire into Answered; dedupe citations; markdown tests + messages test updates; re-measure iife.

## Test strategy (vitest jsdom + RTL via alias)
- Preact regression: 50 existing green under alias (auto.test.ts act from preact/compat; RTL via alias).
- messages.test.tsx: safeHref import ../url; answer assertion via <Markdown>; dup-source→one <li>.
- markdown.test.tsx: **b**/[x](https://y)/list/heading/`code` → real elements not literal; javascript: link →
  plain text span no anchor; raw <img onerror>/<script> in answer → literal escaped text, no element/handler;
  inline code with <b>/& → escaped text.
- Static guard: test asserting grep -R "dangerouslySetInnerHTML|innerHTML" src returns nothing.

## Risks
- `import type {JSX} from 'react'` under alias → tsconfig paths cover; if tsc errors, restore @types/react (runtime unaffected).
- preact/compat edges (act, jsx-dev-runtime, RTL) → 50-test gate on step 1.
- **marked size vs ~100KB target (genuine)**: measure iife raw+gzip after step 3; if raw clears ~100KB, flag and
  fall back to hand-rolled subset parser behind the same Markdown/token contract. Do NOT silently ship over target.
- Named lexer export → fallback marked.lexer.

## Rollback
Each change its own commit. Revert markdown commit → drop markdown/citations (Preact stays). Revert Preact
commit (restore react deps + remove alias/paths) → drop Preact independently.

## Completion checklist
- [x] Preact aliased in both vite configs; tests green; iife 593.97→70.21 kB raw (180.10→23.69 kB gzip).
      Deviations (accepted, per plan risk notes): @types/react kept instead of tsconfig paths;
      @testing-library/preact instead of RTL-via-alias; `vite/client` added to tsconfig types.
- [x] safeHref moved to src/url.ts (behavior identical)
- [x] Markdown renderer (marked tokens→elements, no HTML parse, links via safeHref, no <img>)
- [x] Citations de-duped by source
- [x] New markdown tests + security tests + no-dangerouslySetInnerHTML guard green (63 tests total)
- [x] Reviews: docs/plans/sess-a2-preact-markdown-reviews/ — code_review.md PASS, security_review.md PASS
      (LOW notes only)
