// Page Model v2 (plan §3.4 + page-aware planner): what the extension tells the server about the
// page beyond its controls, so questions about the page ("how much is this book?", "when is this
// contest?") can be answered from the page itself.
//
//   page_type  coarse heuristic        regions  landmarks (elements point at one by index)
//   main_text  ≤ 24 sections, ≤ 6000 chars total, query-biased, PII-masked
//   facts      ≤ 20 {kind,label,value}: JSON-LD, <time>, itemprop price, <dl>, 2-col tables, breadcrumb
//   selection  what the user highlighted, ≤ 500 chars
//
// Never read: form-control values, hidden or visually-hidden text, scripts/styles, other-origin
// frames. All text goes through maskPii. The server treats every field as untrusted data.
import type { DomSnapshot, Registry } from '../../widget/src/dom-snapshot'
import { maskPii } from './pii'
import { cut } from './text'

export const MAX_SECTIONS = 24
export const MAIN_TEXT_MAX_CHARS = 6000
export const MAX_FACTS = 20
export const MAX_REGIONS = 30
export const SELECTION_MAX_CHARS = 500
const LEAD_MAX = 600
const WINDOW = 1000
const PLAIN_WINDOW = 400 // a section that shares no word with the question
const MIN_SECTIONS = 10 // read at least this many, even when only a few match
const ALT_MAX = 400

export interface Region {
  role: string
  label: string
  unsupported: boolean
}
export interface Section {
  id: string
  heading: string
  text: string
}
export interface Fact {
  kind: string
  label: string
  value: string
}
export interface PageModel {
  v: 2
  page_type: string
  regions: Region[]
  main_text: Section[]
  facts: Fact[]
  selection: string
}
export type SnapshotV2 = Omit<DomSnapshot, 'elements'> & PageModel & { elements: Array<DomSnapshot['elements'][number] & { region: number }> }

export interface PageModelOptions {
  query?: string
  userTexts?: string[]
  // false = the user turned page reading off for this site: structure only, no text/facts/selection
  text?: boolean
  challenge?: boolean
}

// Icon fonts put private-use characters in the text (a map's toolbar was 30 of them): not words.
const ws = (s: string): string => s.replace(/[\ue000-\uf8ff\s]+/g, ' ').trim()
const cap = (s: string, n: number): string => (s.length > n ? cut(s, 0, n - 1).trimEnd() + '…' : s)

// ── visibility ───────────────────────────────────────────────────────────────

function makeVisible(win: Window): (el: Element) => boolean {
  const cache = new WeakMap<Element, boolean>()
  const hiddenSelf = (el: Element): boolean => {
    if (el.hasAttribute('hidden') || el.getAttribute('aria-hidden') === 'true') return true
    const cs = (el.ownerDocument.defaultView ?? win).getComputedStyle(el)
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0' || cs.fontSize === '0px') return true
    if (/rect\(0(px)?,? ?0(px)?,? ?0(px)?,? ?0(px)?\)/.test(cs.clip) || /inset\(50%\)/.test(cs.clipPath)) return true
    if ((cs.position === 'absolute' || cs.position === 'fixed') &&
        (parseFloat(cs.left) < -999 || parseFloat(cs.top) < -999 || parseFloat(cs.textIndent) < -999)) return true
    return false
  }
  return (el: Element): boolean => {
    for (let n: Element | null = el; n; n = n.parentElement) {
      let h = cache.get(n)
      if (h === undefined) {
        h = hiddenSelf(n)
        cache.set(n, h)
      }
      if (h) return false
    }
    return true
  }
}

// ── regions ──────────────────────────────────────────────────────────────────

const REGION_SEL = [
  'header', 'nav', 'main', 'aside', 'footer', 'dialog', 'iframe', 'form[aria-label]', 'form[aria-labelledby]',
  'section[aria-label]', 'section[aria-labelledby]',
  '[role=banner]', '[role=navigation]', '[role=main]', '[role=complementary]', '[role=contentinfo]',
  '[role=search]', '[role=dialog]', '[role=region][aria-label]',
].join(',')

function regionRole(el: Element): string {
  const r = el.getAttribute('role')
  if (r && ['banner', 'navigation', 'main', 'complementary', 'contentinfo', 'search', 'dialog', 'region'].includes(r)) return r
  switch (el.tagName.toLowerCase()) {
    case 'header': return 'banner'
    case 'nav': return 'navigation'
    case 'main': return 'main'
    case 'aside': return 'complementary'
    case 'footer': return 'contentinfo'
    case 'dialog': return 'dialog'
    case 'iframe': return 'iframe'
    case 'form': return 'form'
    default: return 'region'
  }
}

function accessibleLabel(el: Element): string {
  const by = el.getAttribute('aria-labelledby')
  if (by) {
    const t = by.split(/\s+/).map((id) => el.ownerDocument.getElementById(id)?.textContent ?? '').join(' ')
    if (ws(t)) return ws(t)
  }
  return ws(el.getAttribute('aria-label') ?? el.getAttribute('title') ?? '')
}

function frameReadable(f: HTMLIFrameElement): boolean {
  try {
    return !!f.contentDocument
  } catch {
    return false
  }
}

function buildRegions(doc: Document, visible: (el: Element) => boolean, userTexts: string[]): { regions: Region[]; nodes: Element[] } {
  const nodes: Element[] = []
  const regions: Region[] = []
  for (const el of Array.from(doc.querySelectorAll(REGION_SEL))) {
    if (regions.length >= MAX_REGIONS) break
    if (!visible(el)) continue
    const role = regionRole(el)
    const unsupported = role === 'iframe' && !frameReadable(el as HTMLIFrameElement)
    nodes.push(el)
    regions.push({ role, label: cap(maskPii(accessibleLabel(el), userTexts), 80), unsupported })
  }
  return { regions, nodes }
}

// Innermost region holding the element (regions are in document order, so the last match wins).
function regionOf(el: Element, nodes: Element[]): number {
  let host: Element = el
  for (;;) {
    const root = host.getRootNode()
    if (root.nodeType === 11 && (root as ShadowRoot).host) host = (root as ShadowRoot).host
    else if (host.ownerDocument.defaultView?.frameElement) host = host.ownerDocument.defaultView.frameElement
    else break
  }
  let found = -1
  nodes.forEach((n, i) => {
    if (n === host || n.contains(host)) found = i
  })
  return found
}

// ── main text ────────────────────────────────────────────────────────────────

const SKIP = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'SVG', 'CANVAS', 'INPUT', 'TEXTAREA', 'SELECT', 'OPTION', 'BUTTON', 'IFRAME', 'OBJECT'])
const CHROME = new Set(['NAV', 'HEADER', 'FOOTER', 'ASIDE'])
const BLOCK = /^(P|DIV|LI|TR|TD|TH|DD|DT|SECTION|ARTICLE|BLOCKQUOTE|PRE|FIGCAPTION|H[1-6]|UL|OL|TABLE|BR)$/

interface RawSection {
  heading: string
  text: string
}

// A data table (it has a caption or header cells; layout tables have neither) is its own section,
// named by its caption or its column headers. Without this a results table with no heading above
// it was read as part of whatever heading came before it in the page (live: a filtered problem
// list read as the sidebar's "Hot problems").
const TABLE_HEADING_MAX = 120
function dataTableHeading(table: Element): string {
  const caption = table.querySelector(':scope > caption')
  if (caption && ws(caption.textContent ?? '')) return ws(caption.textContent ?? '').slice(0, TABLE_HEADING_MAX)
  const head = table.querySelector(':scope > thead > tr, :scope > tbody > tr:first-child, :scope > tr:first-child')
  const cells = head ? Array.from(head.children).filter((c) => c.tagName.toUpperCase() === 'TH') : []
  const names = cells.map((c) => ws(c.textContent ?? '')).filter(Boolean)
  return names.length ? (TABLE_PREFIX + names.join(' | ')).slice(0, TABLE_HEADING_MAX) : ''
}
const TABLE_PREFIX = 'Table: '
// A table's rows are read from the top (the first results are the ones the page ranks first), with
// more room than a text window: a window around a matching word dropped the first rows.
const TABLE_WINDOW = 2000

function collectSections(doc: Document, visible: (el: Element) => boolean): RawSection[] {
  const root = doc.querySelector('main, [role=main]') ?? doc.body
  if (!root) return []
  const inMain = root !== doc.body
  const out: RawSection[] = []
  let cur: RawSection = { heading: '', text: '' }
  const push = (): void => {
    const text = ws(cur.text)
    if (text || cur.heading) out.push({ heading: cur.heading, text })
  }
  const walk = (node: Node): void => {
    if (node.nodeType === 3) {
      cur.text += node.textContent ?? ''
      return
    }
    if (node.nodeType !== 1) return
    const el = node as Element
    if (SKIP.has(el.tagName.toUpperCase())) return
    if (!inMain && CHROME.has(el.tagName.toUpperCase())) return
    if (el.tagName.toUpperCase() === 'IMG') {
      // Some sites draw their results as images with the content in alt. An image inside a link only
      // repeats the link, so it would waste the budget.
      const alt = ws(el.getAttribute('alt') ?? '')
      if (alt.length >= 4 && !el.closest('a') && visible(el) && !cur.text.includes(alt)) cur.text += ` ${cap(alt, ALT_MAX)} `
      return
    }
    const role = el.getAttribute('role')
    if (!inMain && (role === 'navigation' || role === 'banner' || role === 'contentinfo')) return
    if (el.getAttribute('contenteditable') === 'true') return
    if (!visible(el)) return
    // A filter group's <summary> / <legend> names what follows ("Thương hiệu", "Khoảng giá"):
    // treat it as a heading so the group becomes its own rankable section. A closed <details>
    // is still read — the user can open it, and its options are part of the page.
    if (/^(H[1-6]|SUMMARY|LEGEND)$/.test(el.tagName.toUpperCase())) {
      push()
      cur = { heading: ws(el.textContent ?? ''), text: '' }
      return
    }
    if (el.tagName.toUpperCase() === 'TABLE') {
      const name = dataTableHeading(el)
      if (name) {
        const before = cur.heading
        push()
        cur = { heading: name, text: '' }
        for (const c of Array.from(el.childNodes)) walk(c)
        push()
        cur = { heading: before, text: '' } // text after the table belongs to the heading above it
        return
      }
    }
    const block = BLOCK.test(el.tagName.toUpperCase())
    if (block) cur.text += ' '
    for (const c of Array.from(el.childNodes)) walk(c)
    if (block) cur.text += ' '
  }
  walk(root)
  push()
  return mergeHeadlines(out.filter((s) => s.text || s.heading))
}

// A news front page or a listing is a run of headings with no text under them (each headline is
// an <h3> inside a link). Kept apart, every headline costs one of the 12 section slots and the
// model sees a handful; joined, one section carries the whole run.
function mergeHeadlines(raw: RawSection[]): RawSection[] {
  const out: RawSection[] = []
  let run: string[] = []
  const flush = (): void => {
    if (run.length === 1) out.push({ heading: run[0], text: '' })
    else if (run.length > 1) out.push({ heading: run[0], text: run.slice(1).join(' · ') })
    run = []
  }
  for (const s of raw) {
    if (!s.text && s.heading) {
      run.push(s.heading)
      continue
    }
    flush()
    out.push(s)
  }
  flush()
  return out
}

// Site-wide bits outside <main>: hotline, opening hours, support links live in the header or footer.
// One capped section placed LAST: on a long page selectSections keeps it only when it matches the
// question ("how do I contact support?"), so navigation chrome never crowds out the page itself.
export const CHROME_HEADING = 'Header / footer'
const CHROME_MAX = 400

function collectChrome(doc: Document, visible: (el: Element) => boolean): RawSection | null {
  const main = doc.querySelector('main, [role=main]')
  if (!main || !doc.body) return null // no <main>: collectSections already read the whole body
  // Every block OUTSIDE <main>, in page order: a top bar (hotline), the header, the footer.
  const parts: string[] = []
  const walk = (parent: Element): void => {
    for (const el of Array.from(parent.children)) {
      if (el === main) continue
      if (el.contains(main)) {
        walk(el)
        continue
      }
      if (SKIP.has(el.tagName.toUpperCase()) || !visible(el)) continue
      const txt = ws(el.textContent ?? '')
      if (txt) parts.push(txt)
    }
  }
  walk(doc.body)
  const text = cap(parts.join(' · '), CHROME_MAX)
  return text ? { heading: CHROME_HEADING, text } : null
}

function fold(s: string): string {
  return s.normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase()
}

const STOP = new Set(['the', 'a', 'an', 'of', 'is', 'are', 'what', 'how', 'much', 'does', 'do', 'to', 'in', 'on', 'for', 'this',
  'that', 'and', 'or', 'me', 'my', 'it', 'cai', 'nay', 'la', 'gi', 'bao', 'nhieu', 'co', 'khong', 'cua', 'va', 'cho', 'toi'])

function queryTokens(q: string): string[] {
  return [...new Set(fold(q).split(/[^\p{L}\p{N}]+/u).filter((t) => t.length >= 2 && !STOP.has(t)))]
}

function score(sec: RawSection, toks: string[]): number {
  if (!toks.length) return 0
  const h = fold(sec.heading)
  const t = fold(sec.text)
  return toks.reduce((acc, k) => acc + (h.includes(k) ? 3 : 0) + (t.includes(k) ? 1 : 0), 0)
}

// The part of a long text around the first query hit (or its start).
function windowOf(text: string, toks: string[], size: number): string {
  if (text.length <= size) return text
  const f = fold(text)
  let at = -1
  for (const k of toks) {
    const i = f.indexOf(k)
    if (i >= 0 && (at < 0 || i < at)) at = i
  }
  if (at < 0) return cap(text, size)
  const start = Math.max(0, Math.min(at - Math.floor(size / 3), text.length - size))
  return (start > 0 ? '…' : '') + cut(text, start, start + size - 2).trim() + (start + size - 2 < text.length ? '…' : '')
}

function withChrome(raw: RawSection[], chrome: RawSection | null): RawSection[] {
  return chrome ? [...raw, chrome] : raw
}

export function selectSections(raw: RawSection[], query: string): Section[] {
  const toks = queryTokens(query)
  const total = raw.reduce((n, s) => n + s.text.length, 0)
  let chosen: Array<{ i: number; heading: string; text: string }>
  if (raw.length <= MAX_SECTIONS && total <= MAIN_TEXT_MAX_CHARS) {
    chosen = raw.map((s, i) => ({ i, heading: s.heading, text: s.text }))
  } else {
    chosen = []
    let used = 0
    const take = (i: number, size: number): void => {
      if (chosen.length >= MAX_SECTIONS || chosen.some((c) => c.i === i)) return
      const room = MAIN_TEXT_MAX_CHARS - used
      if (room < 40) return
      const text = raw[i].heading.startsWith(TABLE_PREFIX)
        ? cap(raw[i].text, Math.min(Math.max(size, TABLE_WINDOW), room))
        : windowOf(raw[i].text, toks, Math.min(size, room))
      chosen.push({ i, heading: raw[i].heading, text })
      used += text.length
    }
    if (raw.length) take(0, LEAD_MAX) // the lead (what the page is) always survives
    const ranked = raw.map((s, i) => ({ i, sc: score(s, toks) })).filter((x) => x.i !== 0)
      .sort((a, b) => b.sc - a.sc || a.i - b.i)
    // No section shares a word with the question (it is in another language than the page, or it
    // is about the page as a whole: "summarize this"): read the page in order, as far as the
    // budget goes, instead of stopping after the first few sections.
    const anyHit = ranked.some((x) => x.sc > 0)
    for (const { i, sc } of ranked) {
      if (anyHit && sc === 0 && chosen.length >= MIN_SECTIONS) break
      take(i, sc > 0 ? WINDOW : PLAIN_WINDOW)
    }
    chosen.sort((a, b) => a.i - b.i)
  }
  return chosen.slice(0, MAX_SECTIONS).map((c, k) => ({ id: `s${k + 1}`, heading: cap(c.heading, 120), text: c.text }))
}

// ── facts ────────────────────────────────────────────────────────────────────

function asList(x: unknown): unknown[] {
  return Array.isArray(x) ? x : x === undefined || x === null ? [] : [x]
}
function str(x: unknown): string {
  if (typeof x === 'string' || typeof x === 'number') return String(x)
  if (x && typeof x === 'object' && 'name' in x) return str((x as { name: unknown }).name)
  return ''
}

function jsonLdFacts(doc: Document): Fact[] {
  const out: Fact[] = []
  for (const s of Array.from(doc.querySelectorAll('script[type="application/ld+json"]'))) {
    let data: unknown
    try {
      data = JSON.parse(s.textContent ?? '')
    } catch {
      continue
    }
    const items = asList(data).flatMap((d) => (d && typeof d === 'object' && '@graph' in d ? asList((d as { '@graph': unknown })['@graph']) : [d]))
    for (const it of items) {
      if (!it || typeof it !== 'object') continue
      const o = it as Record<string, unknown>
      const types = asList(o['@type']).map(String)
      const name = str(o.name ?? o.headline)
      if (types.includes('Product')) {
        out.push({ kind: 'product', label: 'name', value: name })
        for (const off of asList(o.offers)) {
          const of = off as Record<string, unknown>
          const price = str(of?.price ?? of?.lowPrice)
          if (price) out.push({ kind: 'price', label: name, value: `${price} ${str(of?.priceCurrency)}`.trim() })
          const av = str(of?.availability).replace(/^https?:\/\/schema\.org\//, '')
          if (av) out.push({ kind: 'other', label: 'availability', value: av })
        }
        const rating = o.aggregateRating as Record<string, unknown> | undefined
        if (rating?.ratingValue) out.push({ kind: 'rating', label: name, value: `${str(rating.ratingValue)}/${str(rating.bestRating) || '5'}` })
      } else if (types.some((t) => /Event$/.test(t))) {
        out.push({ kind: 'event', label: 'name', value: name })
        if (o.startDate) out.push({ kind: 'date', label: 'starts', value: str(o.startDate) })
        if (o.endDate) out.push({ kind: 'date', label: 'ends', value: str(o.endDate) })
        const loc = o.location as Record<string, unknown> | undefined
        if (loc) out.push({ kind: 'event', label: 'location', value: str(loc.name) || str(loc.address) })
      } else if (types.some((t) => /Article|BlogPosting|NewsArticle/.test(t))) {
        out.push({ kind: 'article', label: 'headline', value: name })
        if (o.datePublished) out.push({ kind: 'date', label: 'published', value: str(o.datePublished) })
        const author = asList(o.author).map(str).filter(Boolean).join(', ')
        if (author) out.push({ kind: 'article', label: 'author', value: author })
      }
    }
  }
  return out
}

function nearestLabel(el: Element): string {
  const own = ws(el.getAttribute('aria-label') ?? '')
  if (own) return own
  for (let n: Element | null = el.parentElement; n && n !== el.ownerDocument.body; n = n.parentElement) {
    const h = n.querySelector('h1, h2, h3, h4, dt, th, label, strong, b')
    if (h && h !== el && ws(h.textContent ?? '')) return ws(h.textContent ?? '')
  }
  return ''
}

function domFacts(doc: Document, visible: (el: Element) => boolean): Fact[] {
  const out: Fact[] = []
  for (const t of Array.from(doc.querySelectorAll('time[datetime]'))) {
    if (!visible(t)) continue
    const text = ws(t.textContent ?? '')
    const dt = t.getAttribute('datetime') ?? ''
    out.push({ kind: 'date', label: nearestLabel(t), value: text && text !== dt ? `${dt} (${text})` : dt })
  }
  for (const p of Array.from(doc.querySelectorAll('[itemprop=price]'))) {
    const v = p.getAttribute('content') ?? ws(p.textContent ?? '')
    const cur = doc.querySelector('[itemprop=priceCurrency]')?.getAttribute('content') ?? ''
    if (v) out.push({ kind: 'price', label: nearestLabel(p), value: `${v} ${cur}`.trim() })
  }
  for (const dl of Array.from(doc.querySelectorAll('dl'))) {
    if (!visible(dl)) continue
    for (const dt of Array.from(dl.querySelectorAll(':scope > dt, :scope > div > dt'))) {
      const dd = dt.nextElementSibling
      if (dd?.tagName === 'DD') out.push({ kind: 'kv', label: ws(dt.textContent ?? ''), value: ws(dd.textContent ?? '') })
    }
  }
  for (const table of Array.from(doc.querySelectorAll('table'))) {
    if (!visible(table)) continue
    let n = 0
    for (const tr of Array.from(table.querySelectorAll('tr'))) {
      const cells = Array.from(tr.children)
      if (cells.length === 2 && n < 10) {
        const [k, v] = cells.map((c) => ws(c.textContent ?? ''))
        if (k && v && k.length <= 60) {
          out.push({ kind: 'kv', label: k, value: v })
          n++
        }
      }
    }
  }
  const crumb = doc.querySelector('nav[aria-label*="breadcrumb" i], .breadcrumb, [class*="breadcrumb"] ol, ol.breadcrumb')
  if (crumb && visible(crumb)) {
    const items = Array.from(crumb.querySelectorAll('li, a')).map((x) => ws(x.textContent ?? '')).filter(Boolean)
    const uniq = items.filter((x, i) => items.indexOf(x) === i)
    if (uniq.length) out.push({ kind: 'breadcrumb', label: '', value: uniq.join(' › ') })
  }
  return out
}

function buildFacts(doc: Document, visible: (el: Element) => boolean, userTexts: string[]): Fact[] {
  const seen = new Set<string>()
  const out: Fact[] = []
  for (const f of [...jsonLdFacts(doc), ...domFacts(doc, visible)]) {
    const value = cap(maskPii(ws(f.value), userTexts), 200)
    const label = cap(maskPii(ws(f.label), userTexts), 80)
    const key = `${f.kind}|${label}|${value}`
    if (!value || seen.has(key)) continue
    seen.add(key)
    out.push({ kind: f.kind, label, value })
    if (out.length >= MAX_FACTS) break
  }
  return out
}

// ── page type ────────────────────────────────────────────────────────────────

const PRICE = /([$€£¥₫]\s?\d|\d[\d.,]*\s?(đ|₫|vnđ|vnd|usd|eur)\b)/i

export function pageType(doc: Document, visible: (el: Element) => boolean, facts: Fact[], challenge: boolean): string {
  if (challenge) return 'challenge'
  const title = fold(doc.title + ' ' + (doc.querySelector('h1')?.textContent ?? ''))
  if (/\b404\b|not found|khong tim thay|page doesn.?t exist/.test(title)) return 'error'
  const visiblePw = Array.from(doc.querySelectorAll('input[type=password]')).some(visible)
  if (visiblePw) return 'login'
  const url = fold(doc.location?.href ?? '')
  if (/checkout|payment|thanh-?toan/.test(url) || /\b(checkout|payment)\b|thanh toan/.test(title)) return 'checkout'
  if (facts.some((f) => f.kind === 'product')) return 'product'
  const cards = doc.querySelectorAll('article, li, [class*="card"], [class*="product"]')
  const priced = Array.from(cards).filter((c) => PRICE.test(c.textContent ?? '') && c.querySelector('a')).length
  if (priced >= 4) return 'listing'
  const body = doc.body?.textContent ?? ''
  const buy = Array.from(doc.querySelectorAll('button, input[type=submit], a')).some((b) =>
    /add to (cart|basket)|buy now|th[eê]m v[aà]o gi[oỏ]|mua ngay/i.test(b.textContent ?? (b as HTMLInputElement).value ?? ''))
  if (buy && PRICE.test(body)) return 'product'
  if (facts.some((f) => f.kind === 'article') || (doc.querySelector('article') && ws(doc.querySelector('article')?.textContent ?? '').length > 1200)) return 'article'
  if (doc.querySelector('[role=search], input[type=search]') && /[?&](q|query|search|s)=/.test(doc.location?.search ?? '')) return 'search'
  if (doc.querySelectorAll('a[href]').length >= 30 && doc.querySelectorAll('[rel=next], .pagination, .pager, nav[aria-label*="pag" i]').length) return 'listing'
  const forms = Array.from(doc.querySelectorAll('form')).filter((f) => f.querySelectorAll('input:not([type=hidden]), textarea, select').length >= 3)
  if (forms.length) return 'form'
  return 'other'
}

// How much the page itself says (its header and footer are there before its content is).
export function contentChars(m: PageModel): number {
  return m.main_text.reduce((n, s) => n + (s.heading === CHROME_HEADING ? 0 : s.text.length + s.heading.length), 0)
}

// ── entry point ──────────────────────────────────────────────────────────────

export function buildPageModel(doc: Document, payload: DomSnapshot, registry: Registry, opts: PageModelOptions = {}): SnapshotV2 {
  const win = doc.defaultView as Window
  const visible = makeVisible(win)
  const userTexts = opts.userTexts ?? (opts.query ? [opts.query] : [])
  const { regions, nodes } = buildRegions(doc, visible, userTexts)
  const readText = opts.text !== false
  const facts = readText ? buildFacts(doc, visible, userTexts) : []
  const main_text = readText
    ? selectSections(withChrome(collectSections(doc, visible), collectChrome(doc, visible)), opts.query ?? '').map((s) => ({
        ...s,
        heading: cap(maskPii(s.heading, userTexts), 120),
        text: maskPii(s.text, userTexts),
      }))
    : []
  // maskPii can lengthen a section slightly ("[phone]"): re-enforce the total cap.
  let total = 0
  for (const s of main_text) {
    const room = MAIN_TEXT_MAX_CHARS - total
    if (s.text.length > room) s.text = room > 1 ? cut(s.text, 0, room - 1) + '…' : ''
    total += s.text.length
  }
  const selRaw = readText ? ws(doc.getSelection?.()?.toString() ?? '') : ''
  const selection = cap(maskPii(selRaw, userTexts), SELECTION_MAX_CHARS)
  const elements = payload.elements.map((e) => {
    const node = registry.get(e.ref)?.el.deref()
    return { ...e, region: node ? regionOf(node, nodes) : -1 }
  })
  return {
    ...payload,
    elements,
    v: 2,
    page_type: pageType(doc, visible, facts, !!opts.challenge),
    regions,
    main_text: main_text.filter((s) => s.text || s.heading),
    facts,
    selection,
  }
}
