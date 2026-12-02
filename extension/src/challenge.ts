// Client-side challenge / ClickFix detection (plan §3.7). A detected page pauses the loop and hands
// off to the user: no snapshot upload, no exec. The same phrase list runs on the server over labels
// (copilot.ui_challenge) — keep CHALLENGE_PHRASE in sync with CHALLENGE_PHRASE_RE there.
import type { ChallengeInfo } from './protocol'
import { cut } from './text'

export const CHALLENGE_SELECTORS = [
  '.cf-turnstile',
  'iframe[src*="challenges.cloudflare.com"]',
  '.g-recaptcha',
  'iframe[src*="recaptcha"]',
  '.h-captcha',
  'iframe[src*="hcaptcha.com"]',
  '#challenge-form',
]
export const CHALLENGE_TITLES = ['just a moment...', 'attention required!']
export const CHALLENGE_PHRASE =
  /not a robot|verify you are (a )?human|confirm you.?re human|press (the )?win(dows)?\b|press (ctrl|cmd|command) ?\+ ?(v|space)\b|paste (this|the) (command|code)|win ?\+ ?r\b|(open|launch|start|run) (the |your |a )?(powershell|terminal|command prompt)\b/i

function visible(el: Element): boolean {
  if (el.closest('[hidden], [aria-hidden="true"]')) return false
  const win = el.ownerDocument.defaultView as Window
  for (let n: Element | null = el; n; n = n.parentElement) {
    const cs = win.getComputedStyle(n)
    if (cs.display === 'none' || cs.visibility === 'hidden') return false
  }
  return true
}

// Elements whose text a ClickFix lure lives in: dialogs, overlays, prominent banners and buttons.
const CLICKFIX_SCOPE = 'dialog, [role="dialog"], [role="alertdialog"], button, [role="button"], h1, h2, h3, label'

export function detectChallenge(doc: Document): ChallengeInfo | null {
  if (CHALLENGE_TITLES.includes(doc.title.trim().toLowerCase())) return { reason: 'challenge', detail: 'title' }
  for (const sel of CHALLENGE_SELECTORS) {
    const el = doc.querySelector(sel)
    if (el && visible(el)) return { reason: 'challenge', detail: sel }
  }
  for (const el of Array.from(doc.querySelectorAll(CLICKFIX_SCOPE))) {
    const text = (el.getAttribute('aria-label') ?? '') + ' ' + (el.textContent ?? '')
    if (CHALLENGE_PHRASE.test(text) && visible(el)) return { reason: 'clickfix', detail: cut(text.trim(), 0, 80) }
  }
  return null
}

// Boxes covering challenge widgets: exec refuses any target that sits inside one.
export function challengeBoxes(doc: Document): DOMRect[] {
  const boxes: DOMRect[] = []
  for (const sel of CHALLENGE_SELECTORS) {
    for (const el of Array.from(doc.querySelectorAll(sel))) boxes.push(el.getBoundingClientRect())
  }
  return boxes
}

export function insideAny(el: Element, boxes: DOMRect[]): boolean {
  const r = el.getBoundingClientRect()
  const cx = r.left + r.width / 2
  const cy = r.top + r.height / 2
  return boxes.some((b) => b.width > 0 && b.height > 0 && cx >= b.left && cx <= b.right && cy >= b.top && cy <= b.bottom)
}
