// Framework-free executor for one server-planned UI step. Imports only dom-snapshot.ts and
// standard DOM types so a future extension content script can reuse it unchanged.
//
// The server decided the level; this file is the last line of defence in the user's own browser:
// before touching anything it re-checks origin, element identity (preimage), widget-root
// membership, sensitivity and anchor destination. Outcomes never contain typed values.

import {
  CANDIDATES,
  describe,
  isSlider,
  normalizeLabel,
  OVERLAY_ATTR,
  preimage,
  sliderValue,
  type DescribeOptions,
  type ExcludeInput,
  type Registry,
} from './dom-snapshot'

export type UiAbort =
  | 'origin_changed'
  | 'page_changed'
  | 'refused_widget'
  | 'refused_sensitive'
  | 'refused_cross_origin'
  | 'slider_stuck'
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
  // Also opens a same-origin target=_blank link in this tab (the loop follows one tab), and
  // lets ui_fill move sliders (ARIA thumbs and <input type=range>).
  widgets?: boolean
}

// Must describe exactly as the snapshot did, or the preimage check would fail.
function describeOpts(opts: ExecuteOptions): DescribeOptions {
  return { redact: opts.redact === true, sliders: opts.widgets === true }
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
  const desc = describe(el, el.ownerDocument ?? opts.doc, describeOpts(opts))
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
  const dopts = describeOpts(opts)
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
  const dopts = describeOpts(opts)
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
    // The live href (not the possibly redacted desc.href) decides where the click really goes.
    const href = (el as HTMLAnchorElement).href || desc.href
    if (desc.target_blank && !(opts.widgets && sameOrigin(href, base) && !desc.in_form)) throw new Abort('refused_cross_origin')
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

// ── Sliders ───────────────────────────────────────────────────────────────────

const KEY_STEPS_MAX = 200

// Let the page's handlers and framework redraw. Message tasks, not setTimeout: Chrome slows timers
// of a background tab to one per second, and one drag needs dozens of these.
function tick(): Promise<void> {
  return new Promise((done) => {
    const ch = new MessageChannel()
    ch.port1.onmessage = () => {
      ch.port1.close()
      done()
    }
    ch.port2.postMessage(0)
  })
}

function sendKey(el: Element, key: string, code: number): void {
  const win = (el.ownerDocument.defaultView ?? window) as Window & typeof globalThis
  const init = { key, code: key, keyCode: code, which: code, bubbles: true, cancelable: true }
  el.dispatchEvent(new win.KeyboardEvent('keydown', init))
  el.dispatchEvent(new win.KeyboardEvent('keyup', init))
}

// The ARIA way: arrow keys, one stop at a time. Returns false when the thumb does not answer keys
// or is too many stops away (the caller drags instead).
async function slideByKeys(el: Element, want: number, closer: (a: number, b: number) => boolean): Promise<boolean> {
  ;(el as HTMLElement).focus?.()
  let up: [string, number] = ['ArrowRight', 39]
  let down: [string, number] = ['ArrowLeft', 37]
  const start = sliderValue(el)
  if (start === want) return true
  const press = async (k: [string, number]): Promise<number> => {
    const was = sliderValue(el)
    sendKey(el, k[0], k[1])
    for (let i = 0; i < 4 && sliderValue(el) === was; i++) await tick()
    if (sliderValue(el) === was) await settle(20)
    return sliderValue(el)
  }
  let v = await press(want > start ? up : down)
  if (v === start) return false
  if (v > start !== want > start) [up, down] = [down, up] // right-to-left slider
  const step = Math.abs(v - start)
  if (Math.abs(want - v) / step > KEY_STEPS_MAX) return false
  for (let i = 0; i < KEY_STEPS_MAX && v !== want; i++) {
    const was = v
    v = await press(want > v ? up : down)
    if (v === was) break
    if (v > want !== was > want && v !== want) {
      // Stepped over the wanted value: keep the closer of the two stops.
      if (closer(was, v)) v = await press(v > want ? down : up)
      break
    }
  }
  return true
}

function mouse(el: Element, type: 'down' | 'move' | 'up', x: number, y: number): void {
  const win = (el.ownerDocument.defaultView ?? window) as Window & typeof globalThis
  const init = {
    bubbles: true, cancelable: true, composed: true, clientX: x, clientY: y,
    button: type === 'move' ? -1 : 0, buttons: type === 'up' ? 0 : 1,
  }
  if (typeof win.PointerEvent === 'function') {
    el.dispatchEvent(new win.PointerEvent(`pointer${type}`, { ...init, pointerId: 1, pointerType: 'mouse', isPrimary: true }))
  }
  el.dispatchEvent(new win.MouseEvent(`mouse${type}`, { ...init, button: 0 }))
}

// Drag the thumb and read its value as it moves. Stops may be unevenly spaced (a value is not a
// fraction of the track), so the position is found by bisection over the window, not computed.
async function slideByDrag(el: Element, want: number, closer: (a: number, b: number) => boolean): Promise<void> {
  const win = el.ownerDocument.defaultView as Window
  const vertical = el.getAttribute('aria-orientation') === 'vertical'
  const r = el.getBoundingClientRect()
  const cx = r.left + r.width / 2
  const cy = r.top + r.height / 2
  const at = async (p: number): Promise<number> => {
    mouse(el, 'move', vertical ? cx : p, vertical ? p : cy)
    await tick()
    await tick()
    return sliderValue(el)
  }
  const first = vertical ? cy : cx
  mouse(el, 'down', cx, cy)
  let best = { p: first, v: sliderValue(el) }
  const take = (p: number, v: number): void => {
    if (Number.isFinite(v) && closer(v, best.v)) best = { p, v }
  }
  let lo = 0
  let hi = vertical ? win.innerHeight : win.innerWidth
  const vlo = await at(lo)
  take(lo, vlo)
  const vhi = await at(hi)
  take(hi, vhi)
  const rising = vhi >= vlo
  for (let i = 0; i < 14 && best.v !== want && hi - lo > 0.5; i++) {
    const mid = (lo + hi) / 2
    const v = await at(mid)
    take(mid, v)
    if (v < want === rising) lo = mid
    else hi = mid
  }
  await at(best.p)
  mouse(el, 'up', vertical ? cx : best.p, vertical ? best.p : cy)
  await tick()
}

// Move one slider to the wanted value or the closest stop it has. On a tie ("0 to 2" where the
// stops are 1.9 and 2.1) stay inside what was asked: low for a top end, high for a bottom end.
async function setSlider(el: Element, want: number, label: string, win: Window & typeof globalThis): Promise<number> {
  if (el.tagName === 'INPUT') {
    setNativeValue(el as HTMLInputElement, String(want), win) // the browser snaps it to the step
    return sliderValue(el)
  }
  const inner = / \(from\)$/.test(label) ? 1 : -1
  const closer = (a: number, b: number): boolean => {
    if (!Number.isFinite(b)) return true
    const d = Math.abs(a - want) - Math.abs(b - want)
    return Math.abs(d) < 1e-9 ? (a - b) * inner > 1e-9 : d < 0
  }
  if (!(await slideByKeys(el, want, closer))) await slideByDrag(el, want, closer)
  return sliderValue(el)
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
      if (desc.target_blank) {
        // Checked above: same origin, extension only.
        const was = el.getAttribute('target')
        el.setAttribute('target', '_self')
        ;(el as HTMLElement).click()
        if (was !== null) el.setAttribute('target', was)
      } else (el as HTMLElement).click()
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
        const slider = opts.widgets === true && isSlider(el)
        const fillable = desc.tag === 'textarea' || (desc.tag === 'input' && FILL_INPUT_TYPES.has(desc.type))
        if (!(fillable || slider) || desc.disabled) throw new Abort('invalid')
        if (slider && (f.value.trim() === '' || !Number.isFinite(Number(f.value)))) throw new Abort('invalid')
        return { el: el as HTMLInputElement | HTMLTextAreaElement, value: f.value, label: desc.label, slider }
      })
      const texts = planned.filter((p) => !p.slider)
      const sliders = planned.filter((p) => p.slider)
      for (const { el, value } of texts) {
        highlight(el, 600, el.ownerDocument, opts.overlayMark)
        setNativeValue(el, value, win)
      }
      for (const { el } of sliders) highlight(el, 600, el.ownerDocument, opts.overlayMark)
      const before = sliders.map((s) => sliderValue(s.el))
      // Two ends of one range block each other (the low end cannot pass the high one), so an end
      // that stopped short gets a second try once the other has moved.
      for (let pass = 0; pass < 2; pass++) {
        for (const s of sliders) {
          if (sliderValue(s.el) !== Number(s.value)) await setSlider(s.el, Number(s.value), s.label, win)
        }
      }
      const said: string[] = texts.length || !sliders.length ? [`filled ${texts.length} field(s)`] : []
      let moved = texts.length > 0
      sliders.forEach((s, i) => {
        const want = Number(s.value)
        const now = sliderValue(s.el)
        if (now === want || now !== before[i]) moved = true
        said.push(`set "${s.label}" to ${now}${now === want ? '' : ` (the closest stop to ${want})`}`)
      })
      if (!moved) throw new Abort('slider_stuck')
      await settle(settleMs)
      return { ok: true, outcome: said.join('; ') }
    }

    if (tool === 'ui_select') {
      const { el, desc } = resolve(args.target, registry, opts)
      if (desc.tag !== 'select' || desc.disabled) throw new Abort('invalid')
      if (opts.widgets && Array.isArray(args.value)) {
        const sel = el as HTMLSelectElement
        const picks = args.value.map((v) => Array.from(sel.options).find((o) => o.value === v || normalizeLabel(o.value, 80) === v))
        if (!sel.multiple || picks.length === 0 || picks.some((o) => !o)) throw new Abort('invalid')
        highlight(el, 600, el.ownerDocument, opts.overlayMark)
        for (const o of Array.from(sel.options)) o.selected = picks.includes(o)
        const w = (el.ownerDocument.defaultView ?? win) as Window & typeof globalThis
        el.dispatchEvent(new w.Event('change', { bubbles: true }))
        el.dispatchEvent(new w.CustomEvent('chosen:updated', { bubbles: true }))
        await settle(settleMs)
        return { ok: true, outcome: `selected ${picks.map((o) => `"${normalizeLabel(o!.text, 80)}"`).join(', ')}` }
      }
      if (typeof args.value !== 'string') throw new Abort('invalid')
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
