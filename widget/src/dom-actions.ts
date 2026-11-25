// Framework-free executor for one server-planned UI step. Imports only dom-snapshot.ts and
// standard DOM types so a future extension content script can reuse it unchanged.
//
// The server decided the level; this file is the last line of defence in the user's own browser:
// before touching anything it re-checks origin, element identity (preimage), widget-root
// membership, sensitivity and anchor destination. Outcomes never contain typed values.

import {
  CANDIDATES,
  describe,
  normalizeLabel,
  OVERLAY_ATTR,
  preimage,
  type ExcludeInput,
  type Registry,
} from './dom-snapshot'

export type UiAbort =
  | 'origin_changed'
  | 'page_changed'
  | 'refused_widget'
  | 'refused_sensitive'
  | 'refused_cross_origin'
  | 'invalid'

export interface StepOutcome {
  ok: boolean
  outcome: string
  abort?: UiAbort
}

export interface ExecuteOptions {
  doc: Document
  win: Window & typeof globalThis
  // Elements (the widget's mount / host root) that must never be acted on.
  widgetRoot?: ExcludeInput
  expectedOrigin: string
  // ref -> preimage frozen by the server on a confirmed plan; must equal the live preimage.
  frozen?: Map<string, string>
  settleMs?: number
  // Extension opt-ins — must match the SnapshotOptions the registry was built with so the live
  // preimage equals the snapshot one.
  deep?: boolean
  redact?: boolean
  // PR4 origin_change: the ONE cross-origin destination a confirmed L2 link may open (never _blank).
  allowCrossOriginTo?: string
  // Extension: per-load nonce stamped on the highlight overlay (data-webagent-ov) so the settle
  // observer can ignore exactly our own boxes — a page cannot forge it.
  overlayMark?: string
  // Extension: when the planned element was replaced by the page (a re-render swaps a header for an
  // identical copy), act on the ONE connected element whose full description is identical.
  rebind?: boolean
  // Extension: after setting a select that a widget (select2, chosen, choices…) draws, make the
  // widget show the choice too: chosen's update event, else pick the same option in the widget.
  widgets?: boolean
}

// Option-like entries of select widgets' dropdowns (ARIA roles first; choices.js marks its items
// data-choice-selectable, chosen its results li.active-result). Library conventions, never a site's.
const WIDGET_OPTION = '[role=option], [role=treeitem], [data-choice-selectable], li.active-result'

function widgetParts(sel: Element): Element[] {
  return Array.from(sel.parentElement?.children ?? []).filter((c) => c !== sel && c.tagName !== 'SELECT')
}

function widgetShows(sel: Element, text: string): boolean {
  return widgetParts(sel).some((c) => (c.textContent ?? '').includes(text))
}

function firePointer(el: Element, win: Window & typeof globalThis): void {
  for (const t of ['mousedown', 'mouseup', 'click']) el.dispatchEvent(new win.MouseEvent(t, { bubbles: true, cancelable: true }))
}

async function syncWidget(sel: HTMLSelectElement, text: string, win: Window & typeof globalThis): Promise<void> {
  const ewin = (sel.ownerDocument.defaultView ?? win) as Window & typeof globalThis
  sel.dispatchEvent(new ewin.CustomEvent('chosen:updated', { bubbles: true }))
  await settle(50)
  if (widgetShows(sel, text)) return
  const opener = sel.nextElementSibling ?? sel.parentElement
  if (!opener) return
  firePointer(opener, ewin)
  await settle(150)
  const want = text.trim()
  const item = Array.from(sel.ownerDocument.querySelectorAll(WIDGET_OPTION)).find((e) => {
    if (e.closest('select') || !(e as HTMLElement).getClientRects().length) return false
    const own = (e.getAttribute('data-value') ?? '') === sel.value
    const label = normalizeLabel(e.textContent ?? '', 120).replace(/\s*Press to select$/i, '')
    return own || label === want
  })
  if (item) firePointer(item, ewin)
  await settle(100)
}

const FILL_INPUT_TYPES = new Set([
  '', 'text', 'search', 'email', 'tel', 'url', 'number', 'date', 'month', 'week', 'time', 'datetime-local',
])

class Abort extends Error {
  constructor(public code: UiAbort) {
    super(code)
  }
}

function fail(abort: UiAbort): StepOutcome {
  return { ok: false, outcome: `step aborted: ${abort}`, abort }
}

export function highlight(el: Element, ms: number, doc: Document = el.ownerDocument, mark?: string): () => void {
  const r = el.getBoundingClientRect()
  const box = doc.createElement('div')
  box.setAttribute(OVERLAY_ATTR, '')
  if (mark) box.setAttribute('data-webagent-ov', mark)
  box.style.cssText =
    `position:fixed;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;` +
    'outline:3px solid #f59e0b;background:rgba(245,158,11,.15);pointer-events:none;z-index:2147483646'
  doc.body.append(box)
  const remove = (): void => box.remove()
  setTimeout(remove, ms)
  return remove
}

function resolve(ref: unknown, registry: Registry, opts: ExecuteOptions): { el: Element; desc: ReturnType<typeof describe> } {
  if (typeof ref !== 'string') throw new Abort('invalid')
  const entry = registry.get(ref)
  if (!entry) throw new Abort('invalid')
  let el: Element | null | undefined = entry.el.deref()
  if (!el || !el.isConnected) {
    // Replaced by the page: by its full description while the old node is still in memory, else
    // (garbage-collected) by the stored preimage — links only, whose preimage carries the href.
    el = !opts.rebind ? null : el ? rebound(el, opts) : reboundLink(entry.preimage, opts)
    if (!el) throw new Abort('page_changed')
    entry.el = new WeakRef(el)
  }
  const desc = describe(el, el.ownerDocument ?? opts.doc, { redact: opts.redact === true })
  const live = preimage(desc)
  if (live !== entry.preimage) throw new Abort('page_changed')
  const frozen = opts.frozen?.get(ref)
  if (opts.frozen && frozen !== live) throw new Abort('page_changed')
  const roots = Array.isArray(opts.widgetRoot) ? opts.widgetRoot : [opts.widgetRoot]
  if (roots.some((r) => r && r.contains(el))) throw new Abort('refused_widget')
  if (desc.sensitive) throw new Abort('refused_sensitive')
  return { el, desc }
}

// The detached element still describes itself (tag, label, href, its old form…). The page must
// hold ONE connected element with the identical description. Several identical LINKS (a news site
// re-renders its header; the same section link also sits in the footer) all go to the same href
// with the same label — the effect and the server's level are the same, so the first is used.
// Anything else (buttons, fields) is never a guess between two.
function rebound(gone: Element, opts: ExecuteOptions): Element | null {
  const dopts = { redact: opts.redact === true }
  const was = describe(gone, opts.doc, dopts)
  const want = JSON.stringify(was)
  const same = Array.from(opts.doc.querySelectorAll(CANDIDATES)).filter(
    (c) => c.isConnected && JSON.stringify(describe(c, opts.doc, dopts)) === want,
  )
  if (same.length === 1) return same[0]
  const live = (c: Element): string => (c as HTMLAnchorElement).href
  if (same.length > 1 && was.tag === 'a' && was.href && same.every((c) => live(c) === live(same[0]))) return same[0]
  return null
}

function reboundLink(pre: string, opts: ExecuteOptions): Element | null {
  if (!pre.startsWith('a|')) return null
  const dopts = { redact: opts.redact === true }
  const same = Array.from(opts.doc.querySelectorAll('a[href]')).filter(
    (c) => c.isConnected && preimage(describe(c, opts.doc, dopts)) === pre,
  )
  const live = (c: Element): string => (c as HTMLAnchorElement).href
  return same.length > 0 && same.every((c) => live(c) === live(same[0])) ? same[0] : null
}

function sameOrigin(url: string, base: string): boolean {
  try {
    return new URL(url, base).origin === new URL(base).origin
  } catch {
    return false
  }
}

function originOf(url: string, base: string): string {
  try {
    return new URL(url, base).origin
  } catch {
    return ''
  }
}

function checkClickTarget(el: Element, desc: ReturnType<typeof describe>, opts: ExecuteOptions): void {
  const base = opts.win.location.href
  if (desc.tag === 'a') {
    if (desc.target_blank) throw new Abort('refused_cross_origin')
    // The live href (not the possibly redacted desc.href) decides where the click really goes.
    const href = (el as HTMLAnchorElement).href || desc.href
    const allowed = opts.allowCrossOriginTo !== undefined && originOf(href, base) === opts.allowCrossOriginTo
    if (!sameOrigin(href, base) && !allowed) throw new Abort('refused_cross_origin')
  }
  if (desc.in_form && desc.form_action && !sameOrigin(desc.form_action, base)) throw new Abort('refused_cross_origin')
  const formaction = el.getAttribute('formaction')
  if (formaction && !sameOrigin(formaction, opts.doc.baseURI)) throw new Abort('refused_cross_origin')
  if (desc.disabled) throw new Abort('invalid')
}

function setNativeValue(el: HTMLInputElement | HTMLTextAreaElement, value: string, topWin: Window & typeof globalThis): void {
  // Inside a same-origin iframe the element belongs to that frame's realm: use ITS prototypes.
  const win = (el.ownerDocument.defaultView ?? topWin) as Window & typeof globalThis
  const proto = el instanceof win.HTMLTextAreaElement ? win.HTMLTextAreaElement.prototype : win.HTMLInputElement.prototype
  Object.getOwnPropertyDescriptor(proto, 'value')?.set?.call(el, value)
  el.dispatchEvent(new win.Event('input', { bubbles: true }))
  el.dispatchEvent(new win.Event('change', { bubbles: true }))
}

const ENTER_INPUT_TYPES = new Set(['', 'text', 'search'])

function pressEnter(el: HTMLInputElement): void {
  const win = (el.ownerDocument.defaultView ?? window) as Window & typeof globalThis
  const init = { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true, cancelable: true }
  el.focus()
  const proceed = el.dispatchEvent(new win.KeyboardEvent('keydown', init))
  el.dispatchEvent(new win.KeyboardEvent('keypress', init))
  el.dispatchEvent(new win.KeyboardEvent('keyup', init))
  // A synthetic Enter does not submit a form by itself: do what the browser would.
  if (proceed && el.form) {
    if (typeof el.form.requestSubmit === 'function') el.form.requestSubmit()
    else el.form.submit()
  }
}

function settle(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms))
}

export async function executeUiStep(
  tool: string,
  args: Record<string, unknown>,
  registry: Registry,
  opts: ExecuteOptions,
): Promise<StepOutcome> {
  const { win, settleMs = 300 } = opts
  try {
    if (win.location.origin !== opts.expectedOrigin) throw new Abort('origin_changed')

    if (tool === 'ui_click') {
      const { el, desc } = resolve(args.target, registry, opts)
      checkClickTarget(el, desc, opts)
      highlight(el, 600, el.ownerDocument, opts.overlayMark)
      if (desc.tag === 'input' && ENTER_INPUT_TYPES.has(desc.type)) {
        // The server plans a click on a text field only for the extension, as "press Enter"
        // (ui_agent.is_enter_submit): submit its form, or send Enter to the page's own handler.
        pressEnter(el as HTMLInputElement)
        await settle(settleMs)
        return { ok: true, outcome: `pressed Enter in "${desc.label}"` }
      }
      ;(el as HTMLElement).click()
      await settle(settleMs)
      return { ok: true, outcome: `clicked "${desc.label}"` }
    }

    if (tool === 'ui_fill') {
      const fields = args.fields
      if (!Array.isArray(fields) || fields.length === 0) throw new Abort('invalid')
      // Validate every field before touching any, so a refusal never leaves a half-filled form.
      const planned = fields.map((f: { target?: unknown; value?: unknown }) => {
        if (!f || typeof f.value !== 'string') throw new Abort('invalid')
        const { el, desc } = resolve(f.target, registry, opts)
        const fillable = desc.tag === 'textarea' || (desc.tag === 'input' && FILL_INPUT_TYPES.has(desc.type))
        if (!fillable || desc.disabled) throw new Abort('invalid')
        return { el: el as HTMLInputElement | HTMLTextAreaElement, value: f.value }
      })
      for (const { el, value } of planned) {
        highlight(el, 600, el.ownerDocument, opts.overlayMark)
        setNativeValue(el, value, win)
      }
      await settle(settleMs)
      return { ok: true, outcome: `filled ${planned.length} field(s)` }
    }

    if (tool === 'ui_select') {
      const { el, desc } = resolve(args.target, registry, opts)
      if (desc.tag !== 'select' || desc.disabled || typeof args.value !== 'string') throw new Abort('invalid')
      const want = args.value.toLowerCase()
      const option = Array.from((el as HTMLSelectElement).options).find(
        (o) => o.value === args.value || normalizeLabel(o.value, 80) === args.value || o.text.trim().toLowerCase() === want,
      )
      if (!option) throw new Abort('invalid')
      highlight(el, 600, el.ownerDocument, opts.overlayMark)
      ;(el as HTMLSelectElement).value = option.value
      const ewin = (el.ownerDocument.defaultView ?? win) as Window & typeof globalThis
      el.dispatchEvent(new ewin.Event('change', { bubbles: true }))
      if (opts.widgets && (el.getAttribute('aria-hidden') === 'true' || el.hasAttribute('hidden') ||
          ewin.getComputedStyle(el).display === 'none')) {
        await syncWidget(el as HTMLSelectElement, normalizeLabel(option.text, 80), win)
        // The widget's own pick may have changed the native value; ours is what was approved.
        if ((el as HTMLSelectElement).value !== option.value) {
          ;(el as HTMLSelectElement).value = option.value
          el.dispatchEvent(new ewin.Event('change', { bubbles: true }))
        }
      }
      await settle(settleMs)
      return { ok: true, outcome: `selected "${normalizeLabel(option.text, 80)}"` }
    }

    throw new Abort('invalid')
  } catch (err) {
    if (err instanceof Abort) return fail(err.code)
    throw err
  }
}
