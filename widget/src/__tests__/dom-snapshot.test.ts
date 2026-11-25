import fixtureJson from '../../../tests/fixtures/ui_label_normalization.json'
import { beforeEach, describe, expect, it } from 'vitest'
import { normalizeLabel, takeSnapshot } from '../dom-snapshot'

function body(html: string): void {
  document.body.innerHTML = html
}

const snap = (opts = {}) => takeSnapshot(document, opts)
const labels = (opts = {}) => snap(opts).payload.elements.map((e) => e.label)

beforeEach(() => {
  document.body.innerHTML = ''
  document.title = ''
})

describe('takeSnapshot visibility', () => {
  it('drops display:none / visibility:hidden ancestor / hidden attr / aria-hidden / type=hidden', () => {
    body(`
      <button>visible</button>
      <button style="display:none">a</button>
      <div style="visibility:hidden"><button>b</button></div>
      <div style="display:none"><button>c</button></div>
      <button hidden>d</button>
      <div aria-hidden="true"><button>e</button></div>
      <input type="hidden" name="csrf" aria-label="f" />`)
    expect(labels()).toEqual(['visible'])
  })

  it('excludes #copilot-host-root, mount element and overlay', () => {
    body(`
      <button>page</button>
      <div id="copilot-host-root"><button>widget</button></div>
      <div id="mount"><button>mount</button></div>
      <div data-copilot-overlay><button>overlay</button></div>`)
    const exclude = [document.getElementById('copilot-host-root'), document.getElementById('mount')]
    expect(labels({ exclude })).toEqual(['page'])
    expect(labels({ exclude: document.getElementById('mount') })).toEqual(['page', 'widget'])
  })
})

describe('takeSnapshot data hygiene', () => {
  it('never includes field values', () => {
    body(`<input id="a" aria-label="Name" /><textarea id="b" aria-label="Bio"></textarea><select aria-label="S"><option value="x">X</option></select>`)
    ;(document.getElementById('a') as HTMLInputElement).value = 'secret-xyz'
    ;(document.getElementById('b') as HTMLTextAreaElement).value = 'secret-xyz'
    const json = JSON.stringify(snap().payload)
    expect(json).not.toContain('secret-xyz')
    expect(json).toContain('"label":"Name"')
  })

  it('does not use textarea default content as its label', () => {
    body(`<textarea>my private draft</textarea>`)
    expect(JSON.stringify(snap().payload)).not.toContain('private draft')
  })

  it('password and cc-number flagged sensitive with no value', () => {
    body(`<input type="password" aria-label="Pw" value="hunter2" />
          <input name="card" autocomplete="cc-number" aria-label="Card" value="4111111111111111" />
          <input name="cvv" aria-label="x" /><input name="fullname" aria-label="Name" />`)
    const els = snap().payload.elements
    expect(els.map((e) => e.sensitive)).toEqual([true, true, true, false])
    const json = JSON.stringify(els)
    expect(json).not.toContain('hunter2')
    expect(json).not.toContain('4111')
  })

  it('uses the caption of button-like inputs as label', () => {
    body(`<input type="submit" value="Save" />`)
    expect(labels()).toEqual(['Save'])
  })
})

describe('takeSnapshot structure', () => {
  it('label normalization matches shared fixture', () => {
    const fixture = fixtureJson as Array<{ in: string; cap: number; out: string }>
    expect(fixture.length).toBeGreaterThan(10)
    for (const c of fixture) expect(normalizeLabel(c.in, c.cap)).toBe(c.out)
  })

  it('caps 400 and sets truncated', () => {
    body(Array.from({ length: 405 }, (_, i) => `<button>b${i}</button>`).join(''))
    const { payload } = snap()
    expect(payload.elements).toHaveLength(400)
    expect(payload.truncated).toBe(true)
  })

  it('refs in DOM order, registry maps to live elements', () => {
    body(`<button>one</button><a href="/x">two</a><button>three</button>`)
    const { payload, registry } = snap()
    expect(payload.elements.map((e) => e.ref)).toEqual(['e1', 'e2', 'e3'])
    expect(registry.get('e2')?.el.deref()?.tagName).toBe('A')
  })

  it('select options capped 50', () => {
    body(`<select aria-label="N">${Array.from({ length: 60 }, (_, i) => `<option value="${i}">o${i}</option>`).join('')}</select>`)
    expect(snap().payload.elements[0].options).toHaveLength(50)
  })

  it('button default type submit inside form; in_form/form_method/form_action', () => {
    body(`<form method="post" action="/order"><button>Go</button></form><button type="button">Plain</button>`)
    const [go, plain] = snap().payload.elements
    expect(go).toMatchObject({ type: 'submit', in_form: true, form_method: 'post' })
    expect(go.form_action).toBe(`${location.origin}/order`)
    expect(plain).toMatchObject({ type: 'button', in_form: false, form_action: '' })
  })

  it('href absolute; url has origin+path+hash and no query', () => {
    history.replaceState(null, '', '/shop?token=abc#/cart')
    body(`<a href="#/cart">Cart</a>`)
    const { payload } = snap()
    expect(payload.elements[0].href).toBe(`${location.origin}/shop?token=abc#/cart`)
    expect(payload.url).toBe(`${location.origin}/shop#/cart`)
    history.replaceState(null, '', '/')
  })
})

describe('describe() server parity', () => {
  it('normalizes role/type/autocomplete like the server so preimages match', () => {
    body('<button role="button " id="a">Go</button><button role="but`ton" id="b">Go</button><fieldset disabled><input aria-label="F" /></fieldset>')
    const [a, b, f] = snap().payload.elements
    expect(a.role).toBe('button')
    expect(b.role).toBe('button')
    expect(f.disabled).toBe(true)
  })
})

describe('has_value', () => {
  it('is a boolean for filled/empty controls and never leaks the value', () => {
    body(`<input id="a" aria-label="A" /><input id="b" aria-label="B" /><textarea id="c" aria-label="C"></textarea>
      <select id="d" aria-label="D"><option>x</option><option>y</option></select>
      <select id="e" aria-label="E"><option>x</option><option>y</option></select>
      <input type="checkbox" id="f" aria-label="F" /><input type="checkbox" id="g" aria-label="G" />
      <input type="password" id="p" aria-label="P" />`)
    const q = (id: string) => document.getElementById(id) as HTMLInputElement
    q('a').value = 'filled-secret'
    q('c').value = 'area-secret'
    ;(document.getElementById('d') as HTMLSelectElement).selectedIndex = 1
    q('f').checked = true
    q('p').value = 'pw-secret'
    const { payload } = snap()
    expect(payload.elements.map((e) => e.has_value)).toEqual([true, false, true, true, false, true, false, false])
    const json = JSON.stringify(payload)
    for (const v of ['filled-secret', 'area-secret', 'pw-secret']) expect(json).not.toContain(v)
  })

  it('does not change the preimage', () => {
    body('<input id="a" aria-label="A" />')
    const before = snap().registry.get('e1')!.preimage
    ;(document.getElementById('a') as HTMLInputElement).value = 'x'
    expect(snap().registry.get('e1')!.preimage).toBe(before)
  })
})

describe('forms with clobbering control names', () => {
  it('a control named "action"/"method" never breaks the snapshot (Chrome returns the element)', () => {
    body(`<form method="post" action="/cart/add"><input type="radio" name="variant_id" value="1">
      <button type="submit" name="action" value="add">Add to cart</button>
      <button type="submit" name="method" value="x">Other</button></form>`)
    const form = document.querySelector('form')!
    // jsdom does not clobber; simulate what Chrome does with named controls.
    Object.defineProperty(form, 'action', { get: () => form.querySelector('[name=action]') })
    Object.defineProperty(form, 'method', { get: () => form.querySelector('[name=method]') })
    const els = snap().payload.elements
    const add = els.find((e) => e.label === 'Add to cart')!
    expect(add.form_method).toBe('post')
    expect(add.form_action).toBe(new URL('/cart/add', document.baseURI).href)
  })

  it('defaults match the HTML form properties (no method → get, no action → the document URL)', () => {
    body(`<form><input name="q" aria-label="Search"></form><form method="DIALOG" action=""><button>Close</button></form>`)
    const [q, close] = snap().payload.elements
    expect(q.form_method).toBe('get')
    expect(q.form_action).toBe(document.URL)
    expect(close.form_method).toBe('dialog')
  })
})

describe('collapsed navigation menus (extension opt-in)', () => {
  const MENU = `
    <nav><ul>
      <li><a href="#">Admissions</a>
        <ul style="display:none">
          <li><a href="/admissions/info.html">Admission info</a></li>
          <li><a href="#top">Back to top</a></li>
          <li hidden><a href="/secret.html">Not rendered</a></li>
        </ul></li>
    </ul></nav>
    <div style="display:none"><a href="/elsewhere.html">Hidden outside nav</a></div>
    <main><button>Search</button></main>`

  it('is off by default: the widget payload is unchanged', () => {
    document.body.innerHTML = MENU
    const labels = takeSnapshot(document).payload.elements.map((e) => e.label)
    expect(labels).not.toContain('Admission info')
  })

  it('lists real links of a closed submenu next to their menu item', () => {
    document.body.innerHTML = MENU
    const els = takeSnapshot(document, { menus: true }).payload.elements
    const labels = els.map((e) => e.label)
    expect(labels).toContain('Admission info')
    expect(labels).not.toContain('Back to top')
    expect(labels).not.toContain('Not rendered')
    expect(labels).not.toContain('Hidden outside nav')
    expect(labels.indexOf('Admission info')).toBe(labels.indexOf('Admissions') + 1)
    expect(labels.indexOf('Admission info')).toBeLessThan(labels.indexOf('Search'))
  })
})

describe('widgets option (extension): selects behind a select widget, script links', () => {
  const many = Array.from({ length: 67 }, (_, i) => `<option value="${i}">Topic ${i}</option>`).join('')
  beforeEach(() => {
    body(`<form method="get" action="/problems/">
      <select id="types" name="type" multiple aria-hidden="true" tabindex="-1" class="select2-hidden-accessible">${many}</select>
      <span class="select2 select2-container"><input type="search" placeholder="Filter by type..."></span>
      <select id="cat" name="cat" style="display:none"><option value="a">A</option></select>
      <div class="chosen-container">A</div>
      <select id="dead" name="dead" style="display:none"><option value="z">Z</option></select>
      <p>plain sibling</p>
      <div style="display:none"><select id="gone" aria-hidden="true"><option>x</option></select><span>w</span></div>
      <a id="go" style="cursor:pointer">Go</a>
      <a name="anchor">Section anchor</a>
    </form>`)
  })

  it('off (the widget default): none of them are listed — payload unchanged', () => {
    const els = takeSnapshot(document).payload.elements
    expect(els.some((e) => e.tag === 'select')).toBe(false)
    expect(els.some((e) => e.label === 'Go')).toBe(false)
  })

  it('on: the widget-hidden selects with all options, the script link; never truly hidden ones', () => {
    const els = takeSnapshot(document, { widgets: true }).payload.elements
    const types = els.find((e) => e.name === 'type')!
    expect(types.label).toBe('Filter by type...')
    expect(types.options).toHaveLength(67)
    expect(els.find((e) => e.name === 'cat')).toBeTruthy() // display:none + chosen-like widget after it
    expect(els.find((e) => e.name === 'dead')).toBeUndefined() // display:none, no widget
    expect(els.find((e) => e.dom_key === 'gone')).toBeUndefined() // its container is hidden
    const go = els.find((e) => e.label === 'Go')!
    expect(go.tag).toBe('a')
    expect(go.href).toBe('')
    expect(els.find((e) => e.label === 'Section anchor')).toBeUndefined() // not styled clickable
  })
})

describe('widgets option: choices.js and data-placeholder', () => {
  it('lists a select choices.js hid with [hidden] inside its widget; reads data-placeholder', () => {
    body(`<div class="choices"><div class="choices__inner">
        <select id="c" name="city" hidden tabindex="-1" class="choices__input"><option value="1">Hanoi</option><option value="2">Hue</option></select>
        <div class="choices__list choices__list--single"><div>Hanoi</div></div></div></div>
      <select name="team" style="display:none" data-placeholder="Your favorite team"><option>A</option></select>
      <div class="chosen-container"><a><span>A</span></a></div>
      <div hidden><select name="never"><option>x</option></select><div class="choices__list">x</div></div>`)
    const els = takeSnapshot(document, { widgets: true }).payload.elements
    expect(els.find((e) => e.name === 'city')?.options.map((o) => o.label)).toEqual(['Hanoi', 'Hue'])
    expect(els.find((e) => e.name === 'team')?.label).toBe('Your favorite team')
    expect(els.find((e) => e.name === 'never')).toBeUndefined()
  })
})
