// Wait for the page to settle after a step, then classify what the step did.
//   url   — the URL changed (navigation, hash/pushState route)
//   dom   — what the page shows changed: visible text or control state (not a re-render of the same)
//   value — a fill landed but nothing else changed (caller passes hint 'value')
//   none  — nothing observable: the loop appends " (no visible change)" and stops after two
// Only nodes carrying OUR per-load nonce (data-webagent-ov="<nonce>") are ignored; a page that
// sets data-copilot-overlay on its own nodes is still observed.
import type { Effect } from './protocol'

export interface SettleOptions {
  quietMs?: number
  maxMs?: number
  nonce?: string
  hint?: Effect
  // Wait up to this long more while something that LOOKS like a loading placeholder is on screen.
  softMs?: number
  // Page state captured BEFORE the step ran (the content script records it at exec time), so a
  // change the step made synchronously still counts. Without it the baseline is "now".
  since?: { sig: string; url: string }
}

const BUSY = '[aria-busy="true"], [role="progressbar"], .spinner, .loading'
// Guessed from class names, so it only extends a wait for a short time (SOFT_MS).
const PLACEHOLDER = ['skeleton', 'spinner', 'loading', 'loader', 'shimmer'].map((c) => `[class*="${c}" i]:not(img):not(body):not(html)`).join(',')
const SOFT_MS = 4000

const OV_ATTR = 'data-webagent-ov'

// True iff the node sits inside an element carrying OUR per-load nonce (compared as a string,
// never interpolated into a selector).
function ours(node: Node | null, nonce?: string): boolean {
  if (!nonce || !node) return false
  for (let el = node.nodeType === 1 ? (node as Element) : node.parentElement; el; el = el.parentElement) {
    if (el.getAttribute(OV_ATTR) === nonce) return true
  }
  return false
}

// Chrome's own visibility test (display, visibility, opacity, content-visibility). Where it does not
// exist everything counts as shown.
function shown(el: Element): boolean {
  const check = (el as Element & { checkVisibility?: (o: Record<string, boolean>) => boolean }).checkVisibility
  return typeof check !== 'function' || check.call(el, { checkOpacity: true, checkVisibilityCSS: true })
}

// State a user can see without any text changing: an open menu, a pressed or ticked control, a
// player or dialog that appeared.
const STATE_ATTRS = ['aria-expanded', 'aria-pressed', 'aria-checked', 'aria-selected', 'aria-current', 'open']
const STATEFUL = STATE_ATTRS.map((a) => `[${a}]`).join(',') + ',input[type=checkbox],input[type=radio],dialog,[role=dialog],[role=menu],video,iframe'

function stateOf(el: Element): string {
  const i = el as HTMLInputElement
  const on = el.tagName === 'INPUT' && (i.type === 'checkbox' || i.type === 'radio') ? String(i.checked) : ''
  return `${el.tagName}:${STATE_ATTRS.map((a) => el.getAttribute(a) ?? '').join(',')}:${on}`
}

// What the page SHOWS: visible text and visible control state, open shadow roots included. Text the
// page keeps hidden is left out, so a menu that is only switched to visible counts as a change (live
// 👎 2026-12-03: YouTube's "More actions" menu read as "no visible change" and the loop stopped).
export function textSignature(doc: Document, nonce?: string): string {
  const parts: string[] = []
  const seen = new Map<Element, boolean>()
  const visible = (el: Element): boolean => {
    let v = seen.get(el)
    if (v === undefined) seen.set(el, (v = shown(el)))
    return v
  }
  const visit = (root: Node): void => {
    const walker = doc.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT)
    for (let n = walker.nextNode(); n; n = walker.nextNode()) {
      if (n.nodeType === 1) {
        const el = n as Element
        if (el.shadowRoot) visit(el.shadowRoot)
        if (el.matches(STATEFUL) && !ours(el, nonce) && visible(el)) parts.push(stateOf(el))
        continue
      }
      const t = (n.textContent ?? '').trim()
      if (!t) continue
      const parent = (n as Text).parentElement
      if (parent && (parent.closest('script,style') || ours(parent, nonce) || !visible(parent))) continue
      parts.push(t)
    }
  }
  visit(doc.body ?? doc.documentElement)
  return parts.join('␞')
}

export function waitForQuiet(doc: Document, opts: SettleOptions = {}): Promise<void> {
  const { quietMs = 400, maxMs = 8000, nonce, softMs = 0 } = opts
  const t0 = Date.now()
  const onScreen = (sel: string): boolean => Array.from(doc.querySelectorAll(sel)).some(shown)
  const win = doc.defaultView as Window
  return new Promise((done) => {
    let quietTimer: ReturnType<typeof setTimeout> | undefined
    const finish = (): void => {
      obs.disconnect()
      clearTimeout(quietTimer)
      clearTimeout(cap)
      done()
    }
    const arm = (): void => {
      clearTimeout(quietTimer)
      quietTimer = setTimeout(() => {
        if (onScreen(BUSY) || (Date.now() - t0 < softMs && onScreen(PLACEHOLDER))) arm() // a busy indicator extends the wait
        else finish()
      }, quietMs)
    }
    const obs = new (win as Window & typeof globalThis).MutationObserver((records: MutationRecord[]) => {
      if (records.every((r) => ours(r.target, nonce))) return
      arm()
    })
    obs.observe(doc.documentElement, { subtree: true, childList: true, attributes: true, characterData: true })
    const cap = setTimeout(finish, maxMs)
    arm()
  })
}

const ARRIVAL_QUIET_MS = 700
const ARRIVAL_MAX_MS = 7000
const LATE_MS = 3000
const LATE_HASH_MS = 1000 // "#section" usually only scrolls

// A page that was just opened: wait until what it loads is on it, not only until the document is.
// A site that swaps pages itself changes the URL first and shows the result later, so while the text
// is still the old page's (`since`), keep looking for a few seconds. (A page that is almost empty is
// given time by the snapshot itself: content.ts, `fresh`.)
// (WebVoyager 2026-12-03: 12 of 46 failures read the page before its result had arrived.)
export async function waitForArrival(doc: Document, opts: { nonce?: string; since?: string; lateMs?: number } = {}): Promise<void> {
  await waitForQuiet(doc, { quietMs: ARRIVAL_QUIET_MS, maxMs: ARRIVAL_MAX_MS, softMs: SOFT_MS, nonce: opts.nonce })
  const t0 = Date.now()
  while (Date.now() - t0 < (opts.lateMs ?? LATE_MS)) {
    if (textSignature(doc, opts.nonce) !== opts.since) return
    await waitForQuiet(doc, { quietMs: 500, maxMs: 1000, nonce: opts.nonce })
  }
}

export async function observeEffect(doc: Document, run: () => Promise<void> | void, opts: SettleOptions = {}): Promise<{ effect: Effect; url: string }> {
  const win = doc.defaultView as Window
  const startUrl = opts.since?.url ?? win.location.href
  const startSig = opts.since?.sig ?? textSignature(doc, opts.nonce)
  let urlChanged = win.location.href !== startUrl
  const onNav = (): void => {
    if (win.location.href !== startUrl) urlChanged = true
  }
  win.addEventListener('hashchange', onNav)
  win.addEventListener('popstate', onNav)
  const poll = setInterval(onNav, 100)
  try {
    await run()
    await waitForQuiet(doc, opts)
  } finally {
    clearInterval(poll)
    win.removeEventListener('hashchange', onNav)
    win.removeEventListener('popstate', onNav)
  }
  onNav()
  const url = win.location.href
  if (urlChanged) {
    const sameDoc = win.location.href.split('#')[0] === startUrl.split('#')[0]
    await waitForArrival(doc, { nonce: opts.nonce, since: startSig, lateMs: sameDoc ? LATE_HASH_MS : LATE_MS })
    return { effect: 'url', url: win.location.href }
  }
  if (textSignature(doc, opts.nonce) !== startSig) return { effect: 'dom', url }
  return { effect: opts.hint === 'value' ? 'value' : 'none', url }
}
