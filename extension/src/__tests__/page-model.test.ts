import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { beforeEach, describe, expect, it } from 'vitest'
import { takeSnapshot } from '../../../widget/src/dom-snapshot'
import { buildPageModel, MAIN_TEXT_MAX_CHARS, MAX_SECTIONS, selectSections } from '../page-model'

function model(html: string, opts: Parameters<typeof buildPageModel>[3] = {}) {
  document.body.innerHTML = html
  const snap = takeSnapshot(document, { deep: true, redact: true })
  return buildPageModel(document, snap.payload, snap.registry, opts)
}

beforeEach(() => {
  document.title = 'Page'
  document.head.innerHTML = ''
  window.getSelection()?.removeAllRanges()
})

const BOOKS = `
<header><a href="/">Books to Scrape</a></header>
<nav aria-label="breadcrumb"><ol class="breadcrumb"><li><a href="/">Home</a></li><li>All products</li></ol></nav>
<main>
  <h1>All products</h1><p>1000 results - showing 1 to 20.</p>
  ${['A Light in the Attic|£51.77', 'Tipping the Velvet|£53.74', 'Soumission|£50.10', 'Sharp Objects|£47.82',
     'Sapiens|£54.23', 'The Requiem Red|£22.65'].map((b) => {
    const [t, p] = b.split('|')
    return `<article class="product_pod"><h3><a href="/c/${t}">${t}</a></h3><p class="price_color">${p}</p><p>In stock</p><button type="button">Add to basket</button></article>`
  }).join('')}
  <ul class="pager"><li class="next"><a href="page-2.html">next</a></li></ul>
</main>
<footer>Copyright</footer>`

describe('page model: structure', () => {
  it('landmark regions and element region index', () => {
    const m = model(BOOKS)
    expect(m.regions.map((r) => r.role)).toEqual(['banner', 'navigation', 'main', 'contentinfo'])
    const next = m.elements.find((e) => e.label === 'next')!
    expect(m.regions[next.region].role).toBe('main')
    const home = m.elements.find((e) => e.label === 'Books to Scrape')!
    expect(m.regions[home.region].role).toBe('banner')
  })

  it('page_type heuristics', () => {
    expect(model(BOOKS).page_type).toBe('listing')
    expect(model('<main><h1>Sign in</h1><form><input name="u"><input type="password" name="p"></form></main>').page_type).toBe('login')
    document.title = '404 Not Found'
    expect(model('<h1>Page not found</h1>').page_type).toBe('error')
    document.title = 'Shirt'
    expect(model('<main><h1>Blue shirt</h1><p>Price $20</p><button>Add to cart</button></main>').page_type).toBe('product')
    expect(model('<p>hello</p>', { challenge: true }).page_type).toBe('challenge')
    expect(model('<main><article><h1>Essay</h1><p>' + 'word '.repeat(400) + '</p></article></main>').page_type).toBe('article')
  })

  it('output matches tests/fixtures/dom_snapshot_v2.json keys', () => {
    const fixture = JSON.parse(readFileSync(resolve(__dirname, '../../../tests/fixtures/dom_snapshot_v2.json'), 'utf8'))
    const m = model(BOOKS)
    for (const k of Object.keys(fixture)) expect(Object.keys(m)).toContain(k)
    expect(Object.keys(m.elements[0])).toEqual(expect.arrayContaining(Object.keys(fixture.elements[0]).filter((k) => k !== 'options' || true)))
    expect(m.v).toBe(2)
  })

  it('cross-origin iframe unsupported region no elements', () => {
    document.body.innerHTML = '<main><p>x</p><iframe title="Reviews" src="https://other.example/w"></iframe></main>'
    const f = document.querySelector('iframe')!
    Object.defineProperty(f, 'contentDocument', { get: () => null }) // what Chrome returns for another origin
    const snap = takeSnapshot(document, { deep: true, redact: true })
    const m = buildPageModel(document, snap.payload, snap.registry)
    const r = m.regions.find((x) => x.role === 'iframe')!
    expect(r).toEqual({ role: 'iframe', label: 'Reviews', unsupported: true })
  })
})

describe('page model: main_text', () => {
  it('a data table is its own section named by its headers; a layout table is not', () => {
    const rows = ['Alpha|Graphs|1.2', 'Beta|Strings|0.8', 'Gamma|Graphs|2.0'].map((r) => `<tr><td>${r.split('|').join('</td><td>')}</td></tr>`).join('')
    const m = model(`<main>
      <h2>Hot problems</h2><ul><li>Sidebar item one</li><li>Sidebar item two</li></ul>
      <table><thead><tr><th>Problem</th><th>Category</th><th>Points</th></tr></thead><tbody>${rows}</tbody></table>
      <p>Showing 3 results</p>
      <table><tr><td>layout cell</td></tr></table>
    </main>`)
    const secs = m.main_text.map((s) => [s.heading, s.text])
    const hot = secs.find(([h]) => h === 'Hot problems')!
    expect(hot[1]).toContain('Sidebar item two')
    expect(hot[1]).not.toContain('Alpha')
    const table = secs.find(([h]) => h === 'Table: Problem | Category | Points')!
    expect(table[1]).toContain('Alpha')
    expect(table[1]).toContain('Gamma')
    expect(table[1]).not.toContain('Showing 3 results')
    expect(JSON.stringify(secs)).toContain('layout cell')
    expect(secs.some(([h]) => h.startsWith('Table:') && h !== 'Table: Problem | Category | Points')).toBe(false)
  })

  it('a long table is read from its first row even when the question matches a late row', () => {
    const raw = [
      { heading: 'Intro', text: 'x '.repeat(400) },
      { heading: 'Table: Problem | Points', text: Array.from({ length: 80 }, (_, i) => `Row${i} 1.${i}`).join(' ') + ' frog' },
      ...Array.from({ length: 12 }, (_, i) => ({ heading: `Other ${i}`, text: 'y '.repeat(200) })),
    ]
    const secs = selectSections(raw, 'frog')
    const t = secs.find((s) => s.heading.startsWith('Table:'))!
    expect(t.text.startsWith('Row0 ')).toBe(true)
    expect(t.text.length).toBeGreaterThan(520)
  })

  it('a table caption names its section', () => {
    const m = model('<main><h2>Schedule</h2><table><caption>Exam dates</caption><tr><th>Day</th></tr><tr><td>Mon</td></tr></table></main>')
    expect(m.main_text.map((s) => s.heading)).toContain('Exam dates')
  })

  it('main_text excludes nav/hidden/script/form controls/visually hidden', () => {
    const m = model(`
      <nav>MENU-TEXT</nav>
      <h2>Visible</h2><p>kept text</p>
      <p hidden>HIDDEN-ATTR</p><p aria-hidden="true">ARIA-HIDDEN</p><p style="display:none">DISPLAY-NONE</p>
      <p style="opacity:0">OPACITY-ZERO</p><p style="font-size:0px">FONT-ZERO</p>
      <p style="position:absolute;left:-10000px">OFF-SCREEN</p>
      <script>SCRIPT-TEXT</script><style>.x{}</style>
      <form><input value="TYPED-VALUE"><textarea>TEXTAREA-TEXT</textarea><select><option>OPTION-TEXT</option></select>
      <button>BUTTON-TEXT</button></form>`)
    const all = JSON.stringify(m.main_text)
    expect(all).toContain('kept text')
    for (const bad of ['MENU-TEXT', 'HIDDEN-ATTR', 'ARIA-HIDDEN', 'DISPLAY-NONE', 'OPACITY-ZERO', 'FONT-ZERO', 'OFF-SCREEN',
      'SCRIPT-TEXT', 'TYPED-VALUE', 'TEXTAREA-TEXT', 'OPTION-TEXT', 'BUTTON-TEXT']) {
      expect([bad, all.includes(bad)]).toEqual([bad, false])
    }
  })

  it(`≤${MAX_SECTIONS} sections ≤${MAIN_TEXT_MAX_CHARS} chars`, () => {
    const html = Array.from({ length: 40 }, (_, i) => `<h2>Heading ${i}</h2><p>${'lorem ipsum '.repeat(40)}</p>`).join('')
    const m = model(`<main>${html}</main>`)
    expect(m.main_text.length).toBeLessThanOrEqual(MAX_SECTIONS)
    expect(m.main_text.reduce((n, s) => n + s.text.length, 0)).toBeLessThanOrEqual(MAIN_TEXT_MAX_CHARS)
    expect(m.main_text.map((s) => s.id)).toEqual(m.main_text.map((_, i) => `s${i + 1}`))
  })

  it('query-biased selection keeps lead', () => {
    const raw = [{ heading: 'Intro', text: 'This is the shop.' }, ...Array.from({ length: 30 }, (_, i) => ({ heading: `H${i}`, text: 'filler '.repeat(60) }))]
    raw[25] = { heading: 'Returns policy', text: 'You can return items within 30 days.' }
    const out = selectSections(raw, 'what is the returns policy?')
    expect(out[0].heading).toBe('Intro')
    expect(out.some((s) => s.heading === 'Returns policy')).toBe(true)
  })

  it('query-biased selection returns the section holding a deep number', () => {
    const long = 'filler sentence. '.repeat(300) + 'The registration fee is 1,250,000 VND per team. ' + 'more filler. '.repeat(100)
    const out = selectSections([{ heading: 'Contest', text: 'Spring contest.' }, { heading: 'Rules', text: long }], 'registration fee?')
    const rules = out.find((s) => s.heading === 'Rules')!
    expect(rules.text).toContain('1,250,000 VND')
  })

  it('a question that matches nothing (other language, "summarize") reads the page in order', () => {
    const raw = Array.from({ length: 40 }, (_, i) => ({ heading: `Story ${i}`, text: `Body of story ${i}. `.repeat(4) }))
    const out = selectSections(raw, 'tình hình trung đông thế nào?')
    expect(out.length).toBe(MAX_SECTIONS)
    expect(out.map((s) => s.heading).slice(0, 3)).toEqual(['Story 0', 'Story 1', 'Story 2'])
  })

  it('content drawn as an image is read from its alt; an image inside a link is not repeated', () => {
    const m = model('<main><h2>Result</h2><img alt="x = 63.6 m, y = 19.5 m"><a href="/p"><img alt="Blue shirt photo">Blue shirt</a></main>', { query: 'position?' })
    const text = m.main_text.map((s) => s.text).join(' ')
    expect(text).toContain('x = 63.6 m, y = 19.5 m')
    expect(text).not.toContain('Blue shirt photo')
  })

  it('a run of bare headlines becomes one section', () => {
    const m = model(
      '<main><h1>World news</h1><p>Top stories today.</p>' +
        ['Gaza ceasefire talks resume', 'Oil prices rise', 'Election in Japan', 'Storm hits coast']
          .map((h) => `<a href="/a"><h3>${h}</h3></a>`).join('') + '</main>',
      { query: 'what is happening?' })
    const sec = m.main_text.find((s) => s.heading === 'Gaza ceasefire talks resume')!
    expect(sec.text).toBe('Oil prices rise · Election in Japan · Storm hits coast')
  })

  it('books listing: the question finds the book and its price', () => {
    const m = model(BOOKS, { query: 'How much does "Tipping the Velvet" cost?' })
    const sec = m.main_text.find((s) => s.heading === 'Tipping the Velvet')!
    expect(sec.text).toContain('£53.74')
  })

  it('page reading off: structure only', () => {
    const m = model(BOOKS, { text: false })
    expect(m.main_text).toEqual([])
    expect(m.facts).toEqual([])
    expect(m.selection).toBe('')
    expect(m.regions.length).toBeGreaterThan(0)
  })
})

describe('page model: facts, selection, PII', () => {
  it('JSON-LD event, time, dl, two-column table and breadcrumb become facts', () => {
    document.head.innerHTML = `<script type="application/ld+json">${JSON.stringify({
      '@context': 'https://schema.org', '@type': 'Event', name: 'Khai Xuân 2026', startDate: '2026-02-10T08:00:00+07:00',
      endDate: '2026-02-10T11:00:00+07:00', location: { '@type': 'Place', name: 'IUH' } })}</script>`
    const m = model(BOOKS + `
      <main><p>Starts <time datetime="2026-02-10T08:00">10 Feb, 8:00</time></p>
      <dl><dt>Duration</dt><dd>180 minutes</dd></dl>
      <table><tr><th>Problems</th><td>8</td></tr></table></main>`)
    const f = (kind: string, label: string) => m.facts.find((x) => x.kind === kind && x.label === label)?.value
    expect(f('event', 'name')).toBe('Khai Xuân 2026')
    expect(f('date', 'starts')).toBe('2026-02-10T08:00:00+07:00')
    expect(f('event', 'location')).toBe('IUH')
    expect(m.facts.some((x) => x.kind === 'date' && x.value.startsWith('2026-02-10T08:00 (10 Feb'))).toBe(true)
    expect(f('kv', 'Duration')).toBe('180 minutes')
    expect(f('kv', 'Problems')).toBe('8')
    expect(m.facts.find((x) => x.kind === 'breadcrumb')?.value).toBe('Home › All products')
  })

  it('JSON-LD product price', () => {
    document.head.innerHTML = `<script type="application/ld+json">${JSON.stringify({
      '@type': 'Product', name: 'Blue shirt', offers: { '@type': 'Offer', price: '250000', priceCurrency: 'VND',
        availability: 'https://schema.org/InStock' } })}</script>`
    const m = model('<main><h1>Blue shirt</h1></main>')
    expect(m.facts).toEqual(expect.arrayContaining([{ kind: 'price', label: 'Blue shirt', value: '250000 VND' }]))
    expect(m.page_type).toBe('product')
  })

  it('selection is sent, masked and capped', () => {
    document.body.innerHTML = '<main><p id="p">Contact an.nguyen@example.com for help with the delivery.</p></main>'
    const range = document.createRange()
    range.selectNodeContents(document.getElementById('p')!)
    window.getSelection()!.addRange(range)
    const snap = takeSnapshot(document, { deep: true, redact: true })
    const m = buildPageModel(document, snap.payload, snap.registry)
    expect(m.selection).toBe('Contact [email] for help with the delivery.')
  })

  it('pii masked in main text unless the user typed it', () => {
    const page = '<main><p>Support: 0901234567, support@shop.example. Price 250.000đ.</p></main>'
    expect(JSON.stringify(model(page).main_text)).toContain('Support: [phone], [email]. Price 250.000đ.')
    expect(JSON.stringify(model(page, { query: 'is support@shop.example right?' }).main_text)).toContain('support@shop.example')
  })

  it('malformed JSON-LD is ignored', () => {
    document.head.innerHTML = '<script type="application/ld+json">{not json</script>'
    expect(() => model('<p>x</p>')).not.toThrow()
  })
})

describe('contract with the server', () => {
  it('writes ext_snapshot_v2_books.json (replayed by tests/test_page_model.py)', async () => {
    const { existsSync, writeFileSync } = await import('node:fs')
    const path = resolve(__dirname, '../../../tests/fixtures/ext_snapshot_v2_books.json')
    const m = model(BOOKS, { query: 'How much does "Tipping the Velvet" cost?' })
    const rec = JSON.parse(JSON.stringify(m))
    if (process.env.UPDATE_FIXTURES || !existsSync(path)) writeFileSync(path, JSON.stringify(rec, null, 2) + '\n')
    expect(JSON.parse(readFileSync(path, 'utf8'))).toEqual(rec)
  })
})

describe('filter groups', () => {
  it('reads a closed <details> group as its own section, headed by its summary', () => {
    const filler = Array.from({ length: 30 }, (_, i) => `<p>Sản phẩm ${i} giá 100.000₫ còn hàng, giao nhanh trong ngày.</p>`).join('')
    const m = model(`<main><h1>Tìm kiếm</h1><p>Kết quả cho “áo” (23 sản phẩm)</p>
      <aside><form method="get" action="/search">
        <details open><summary>Khoảng giá</summary><input aria-label="Giá từ"></details>
        <details><summary>Thương hiệu</summary>
          <label><input type="checkbox" name="brand" value="UrbanX"> UrbanX 12</label>
          <label><input type="checkbox" name="brand" value="Mộc"> Mộc 15</label>
        </details></form></aside>
      <section>${filler}</section></main>`, { query: 'các thương hiệu của các sản phẩm' })
    const brands = m.main_text.find((s) => s.heading === 'Thương hiệu')
    expect(brands?.text).toContain('UrbanX')
    expect(brands?.text).toContain('Mộc')
  })
})



describe('header / footer contact info', () => {
  const filler = Array.from({ length: 30 }, (_, i) => `<h2>Mục ${i}</h2><p>Sản phẩm ${i} giá 100.000₫, giao nhanh trong ngày, đổi trả dễ dàng, bảo hành chính hãng.</p>`).join('')
  const page = `<div class="topbar">Hotline CSKH: 1900 0000 · 8:00–22:00</div><header><nav><a href="/">Trang chủ</a></nav></header>
    <main><h1>Trang chủ</h1>${filler}</main><footer>Liên hệ: Công ty ShopTest</footer>`

  it('a contact question can see the hotline in the header', () => {
    const m = model(page, { query: 'tôi muốn liên hệ chăm sóc khách hàng thì làm sao?' })
    const chrome = m.main_text.find((s) => s.heading === 'Header / footer')
    expect(chrome?.text).toContain('1900 0000')
    expect(chrome?.text).toContain('Công ty ShopTest')
  })

  it('an unrelated question on a long page does not carry the chrome section', () => {
    const m = model(page, { query: 'sản phẩm 7 giá bao nhiêu?' })
    expect(m.main_text.some((s) => s.heading === 'Header / footer')).toBe(false)
  })
})


describe('text cuts keep emoji whole', () => {
  it('cut() never leaves a lone surrogate', async () => {
    const { cut } = await import('../text')
    const s = 'ab📱cd🏠'
    for (let i = 0; i <= s.length; i++) {
      for (let j = i; j <= s.length; j++) expect(() => encodeURIComponent(cut(s, i, j))).not.toThrow()
    }
    expect(cut(s, 0, 3)).toBe('ab')
    expect(cut(s, 3, 6)).toBe('cd')
  })

  it('a capped page full of emoji is still valid Unicode end to end', () => {
    const cats = Array.from({ length: 200 }, (_, i) => `<li>📱 Điện thoại ${i} 🏠 Nhà cửa 🍳</li>`).join('')
    const m = model(`<main><h1>Danh mục</h1><ul>${cats}</ul></main>`, { query: 'giảm giá' })
    expect(() => encodeURIComponent(JSON.stringify(m))).not.toThrow()
  })
})
