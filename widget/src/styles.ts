// The widget's visual skin. Three themes the user picks between (persisted in a cookie,
// default Slate — see theme.ts). Structure is shared; only the token block changes per
// `data-cp-theme`. Rendered as a <style> inside the widget root so it travels into the
// shadow DOM (and jsdom tests) with no network request. Everything scoped under `.cp-root`.
//
//  slate  — warm paper, near-black ink, amber+mono labels (default; has a dark variant)
//  aurora — clean SaaS light, cyan accent
//  arcade — dark glass, neon-cyan accent (committed dark)
//
// The host's `data-accent` still tunes the action color via --copilot-accent.

export const WIDGET_CSS = `
.cp-root {
  --cp-mono: ui-monospace, "SF Mono", "Cascadia Code", Menlo, monospace;
  --cp-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --cp-good: #5b8c6e; --cp-bad: #a23b3b; --cp-card-border-style: solid;
  --cp-scale: 1; /* chat-window size lever (see size.ts); scales the panel box + base font together */
}

/* ── SIZE (Small / Medium / Large) — one factor grows the window and its font in lockstep.
   The panel's base font-size is calc(13.5px * scale); all inner text is set in em units, so
   it follows the window automatically. ── */
.cp-root[data-cp-size="sm"] { --cp-scale: .9; }
.cp-root[data-cp-size="md"] { --cp-scale: 1; }
.cp-root[data-cp-size="lg"] { --cp-scale: 1.16; }

/* ── SLATE (default) — warm paper ── */
.cp-root, .cp-root[data-cp-theme="slate"] {
  --cp-paper: #fbfaf7; --cp-paper-2: #f1ede4; --cp-ink: #22252b; --cp-ink-soft: #5c5545;
  --cp-ink-faint: #8a8071; --cp-hair: #e7e2d7; --cp-accent: #20242c; --cp-accent-ink: #f4f1ea;
  --cp-chip: #8a5a2b; --cp-chip-soft: #efe0c4; --cp-card-border-style: dashed;
  --cp-shadow: 0 22px 55px -18px rgba(60,50,35,.42);
}
@media (prefers-color-scheme: dark) {
  .cp-root, .cp-root[data-cp-theme="slate"] {
    --cp-paper: #201f1c; --cp-paper-2: #2a2824; --cp-ink: #f1ede4; --cp-ink-soft: #c3bbab;
    --cp-ink-faint: #948b78; --cp-hair: #3a362f; --cp-accent: #f1ede4; --cp-accent-ink: #201f1c;
    --cp-chip: #d9a35e; --cp-chip-soft: #4a3a22;
  }
}

/* ── AURORA — clean SaaS light ── */
.cp-root[data-cp-theme="aurora"] {
  --cp-paper: #ffffff; --cp-paper-2: #f1f5f9; --cp-ink: #0f172a; --cp-ink-soft: #475569;
  --cp-ink-faint: #94a3b8; --cp-hair: #e6e9f0; --cp-accent: #0e7490; --cp-accent-ink: #ffffff;
  --cp-chip: #0e7490; --cp-chip-soft: #ecfeff; --cp-card-border-style: solid;
  --cp-shadow: 0 24px 60px -18px rgba(15,40,60,.4);
}

/* ── ARCADE — dark glass, neon ── */
.cp-root[data-cp-theme="arcade"] {
  --cp-paper: #11151c; --cp-paper-2: #1b2029; --cp-ink: #eef4ff; --cp-ink-soft: #b8c4da;
  --cp-ink-faint: #7c8bab; --cp-hair: #2a323f; --cp-accent: #22d3ee; --cp-accent-ink: #06121a;
  --cp-chip: #5be5f5; --cp-chip-soft: #123039; --cp-card-border-style: solid;
  --cp-shadow: 0 26px 70px -20px rgba(0,0,0,.7);
}

.cp-root, .cp-root * { box-sizing: border-box; }
.cp-root { font-family: var(--cp-sans); }

/* floating launcher */
.cp-fab {
  position: fixed; bottom: 24px; z-index: 2147483000;
  display: inline-flex; align-items: center; gap: 8px;
  padding: 12px 20px; border-radius: 999px; cursor: pointer;
  background: var(--copilot-accent, var(--cp-accent)); color: var(--cp-accent-ink);
  border: none; font-family: var(--cp-sans); font-weight: 650; font-size: 14px; letter-spacing: -.01em;
  box-shadow: 0 10px 26px -8px rgba(20,26,44,.5);
}
.cp-fab:hover { filter: brightness(1.08); }
.cp-fab svg { width: 16px; height: 16px; }

/* panel */
.cp-panel {
  position: fixed; bottom: 84px; z-index: 2147483000;
  width: calc(360px * var(--cp-scale)); max-width: calc(100vw - 40px);
  max-height: min(calc(560px * var(--cp-scale)), 82vh);
  display: flex; flex-direction: column;
  background: var(--cp-paper); color: var(--cp-ink);
  border: 1px solid var(--cp-hair); border-radius: 18px; overflow: hidden;
  box-shadow: var(--cp-shadow); font-size: calc(13.5px * var(--cp-scale)); line-height: 1.5;
}

.cp-head { display: flex; align-items: center; gap: 11px; padding: 13px 15px; border-bottom: 1px solid var(--cp-hair); position: relative; }
.cp-ava { width: 2.2em; height: 2.2em; border-radius: 8px; flex: none; display: grid; place-items: center; background: var(--copilot-accent, var(--cp-accent)); color: var(--cp-accent-ink); font-size: 1.04em; }
.cp-who { display: flex; flex-direction: column; line-height: 1.25; min-width: 0; }
.cp-who b { font-size: 1.04em; letter-spacing: -.01em; }
.cp-status { font-family: var(--cp-mono); font-size: .82em; color: var(--cp-ink-faint); display: inline-flex; align-items: center; gap: 6px; letter-spacing: .02em; }
.cp-status i { width: 7px; height: 7px; border-radius: 50%; background: var(--cp-good); box-shadow: 0 0 0 3px rgba(91,140,110,.16); }
.cp-headbtn { border: none; background: transparent; cursor: pointer; color: var(--cp-ink-faint); line-height: 1; padding: 4px 6px; border-radius: 8px; font-size: 1.26em; display: inline-flex; align-items: center; }
.cp-headbtn:hover { color: var(--cp-ink); background: var(--cp-paper-2); }
.cp-headbtn.cp-gear { margin-left: auto; }
.cp-headbtn.cp-gear svg { width: 1.02em; height: 1.02em; }
.cp-headbtn.cp-close { font-size: 1.48em; }

/* settings popover (theme + size) */
.cp-settings { position: absolute; top: 48px; right: 12px; z-index: 5; background: var(--cp-paper); border: 1px solid var(--cp-hair); border-radius: 12px; box-shadow: var(--cp-shadow); padding: 6px; min-width: 190px; }
.cp-shead { font-family: var(--cp-mono); font-size: .74em; letter-spacing: .1em; text-transform: uppercase; color: var(--cp-ink-faint); padding: 8px 8px 4px; }
.cp-theme-opt { display: flex; align-items: center; gap: 9px; width: 100%; border: none; background: transparent; cursor: pointer; padding: 8px; border-radius: 8px; font-family: var(--cp-sans); font-size: .96em; color: var(--cp-ink); text-align: left; }
.cp-theme-opt:hover { background: var(--cp-paper-2); }
.cp-theme-opt .sw { width: 15px; height: 15px; border-radius: 5px; flex: none; border: 1px solid rgba(0,0,0,.1); }
.cp-theme-opt .ck { margin-left: auto; color: var(--cp-chip); font-size: .96em; }

/* size segmented control — each button previews its font size with an "A" glyph */
.cp-sizes { display: flex; gap: 6px; padding: 2px 4px 4px; }
.cp-size-opt { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 3px; padding: 8px 4px; border: 1px solid var(--cp-hair); background: transparent; border-radius: 9px; cursor: pointer; color: var(--cp-ink-soft); font-family: var(--cp-sans); }
.cp-size-opt:hover { border-color: var(--cp-chip); color: var(--cp-chip); }
.cp-size-opt[aria-checked="true"] { border-color: var(--cp-chip); color: var(--cp-chip); background: var(--cp-chip-soft); }
.cp-size-opt .cp-size-a { font-weight: 700; line-height: 1; }
.cp-size-opt[data-sz="sm"] .cp-size-a { font-size: 12px; }
.cp-size-opt[data-sz="md"] .cp-size-a { font-size: 15px; }
.cp-size-opt[data-sz="lg"] .cp-size-a { font-size: 19px; }
.cp-size-opt .cp-size-lbl { font-size: .7em; letter-spacing: .01em; }

.cp-body { flex: 1; overflow-y: auto; padding: 12px 14px; display: flex; flex-direction: column; gap: 11px; }
.cp-body::-webkit-scrollbar { width: 8px; }
.cp-body::-webkit-scrollbar-thumb { background: var(--cp-hair); border-radius: 999px; }

.cp-row { display: flex; gap: 8px; }
.cp-row.cp-me { flex-direction: row-reverse; }
.cp-bavatar { width: 1.85em; height: 1.85em; border-radius: 7px; flex: none; display: grid; place-items: center; background: var(--copilot-accent, var(--cp-accent)); color: var(--cp-accent-ink); font-size: .89em; margin-top: 2px; }
.cp-bubble { padding: 9px 13px; border-radius: 15px; font-size: 1em; line-height: 1.5; max-width: 82%; word-wrap: break-word; overflow-wrap: anywhere; }
.cp-me .cp-bubble { background: var(--copilot-accent, var(--cp-accent)); color: var(--cp-accent-ink); border-bottom-right-radius: 5px; }
.cp-bot .cp-content { max-width: 84%; }
.cp-bot .cp-bubble { background: var(--cp-paper-2); color: var(--cp-ink); border: 1px solid var(--cp-hair); border-bottom-left-radius: 5px; }
.cp-bubble p { margin: 0; } .cp-bubble p + p { margin-top: 7px; }
.cp-bubble a { color: inherit; text-decoration: underline; text-underline-offset: 2px; }

/* citations as chips */
.cp-cites { list-style: none; margin: 9px 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.cp-cites li { display: inline-flex; }
.cp-cites a, .cp-cites span { font-family: var(--cp-mono); font-size: .81em; padding: 3px 9px; border-radius: 999px; border: 1px solid var(--cp-chip-soft); color: var(--cp-chip); text-decoration: none; }
.cp-cites a:hover { background: var(--cp-chip-soft); }

/* action card (confirm / verify / executed) */
.cp-card { background: var(--cp-paper-2); border: 1px var(--cp-card-border-style) var(--cp-hair); border-radius: 14px; padding: 12px 13px; font-size: .96em; }
.cp-card-title { display: flex; align-items: center; gap: 8px; font-weight: 650; letter-spacing: -.01em; }
.cp-lv { font-family: var(--cp-mono); font-size: .77em; letter-spacing: .06em; text-transform: uppercase; padding: 2px 7px; border-radius: 6px; margin-left: auto; background: var(--cp-chip-soft); color: var(--cp-chip); }
.cp-conseq { list-style: none; margin: 10px 0 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.cp-conseq li { display: flex; align-items: flex-start; gap: 7px; font-size: .96em; color: var(--cp-ink-soft); }
.cp-conseq li::before { content: "—"; color: var(--cp-chip); }
.cp-chainnote { margin: 6px 0 2px; font-size: 12px; opacity: .8; font-style: italic; }
.cp-argname { color: var(--cp-ink); font-weight: 600; }
.cp-editor { margin-top: 10px; }
.cp-editrow { margin-top: 8px; }
.cp-editrow label { display: block; font-size: .85em; color: var(--cp-ink-soft); margin-bottom: 3px; }
.cp-editrow input, .cp-editrow textarea { width: 100%; box-sizing: border-box; border-radius: 8px; padding: 7px 9px; border: 1px solid var(--cp-hair); background: var(--cp-paper); color: var(--cp-ink); font: inherit; font-size: .95em; resize: vertical; }
.cp-editrow input:focus-visible, .cp-editrow textarea:focus-visible { outline: 2px solid var(--cp-chip); outline-offset: 1px; }
.cp-code { margin-top: 12px; }
.cp-code input { width: 100%; font-family: var(--cp-mono); letter-spacing: .3em; font-size: 1.15em; text-align: center; border-radius: 10px; padding: 9px; border: 1px solid var(--cp-hair); background: var(--cp-paper); color: var(--cp-ink); }
.cp-code input:focus-visible { outline: 2px solid var(--cp-chip); outline-offset: 1px; }
.cp-acts { display: flex; gap: 8px; margin-top: 11px; }
.cp-btn { border: none; cursor: pointer; font-family: var(--cp-sans); font-weight: 600; font-size: 1em; padding: 9px 12px; border-radius: 10px; }
.cp-btn:disabled { opacity: .55; cursor: default; }
.cp-primary { flex: 1; background: var(--copilot-accent, var(--cp-accent)); color: var(--cp-accent-ink); }
.cp-ghost { background: var(--cp-paper); color: var(--cp-ink-soft); border: 1px solid var(--cp-hair); }

/* executed result data */
.cp-result ul { margin: 6px 0 0; padding-left: 16px; }
.cp-result li { margin: 2px 0; }
.cp-result pre { white-space: pre-wrap; font-family: var(--cp-mono); font-size: .85em; background: var(--cp-paper); border: 1px solid var(--cp-hair); border-radius: 8px; padding: 8px; overflow-x: auto; }
.cp-result details { margin-top: 6px; }
.cp-result summary { cursor: pointer; font-size: .89em; color: var(--cp-ink-faint); font-family: var(--cp-mono); }
.cp-fail { color: var(--cp-bad); }
.cp-note { padding: 9px 12px; background: var(--cp-chip-soft); border-radius: 10px; color: var(--cp-chip); font-size: .93em; }

/* empty-state suggestion chips */
.cp-chips { display: flex; flex-wrap: wrap; gap: 7px; padding: 0 14px 10px; }
.cp-chip { font-family: var(--cp-sans); font-size: .85em; padding: 6px 11px; border-radius: 999px; cursor: pointer; border: 1px solid var(--cp-hair); background: transparent; color: var(--cp-ink-soft); }
.cp-chip:hover { border-color: var(--cp-chip); color: var(--cp-chip); }

/* composer */
.cp-foot { padding: 11px 13px; border-top: 1px solid var(--cp-hair); }
.cp-composer { display: flex; align-items: flex-end; gap: 8px; background: var(--cp-paper-2); border: 1px solid var(--cp-hair); border-radius: 14px; padding: 6px 6px 6px 13px; }
.cp-composer:focus-within { border-color: var(--cp-chip); }
.cp-input { flex: 1; border: none; background: transparent; resize: none; font-family: var(--cp-sans); font-size: 1em; line-height: 1.45; padding: 5px 0; max-height: 96px; color: var(--cp-ink); outline: none; }
.cp-input::placeholder { color: var(--cp-ink-faint); }
.cp-send { flex: none; width: 2.5em; height: 2.5em; border-radius: 10px; border: none; cursor: pointer; display: grid; place-items: center; background: var(--copilot-accent, var(--cp-accent)); color: var(--cp-accent-ink); }
.cp-send:disabled { opacity: .45; cursor: default; }
.cp-send svg { width: 1.18em; height: 1.18em; }

.cp-dots { color: var(--cp-ink-faint); font-size: 1.33em; letter-spacing: 2px; padding: 2px 8px; }
.cp-error { color: var(--cp-bad); font-size: .93em; padding: 2px 4px; }
.cp-sronly { position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0; }

@media (prefers-reduced-motion: no-preference) {
  .cp-fab, .cp-headbtn, .cp-chip, .cp-send, .cp-primary, .cp-theme-opt { transition: filter .15s, background .15s, color .15s, border-color .15s; }
}
`
