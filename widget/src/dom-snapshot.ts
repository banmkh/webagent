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
}

// Marker on the highlight overlay (see dom-actions.ts); the snapshot must never see it.
export const OVERLAY_ATTR = 'data-copilot-overlay'

const CANDIDATES =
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

const FILL_TYPES = new Set([
  '', 'text', 'search', 'email', 'tel', 'url', 'number', 'date', 'month', 'week', 'time', 'datetime-local',
])

export function describe(el: Element, doc: Document): ElementDesc {
  const tag = el.tagName.toLowerCase()
  const isAnchor = tag === 'a'
  const typed = tag === 'input' || tag === 'button'
  const form = el.closest('form')
  const label = computeLabel(el, doc)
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
  return {
    ...base,
    href: isAnchor ? cleanUrl((el as HTMLAnchorElement).href, 512) : '',
    target_blank: isAnchor && (el as HTMLAnchorElement).target === '_blank',
    in_form: form !== null,
    form_method: form ? normalizeLabel(form.method, 8) : '',
    form_action: form ? cleanUrl(form.action, 512) : '',
    data_hint: dataHint(el),
    sensitive,
    disabled: el.matches(':disabled'),
    has_value: !sensitive && hasValue(el, tag, base.type),
    options:
      tag === 'select'
        ? Array.from((el as HTMLSelectElement).options)
            .slice(0, 50)
            .map((o) => ({ value: normalizeLabel(o.value, 80), label: normalizeLabel(o.text, 80) }))
        : [],
  }
}

function excludedRoots(exclude: ExcludeInput): Element[] {
  const list = Array.isArray(exclude) ? exclude : [exclude]
  return list.filter((e): e is Element => !!e)
}

function isHidden(el: Element, win: Window, cache: WeakMap<Element, boolean>): boolean {
  if (el.closest('[hidden]') || el.closest('[aria-hidden="true"]')) return true
  if (el.tagName === 'INPUT' && (el as HTMLInputElement).type === 'hidden') return true
  for (let n: Element | null = el; n; n = n.parentElement) {
    let hidden = cache.get(n)
    if (hidden === undefined) {
      const cs = win.getComputedStyle(n)
      hidden = cs.display === 'none' || cs.visibility === 'hidden'
      cache.set(n, hidden)
    }
    if (hidden) return true
  }
  return false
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

  for (const el of Array.from(doc.querySelectorAll(CANDIDATES))) {
    if (roots.some((r) => r.contains(el))) continue
    if (el.closest(`[${OVERLAY_ATTR}]`)) continue
    if (isHidden(el, win, cache)) continue

    const desc = describe(el, doc)
    const cost = size(desc)
    if (elements.length >= maxElements || chars + cost > maxChars) {
      truncated = true
      break
    }
    chars += cost
    const ref = `e${elements.length + 1}`
    elements.push({ ref, ...desc })
    registry.set(ref, { el: new WeakRef(el), preimage: preimage(desc) })
  }

  const { origin, pathname, hash } = win.location
  return {
    payload: {
      origin,
      url: origin + pathname + hash,
      title: normalizeLabel(doc.title, 200),
      truncated,
      elements,
    },
    registry,
  }
}
