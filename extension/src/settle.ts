// Wait for the page to settle after a step, then classify what the step did.
//   url   — the URL changed (navigation, hash/pushState route)
//   dom   — visible text changed (not just a re-render that produced identical text)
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
  // Page state captured BEFORE the step ran (the content script records it at exec time), so a
  // change the step made synchronously still counts. Without it the baseline is "now".
  since?: { sig: string; url: string }
}

const BUSY = '[aria-busy="true"], [role="progressbar"], .spinner, .loading'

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

export function textSignature(doc: Document, nonce?: string): string {
  const parts: string[] = []
  const walker = doc.createTreeWalker(doc.body ?? doc.documentElement, NodeFilter.SHOW_TEXT)
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const parent = (n as Text).parentElement
    if (!parent || parent.closest('script,style') || ours(parent, nonce)) continue
    const t = (n.textContent ?? '').trim()
    if (t) parts.push(t)
  }
  return parts.join('␞')
}

export function waitForQuiet(doc: Document, opts: SettleOptions = {}): Promise<void> {
  const { quietMs = 400, maxMs = 8000, nonce } = opts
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
        if (doc.querySelector(BUSY)) arm() // a busy indicator extends the wait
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
  if (urlChanged) return { effect: 'url', url }
  if (textSignature(doc, opts.nonce) !== startSig) return { effect: 'dom', url }
  return { effect: opts.hint === 'value' ? 'value' : 'none', url }
}
