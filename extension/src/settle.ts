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
}

const BUSY = '[aria-busy="true"], [role="progressbar"], .spinner, .loading'

function ours(node: Node | null, nonce?: string): boolean {
  if (!nonce || !node) return false
  const el = node.nodeType === 1 ? (node as Element) : node.parentElement
  return !!el?.closest(`[data-webagent-ov="${CSS.escape(nonce)}"]`)
}

export function textSignature(doc: Document): string {
  const parts: string[] = []
  const walker = doc.createTreeWalker(doc.body ?? doc.documentElement, NodeFilter.SHOW_TEXT)
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    const parent = (n as Text).parentElement
    if (!parent || parent.closest('script,style,[data-webagent-ov]')) continue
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
  const startUrl = win.location.href
  const startSig = textSignature(doc)
  let urlChanged = false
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
  if (textSignature(doc) !== startSig) return { effect: 'dom', url }
  return { effect: opts.hint === 'value' ? 'value' : 'none', url }
}
