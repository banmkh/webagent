// Framework-free page snapshot for the DOM agent. Imports nothing but standard DOM types so a
// future browser-extension content script can reuse this file unchanged. The widget's own root
// is passed in through `exclude`, never hard-coded here.
//
// NEVER reads `.value` of fillable fields or selects: typed user data must not leave the page.

export interface DomOption {
  value: string
  label: string
}

export interface DomElement {
  ref: string
  tag: string
  type: string
  role: string
  label: string
  name: string
  dom_key: string
  placeholder: string
  autocomplete: string
  href: string
  target_blank: boolean
  in_form: boolean
  form_method: string
  form_action: string
  data_hint: string
  sensitive: boolean
  disabled: boolean
  // Boolean only: whether the control currently holds a value. The value itself is never read out.
  has_value: boolean
  options: DomOption[]
  // Only with SnapshotOptions.deep (extension): 0 = top document, n = n-th same-origin frame.
  frame?: number
  in_shadow?: boolean
  // Only with SnapshotOptions.widgets and only on sliders: where the thumb stands (a position the
  // page shows, not typed data). Never part of the preimage, so moving the thumb is not a change.
  range?: SliderRange
  // Only with SnapshotOptions.widgets: a <select multiple>.
  multiple?: boolean
  // Only with SnapshotOptions.widgets: a tick box, radio, switch, tab or toggle button that is on now.
  on?: boolean
}

export interface SliderRange {
  now: string
  min: string
  max: string
}

export interface DomSnapshot {
  origin: string
  url: string
  title: string
  truncated: boolean
  elements: DomElement[]
}

export type ElementDesc = Omit<DomElement, 'ref'>

export interface RegistryEntry {
  el: WeakRef<Element>
  preimage: string
}
export type Registry = Map<string, RegistryEntry>

export type ExcludeInput = Element | null | undefined | Array<Element | null | undefined>

export interface SnapshotOptions {
  exclude?: ExcludeInput
  maxElements?: number
  maxChars?: number
  // Extension opt-ins (default off, so the widget payload stays byte-identical):
  // deep   — also walk OPEN shadow roots and SAME-ORIGIN iframes (cross-origin frames are skipped)
  // redact — strip URL query values / non-route fragments and mask secret-looking element text
  deep?: boolean
  redact?: boolean
  // menus  — also list links of collapsed navigation menus (hover / click submenus hidden with
  //          display:none), in document order next to their menu item, at most MENU_LINKS_MAX.
  //          Clicking such a link activates its href.
  menus?: boolean
  // widgets — also list (a) a native <select> the page hid behind a select widget (select2, chosen,
  //           tom-select, choices…: aria-hidden or display:none, the widget drawn right after it),
  //           so ui_select can set it, with up to OPTIONS_MAX_WIDE options; (b) script links, an
  //           <a> with no href that the page styles as clickable ("Go", "Apply"); (c) sliders:
  //           ARIA role=slider thumbs, and the position of these and of <input type=range>.
  widgets?: boolean
}

export const MENU_LINKS_MAX = 80
export const OPTIONS_MAX = 50
export const OPTIONS_MAX_WIDE = 120
const SELECT_WIDGET = /select|choice|chosen|combo|picker|dropdown|ts-wrapper|multiselect/i
const MENU_SCOPE = 'nav, header, [role=navigation], [role=menu], [role=menubar]'

// A real link (not "#", not javascript:) inside site navigation, hidden only because its submenu
// is closed. The [hidden] attribute means "not rendered at all" and is still skipped.
function isMenuLink(el: Element): boolean {
  if (el.tagName !== 'A' || el.closest('[hidden]') || !el.closest(MENU_SCOPE)) return false
  const href = (el.getAttribute('href') ?? '').trim()
  return href !== '' && !href.startsWith('#') && !/^javascript:/i.test(href)
}

export interface DescribeOptions {
  redact?: boolean
  maxOptions?: number
  // Name sliders from the text above them and report their position, and mark multi-choice
  // selects (SnapshotOptions.widgets).
  sliders?: boolean
}

// ── Sliders ───────────────────────────────────────────────────────────────────

export const SLIDER = '[role=slider]'
const SLIDER_ANY = '[role=slider], input[type=range]'
const SLIDER_UP = 6

export function isSlider(el: Element): boolean {
  return el.matches(SLIDER_ANY)
}

function finite(s: string | null): number {
  return s === null || s.trim() === '' ? NaN : Number(s)
}

// The value the user reads. A plain-number aria-valuetext wins over aria-valuenow: some libraries
// (noUiSlider before 12) put the thumb's PERCENT in valuenow and the real value in valuetext.
export function sliderValue(el: Element): number {
  if (el.tagName === 'INPUT') return finite((el as HTMLInputElement).value)
  const shown = finite(el.getAttribute('aria-valuetext'))
  return Number.isFinite(shown) ? shown : finite(el.getAttribute('aria-valuenow'))
}

function sliderRange(el: Element): SliderRange {
  const str = (n: number): string => (Number.isFinite(n) ? String(n) : '')
  const now = str(sliderValue(el))
  if (el.tagName === 'INPUT') {
    const i = el as HTMLInputElement
    return { now, min: i.min || '0', max: i.max || '100' }
  }
  // With a numeric valuetext the aria limits may be percents: better none than wrong ones.
  if (Number.isFinite(finite(el.getAttribute('aria-valuetext')))) return { now, min: '', max: '' }
  return { now, min: str(finite(el.getAttribute('aria-valuemin'))), max: str(finite(el.getAttribute('aria-valuemax'))) }
}

// A thumb usually has no name of its own; its text is a tooltip with the value (it changes as the
// thumb moves). Use its ARIA name, else the nearest short text right above the track.
function sliderBaseLabel(el: Element, doc: Document): string {
  const ids = (el.getAttribute('aria-labelledby') ?? '').split(/\s+/).filter(Boolean)
  const labels = (el as HTMLInputElement).labels
  const own =
    el.getAttribute('aria-label') ||
    ids.map((id) => textOf(doc.getElementById(id))).join(' ').trim() ||
    (labels ? Array.from(labels).map((l) => l.textContent ?? '').join(' ').trim() : '') ||
    el.getAttribute('title')
  if (own) return normalizeLabel(own, 70)
  let n: Element | null = el
  for (let i = 0; n && i < SLIDER_UP && n !== doc.body; i++, n = n.parentElement) {
    for (let p = n.previousElementSibling; p; p = p.previousElementSibling) {
      if (p.matches('script, style, select') || p.querySelector(`${SLIDER_ANY}, select, textarea`)) continue
      const t = normalizeLabel(p.textContent ?? '', 200)
      if (!/\p{L}/u.test(t)) continue
      if (t.length <= 70) return t
      break
    }
  }
  return ''
}

// Two thumbs with one name are the ends of a range: "Price (from)" / "Price (to)".
function sliderLabel(el: Element, doc: Document): string {
  const base = sliderBaseLabel(el, doc)
  let n = el.parentElement
  for (let i = 0; n && i < SLIDER_UP && n !== doc.body; i++, n = n.parentElement) {
    const all = Array.from(n.querySelectorAll(SLIDER_ANY))
    if (all.length < 2) continue
    if (all.length > 2 || sliderBaseLabel(all[0], doc) !== sliderBaseLabel(all[1], doc)) break
    return `${base} (${all[0] === el ? 'from' : 'to'})`.trim()
  }
  return base
}

// A native select replaced on screen by a widget (see SnapshotOptions.widgets). Its own box is
// hidden or aria-hidden; its parent is shown; the next sibling is the widget the user sees.
export function isWidgetSelect(el: Element, win: Window, cache: WeakMap<Element, boolean>, deep = false): boolean {
  // choices.js marks the select itself [hidden]; a hidden ANCESTOR still means "not shown".
  if (el.tagName !== 'SELECT' || el.parentElement?.closest('[hidden]')) return false
  const parent = el.parentElement
  const sib = el.nextElementSibling
  if (!parent || !sib || isHidden(parent, win, cache, deep) || isHidden(sib, win, cache, deep)) return false
  const cs = (el.ownerDocument.defaultView ?? win).getComputedStyle(el)
  const styled = cs.display === 'none' || cs.visibility === 'hidden' || el.hasAttribute('hidden')
  if (!styled) return el.getAttribute('aria-hidden') === 'true'
  return /combobox|listbox/.test(sib.getAttribute('role') ?? '') || SELECT_WIDGET.test(sib.className || '')
}

// A link with no href the page draws as clickable: a script control.
function isScriptLink(el: Element, win: Window): boolean {
  if (el.tagName !== 'A' || el.hasAttribute('href')) return false
  return (el.ownerDocument.defaultView ?? win).getComputedStyle(el).cursor === 'pointer'
}

// ── Redaction (extension only; parity with plan §3.4) ─────────────────────────

// Keep the fragment only when it is a client route (#/… or #!/…); replace every query value.
export function redactUrl(raw: string): string {
  if (!raw) return raw
  let u: URL
  try {
    u = new URL(raw)
  } catch {
    return raw
  }
  const params = Array.from(u.searchParams.keys())
  const query = params.length ? '?' + params.map((k) => `${encodeURIComponent(k)}=…`).join('&') : ''
  const hash = /^#!?\//.test(u.hash) ? u.hash : ''
  return `${u.origin}${u.pathname}${query}${hash}`
}

function luhn(digits: string): boolean {
  let sum = 0
  for (let i = 0; i < digits.length; i++) {
    let d = Number(digits[digits.length - 1 - i])
    if (i % 2) {
      d *= 2
      if (d > 9) d -= 9
    }
    sum += d
  }
  return sum % 10 === 0
}

// Unconditional mask for element text fields under `redact` (cards, IBANs, JWTs, long tokens, k=v secrets).
export function maskSecretLike(s: string): string {
  if (!s) return s
  let t = s.replace(/\b\d(?:[ -]?\d){12,18}\b/g, (m) => (luhn(m.replace(/\D/g, '')) ? '[card]' : m))
  t = t.replace(/\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b/g, '[iban]')
  t = t.replace(/\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+/g, '[token]')
  t = t.replace(/\b(access_token|api_key|token|secret|password)=\S+/gi, '$1=…')
  t = t.replace(/\b(?=[A-Za-z0-9_-]*[A-Za-z])(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{24,}\b/g, '[token]')
  return t
}

// Marker on the highlight overlay (see dom-actions.ts); the snapshot must never see it.
export const OVERLAY_ATTR = 'data-copilot-overlay'

export const CANDIDATES =
  'a[href], button, input, select, textarea, summary, ' +
  '[role=button], [role=link], [role=tab], [role=menuitem], [role=checkbox], [role=radio], [role=switch], [role=option]'

// eslint-disable-next-line no-control-regex
const CONTROL_CHARS = /[\x00-\x1f\x7f]/g
const WS_RUN = /[ \t\n\r\f\v\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff]+/g

function sliceCodePoints(s: string, cap: number): string {
  return Array.from(s).slice(0, cap).join('')
}

// Must stay byte-identical to the server's normalize_label (tests/fixtures/ui_label_normalization.json).
export function normalizeLabel(s: string, cap: number): string {
  let t = s.normalize('NFC')
  t = t.replace(CONTROL_CHARS, ' ')
  t = t.replace(/`/g, '')
  t = t.replace(/<<<|>>>/g, '')
  t = t.replace(WS_RUN, ' ').trim()
  return sliceCodePoints(t, cap).trimEnd()
}

function cleanUrl(s: string, cap: number): string {
  return sliceCodePoints(s.replace(CONTROL_CHARS, ''), cap)
}

const SENSITIVE_TOKENS = new Set([
  'card', 'cardnumber', 'ccnumber', 'cc', 'cvc', 'cvv', 'csc', 'iban', 'ssn', 'otp', 'pin',
  'password', 'passwd', 'pwd', 'passcode',
])
const SENSITIVE_PHRASES = ['mật khẩu', 'security code', 'one time code']
const SENSITIVE_AUTOCOMPLETE = new Set(['current-password', 'new-password', 'one-time-code'])

function tokens(s: string): string[] {
  const split = s.normalize('NFKC').replace(/([a-z0-9])([A-Z])/g, '$1 $2').toLowerCase().replace(/[_\-.]/g, ' ')
  return split.match(/[\p{L}\p{N}_]+/gu) ?? []
}

function isField(d: { tag: string }): boolean {
  return d.tag === 'input' || d.tag === 'textarea' || d.tag === 'select'
}

export function detectSensitive(d: Pick<ElementDesc, 'tag' | 'type' | 'autocomplete' | 'name' | 'dom_key' | 'placeholder' | 'label'>): boolean {
  if (d.type === 'password') return true
  const ac = d.autocomplete.toLowerCase()
  if (ac.startsWith('cc-') || SENSITIVE_AUTOCOMPLETE.has(ac)) return true
  if (!isField(d)) return false
  const text = ` ${tokens([d.name, d.dom_key, d.placeholder, d.label].join(' ')).join(' ')} `
  if (tokens(text).some((t) => SENSITIVE_TOKENS.has(t))) return true
  return SENSITIVE_PHRASES.some((p) => text.includes(` ${p} `))
}

export function preimage(d: Pick<ElementDesc, 'tag' | 'type' | 'role' | 'label' | 'href'>): string {
  return `${d.tag}|${d.type}|${d.role}|${d.label}|${d.href}`
}

function textOf(el: Element | null): string {
  return el?.textContent ?? ''
}

function computeLabel(el: Element, doc: Document): string {
  const tag = el.tagName.toLowerCase()
  const candidates: Array<() => string> = [
    () => el.getAttribute('aria-label') ?? '',
    () => {
      const ids = (el.getAttribute('aria-labelledby') ?? '').split(/\s+/).filter(Boolean)
      return ids.map((id) => textOf(doc.getElementById(id))).join(' ')
    },
    () => {
      const labels = (el as HTMLInputElement).labels
      return labels ? Array.from(labels).map((l) => l.textContent ?? '').join(' ') : ''
    },
    // textContent of a field would leak a textarea's content / every <option>, so only non-fields.
    () => (isField({ tag }) ? '' : el.textContent ?? ''),
    () => {
      const type = (el as HTMLInputElement).type
      // Button-like inputs show their value as caption; it is the control's label, not user data.
      return tag === 'input' && (type === 'submit' || type === 'button' || type === 'reset')
        ? (el as HTMLInputElement).value
        : ''
    },
    () => el.getAttribute('placeholder') ?? '',
    () => el.getAttribute('title') ?? '',
    () => el.querySelector('img[alt]')?.getAttribute('alt') ?? '',
    // A select hidden behind a widget: the widget shows its name (placeholder or current text).
    () => {
      if (tag !== 'select') return ''
      const hidden = el.getAttribute('aria-hidden') === 'true' || el.hasAttribute('hidden') || (el as HTMLElement).style?.display === 'none'
      if (!hidden) return ''
      // select2 / chosen read the widget's prompt from data-placeholder.
      const ph = el.getAttribute('data-placeholder')
      if (ph) return ph
      const sib = el.nextElementSibling
      if (!sib) return ''
      const box = sib.querySelector('input[placeholder]')
      return box?.getAttribute('placeholder') || (sib.textContent ?? '')
    },
  ]
  for (const get of candidates) {
    const label = normalizeLabel(get(), 80)
    if (label) return label
  }
  return ''
}

function dataHint(el: Element): string {
  const parts: string[] = []
  for (const attr of Array.from(el.attributes)) {
    if (attr.name.startsWith('data-')) parts.push(`${attr.name}=${attr.value}`)
  }
  return normalizeLabel(parts.join(' '), 120)
}

// Describes one element in the wire shape (minus `ref`). Also used by the executor to recompute
// the preimage right before acting.
function hasValue(el: Element, tag: string, type: string): boolean {
  if (tag === 'textarea') return (el as HTMLTextAreaElement).value !== ''
  if (tag === 'select') return (el as HTMLSelectElement).selectedIndex > 0
  if (tag !== 'input') return false
  if (type === 'checkbox' || type === 'radio') return (el as HTMLInputElement).checked
  return FILL_TYPES.has(type) && (el as HTMLInputElement).value !== ''
}

function isOn(el: Element, tag: string, type: string): boolean {
  if (tag === 'input' && (type === 'checkbox' || type === 'radio')) return (el as HTMLInputElement).checked
  return ['aria-checked', 'aria-pressed', 'aria-selected'].some((a) => el.getAttribute(a) === 'true')
}

const FILL_TYPES = new Set([
  '', 'text', 'search', 'email', 'tel', 'url', 'number', 'date', 'month', 'week', 'time', 'datetime-local',
])

// A form's method/action read from its ATTRIBUTES. The `form.method` / `form.action` properties
// are clobbered by any control named "method" / "action" inside the form (e.g. a shop's
// <button name="action" value="add">): Chrome then returns that element, not a string, and the
// whole snapshot threw. Same values as the properties otherwise (HTML form-submission defaults).
function formMethod(form: HTMLFormElement): string {
  const m = (form.getAttribute('method') ?? '').trim().toLowerCase()
  return m === 'post' || m === 'dialog' ? m : 'get'
}

function formAction(form: HTMLFormElement, doc: Document): string {
  const raw = form.getAttribute('action')
  if (raw === null || raw.trim() === '') return doc.URL
  try {
    return new URL(raw.trim(), form.baseURI || doc.baseURI).href
  } catch {
    return ''
  }
}

export function describe(el: Element, doc: Document, opts: DescribeOptions = {}): ElementDesc {
  const tag = el.tagName.toLowerCase()
  const isAnchor = tag === 'a'
  const typed = tag === 'input' || tag === 'button'
  const form = el.closest('form')
  const slider = opts.sliders === true && isSlider(el)
  const label = slider ? sliderLabel(el, doc) : computeLabel(el, doc)
  const base = {
    tag: normalizeLabel(tag, 16),
    type: typed ? normalizeLabel((el as HTMLInputElement).type ?? '', 32) : '',
    role: normalizeLabel(el.getAttribute('role') ?? '', 32),
    label,
    name: normalizeLabel(el.getAttribute('name') ?? '', 80),
    dom_key: normalizeLabel(el.id ?? '', 80),
    placeholder: normalizeLabel(el.getAttribute('placeholder') ?? '', 80),
    autocomplete: normalizeLabel(el.getAttribute('autocomplete') ?? '', 64),
  }
  const sensitive = detectSensitive(base)
  const red = opts.redact === true
  const url = (u: string): string => (red ? redactUrl(u) : u)
  if (red) {
    // Masked deterministically here, so the executor's re-describe yields the same preimage.
    base.label = maskSecretLike(base.label)
    base.name = maskSecretLike(base.name)
    base.dom_key = maskSecretLike(base.dom_key)
    base.placeholder = maskSecretLike(base.placeholder)
  }
  const out: ElementDesc = {
    ...base,
    href: isAnchor ? cleanUrl(url((el as HTMLAnchorElement).href), 512) : '',
    target_blank: isAnchor && (el as HTMLAnchorElement).target === '_blank',
    in_form: form !== null,
    form_method: form ? normalizeLabel(formMethod(form), 8) : '',
    form_action: form ? cleanUrl(url(formAction(form, doc)), 512) : '',
    data_hint: red ? maskSecretLike(dataHint(el)) : dataHint(el),
    sensitive,
    disabled: el.matches(':disabled'),
    has_value: !sensitive && hasValue(el, tag, base.type),
    options:
      tag === 'select'
        ? Array.from((el as HTMLSelectElement).options)
            .slice(0, opts.maxOptions ?? OPTIONS_MAX)
            .map((o) => ({ value: normalizeLabel(o.value, 80), label: normalizeLabel(o.text, 80) }))
        : [],
  }
  if (opts.sliders === true && !sensitive && isOn(el, tag, base.type)) out.on = true
  if (opts.sliders === true && tag === 'select' && (el as HTMLSelectElement).multiple) out.multiple = true
  if (slider) {
    out.disabled = out.disabled || el.getAttribute('aria-disabled') === 'true'
    if (!sensitive) out.range = sliderRange(el)
  }
  return out
}

function excludedRoots(exclude: ExcludeInput): Element[] {
  const list = Array.isArray(exclude) ? exclude : [exclude]
  return list.filter((e): e is Element => !!e)
}

function isHidden(el: Element, win: Window, cache: WeakMap<Element, boolean>, deep = false): boolean {
  if (el.closest('[hidden]') || el.closest('[aria-hidden="true"]')) return true
  if (el.tagName === 'INPUT' && (el as HTMLInputElement).type === 'hidden') return true
  for (let n: Element | null = el; n; n = n.parentElement) {
    let hidden = cache.get(n)
    if (hidden === undefined) {
      const cs = (n.ownerDocument.defaultView ?? win).getComputedStyle(n)
      hidden = cs.display === 'none' || cs.visibility === 'hidden'
      cache.set(n, hidden)
    }
    if (hidden) return true
  }
  if (!deep) return false
  // Continue above the element's root: a shadow host, or the <iframe> element in the parent doc.
  const root = el.getRootNode()
  // nodeType 11 = DocumentFragment, i.e. a ShadowRoot (realm-independent, unlike instanceof).
  if (root.nodeType === 11 && (root as ShadowRoot).host) {
    return isHidden((root as ShadowRoot).host, win, cache, true)
  }
  const frameEl = el.ownerDocument.defaultView?.frameElement
  return frameEl ? isHidden(frameEl, win, cache, true) : false
}

// A shadow element is excluded when any shadow host on its chain is inside an excluded root.
function excludedHost(el: Element, r: Element): boolean {
  let root = el.getRootNode()
  while (root.nodeType === 11 && (root as ShadowRoot).host) {
    const host = (root as ShadowRoot).host
    if (r.contains(host)) return true
    root = host.getRootNode()
  }
  return false
}

interface Scope {
  root: Document | ShadowRoot
  doc: Document
  frame: number
  inShadow: boolean
}

// Document order: the top document, then each open shadow root / same-origin frame found under it
// (depth-first). Closed shadow roots and cross-origin frames are never entered.
function scopes(doc: Document): Scope[] {
  const out: Scope[] = []
  let frames = 0
  const visit = (root: Document | ShadowRoot, d: Document, frame: number, inShadow: boolean): void => {
    out.push({ root, doc: d, frame, inShadow })
    for (const host of Array.from(root.querySelectorAll('*'))) {
      const sr = (host as HTMLElement).shadowRoot
      if (sr) visit(sr, d, frame, true)
      if (host.tagName === 'IFRAME' || host.tagName === 'FRAME') {
        let child: Document | null = null
        try {
          // Same-origin only: browsers return null (or throw) for a cross-origin or sandboxed frame.
          // about:blank / srcdoc frames inherit the parent's origin and are readable.
          child = (host as HTMLIFrameElement).contentDocument
        } catch {
          child = null
        }
        if (child) visit(child, child, ++frames, false)
      }
    }
  }
  visit(doc, doc, 0, false)
  return out
}

function size(d: ElementDesc): number {
  let n = d.tag.length + d.type.length + d.role.length + d.label.length + d.name.length + d.dom_key.length
  n += d.placeholder.length + d.autocomplete.length + d.href.length + d.form_method.length + d.form_action.length
  n += d.data_hint.length
  for (const o of d.options) n += o.value.length + o.label.length
  return n
}

export function takeSnapshot(
  doc: Document,
  opts: SnapshotOptions = {},
): { payload: DomSnapshot; registry: Registry } {
  const { maxElements = 400, maxChars = 48000 } = opts
  const win = doc.defaultView as Window
  const roots = excludedRoots(opts.exclude)
  const cache = new WeakMap<Element, boolean>()
  const elements: DomElement[] = []
  const registry: Registry = new Map()
  let chars = 0
  let truncated = false

  const deep = opts.deep === true
  const menus = opts.menus === true
  const widgets = opts.widgets === true
  let menuLinks = 0
  const dopts: DescribeOptions = { redact: opts.redact === true, ...(widgets ? { maxOptions: OPTIONS_MAX_WIDE, sliders: true } : {}) }
  const selector = widgets ? `${CANDIDATES}, a:not([href]), ${SLIDER}` : CANDIDATES
  const list: Scope[] = deep ? scopes(doc) : [{ root: doc, doc, frame: 0, inShadow: false }]
  outer: for (const scope of list) {
    for (const el of Array.from(scope.root.querySelectorAll(selector))) {
      if (roots.some((r) => r.contains(el) || (deep && excludedHost(el, r)))) continue
      if (el.closest(`[${OVERLAY_ATTR}]`)) continue
      if (el.tagName === 'A' && !el.hasAttribute('href') && !isScriptLink(el, win)) continue
      if (widgets && isWidgetSelect(el, win, cache, deep)) {
        // listed: the page hides it only because a widget draws it
      } else if (isHidden(el, win, cache, deep)) {
        // A closed submenu's links stay in document order, next to the menu item that opens them,
        // so a capped render never cuts them off at the end of a long page.
        if (!(menus && menuLinks < MENU_LINKS_MAX && isMenuLink(el))) continue
        menuLinks += 1
      }

      const desc = describe(el, scope.doc, dopts)
      const cost = size(desc)
      if (elements.length >= maxElements || chars + cost > maxChars) {
        truncated = true
        break outer
      }
      chars += cost
      const ref = `e${elements.length + 1}`
      elements.push(deep ? { ref, ...desc, frame: scope.frame, in_shadow: scope.inShadow } : { ref, ...desc })
      registry.set(ref, { el: new WeakRef(el), preimage: preimage(desc) })
    }
  }

  const { origin, pathname, hash } = win.location
  const pageUrl = origin + pathname + hash
  return {
    payload: {
      origin,
      url: opts.redact ? redactUrl(pageUrl) : pageUrl,
      title: normalizeLabel(doc.title, 200),
      truncated,
      elements,
    },
    registry,
  }
}
