import { beforeEach, describe, expect, it, vi } from 'vitest'
import { executeUiStep } from '../dom-actions'
import { takeSnapshot, type Registry } from '../dom-snapshot'

function setup(html: string): { registry: Registry; run: (tool: string, args: Record<string, unknown>, extra?: object) => ReturnType<typeof executeUiStep> } {
  document.body.innerHTML = html
  const { registry } = takeSnapshot(document)
  return {
    registry,
    run: (tool, args, extra = {}) =>
      executeUiStep(tool, args, registry, {
        doc: document,
        win: window as Window & typeof globalThis,
        expectedOrigin: location.origin,
        settleMs: 0,
        ...extra,
      }),
  }
}

beforeEach(() => {
  document.body.innerHTML = ''
})

describe('executeUiStep', () => {
  it('click', async () => {
    const { run } = setup('<button type="button" id="b">Add</button>')
    const spy = vi.fn()
    document.getElementById('b')!.addEventListener('click', spy)
    const out = await run('ui_click', { target: 'e1' })
    expect(spy).toHaveBeenCalledOnce()
    expect(out).toEqual({ ok: true, outcome: 'clicked "Add"' })
  })

  it('fill sets value and fires input+change', async () => {
    const { run } = setup('<input id="n" aria-label="Name" /><textarea id="t" aria-label="Addr"></textarea>')
    const events: string[] = []
    for (const id of ['n', 't']) for (const ev of ['input', 'change']) document.getElementById(id)!.addEventListener(ev, () => events.push(`${id}:${ev}`))
    const out = await run('ui_fill', { fields: [{ target: 'e1', value: 'Nguyen' }, { target: 'e2', value: '12 Ly' }] })
    expect((document.getElementById('n') as HTMLInputElement).value).toBe('Nguyen')
    expect((document.getElementById('t') as HTMLTextAreaElement).value).toBe('12 Ly')
    expect(events).toEqual(['n:input', 'n:change', 't:input', 't:change'])
    expect(out.outcome).toBe('filled 2 field(s)')
  })

  it('select fires change', async () => {
    const { run } = setup('<select id="s" aria-label="Size"><option value="S">Small</option><option value="M">Medium</option></select>')
    const spy = vi.fn()
    document.getElementById('s')!.addEventListener('change', spy)
    const out = await run('ui_select', { target: 'e1', value: 'medium' })
    expect((document.getElementById('s') as HTMLSelectElement).value).toBe('M')
    expect(spy).toHaveBeenCalledOnce()
    expect(out.outcome).toBe('selected "Medium"')
  })

  it('origin mismatch aborts', async () => {
    const { run } = setup('<button>Add</button>')
    expect(await run('ui_click', { target: 'e1' }, { expectedOrigin: 'http://other.example' })).toMatchObject({ ok: false, abort: 'origin_changed' })
  })

  it('removed element -> page_changed', async () => {
    const { run } = setup('<button id="b">Add</button>')
    document.getElementById('b')!.remove()
    expect(await run('ui_click', { target: 'e1' })).toMatchObject({ abort: 'page_changed' })
  })

  it('label changed -> page_changed', async () => {
    const { run } = setup('<button id="b">Add</button>')
    document.getElementById('b')!.textContent = 'Delete'
    expect(await run('ui_click', { target: 'e1' })).toMatchObject({ abort: 'page_changed' })
  })

  it('frozen preimage mismatch -> page_changed', async () => {
    const { run } = setup('<button id="b" type="button">Add</button>')
    const frozen = new Map([['e1', 'button|button||Something else|']])
    expect(await run('ui_click', { target: 'e1' }, { frozen })).toMatchObject({ abort: 'page_changed' })
    const ok = new Map([['e1', 'button|button||Add|']])
    expect(await run('ui_click', { target: 'e1' }, { frozen: ok })).toMatchObject({ ok: true })
  })

  it('refuses inside widget root', async () => {
    const { run } = setup('<div id="w"><button>In widget</button></div>')
    expect(await run('ui_click', { target: 'e1' }, { widgetRoot: document.getElementById('w') })).toMatchObject({ abort: 'refused_widget' })
  })

  it('refuses target=_blank and cross-origin anchors', async () => {
    const { run } = setup('<a href="/x" target="_blank">New tab</a><a href="https://evil.example/">Out</a><a href="javascript:void(0)">Js</a>')
    expect(await run('ui_click', { target: 'e1' })).toMatchObject({ abort: 'refused_cross_origin' })
    expect(await run('ui_click', { target: 'e2' })).toMatchObject({ abort: 'refused_cross_origin' })
    expect(await run('ui_click', { target: 'e3' })).toMatchObject({ abort: 'refused_cross_origin' })
  })

  it('refuses sensitive and fills nothing when any field is refused', async () => {
    const { run } = setup('<input id="n" aria-label="Name" /><input id="p" type="password" aria-label="Pw" />')
    const out = await run('ui_fill', { fields: [{ target: 'e1', value: 'x' }, { target: 'e2', value: 'y' }] })
    expect(out).toMatchObject({ abort: 'refused_sensitive' })
    expect((document.getElementById('n') as HTMLInputElement).value).toBe('')
  })

  it('rejects unknown targets, wrong tool/element pairs and bad args', async () => {
    const { run } = setup('<button>Go</button>')
    expect(await run('ui_click', { target: 'e9' })).toMatchObject({ abort: 'invalid' })
    expect(await run('ui_fill', { fields: [{ target: 'e1', value: 'x' }] })).toMatchObject({ abort: 'invalid' })
    expect(await run('ui_select', { target: 'e1', value: 'x' })).toMatchObject({ abort: 'invalid' })
    expect(await run('ui_nope', {})).toMatchObject({ abort: 'invalid' })
  })

  it('outcome contains no value', async () => {
    const { run } = setup('<input aria-label="Name" />')
    const out = await run('ui_fill', { fields: [{ target: 'e1', value: 'secret-xyz' }] })
    expect(JSON.stringify(out)).not.toContain('secret-xyz')
  })
})

describe('executeUiStep select by normalized value', () => {
  it('matches the server-normalized option value', async () => {
    const { run } = setup('<select id="s" aria-label="Size"><option value=" M `x`">Medium</option></select>')
    const out = await run('ui_select', { target: 'e1', value: 'M x' })
    expect(out.ok).toBe(true)
    expect((document.getElementById('s') as HTMLSelectElement).value).toBe(' M `x`')
  })
})

describe('click on a text field = Enter (extension plans it; v1 server refuses it)', () => {
  it('submits the field\'s form', async () => {
    const { run } = setup('<form action="/search" method="get"><input type="search" name="q" aria-label="Search"></form>')
    const form = document.querySelector('form')!
    const submitted = vi.fn((e: Event) => e.preventDefault())
    form.addEventListener('submit', submitted)
    const out = await run('ui_click', { target: 'e1' })
    expect(out.ok).toBe(true)
    expect(out.outcome).toBe('pressed Enter in "Search"')
    expect(submitted).toHaveBeenCalledTimes(1)
  })

  it('without a form, sends Enter to the page handler', async () => {
    const { run } = setup('<input type="text" aria-label="Search contest">')
    const keys: string[] = []
    document.querySelector('input')!.addEventListener('keydown', (e) => keys.push((e as KeyboardEvent).key))
    const out = await run('ui_click', { target: 'e1' })
    expect(out.ok).toBe(true)
    expect(keys).toEqual(['Enter'])
  })

  it('a handler that cancels Enter stops the form submit', async () => {
    const { run } = setup('<form action="/s" method="get"><input type="text" aria-label="Q"></form>')
    const form = document.querySelector('form')!
    const submitted = vi.fn((e: Event) => e.preventDefault())
    form.addEventListener('submit', submitted)
    document.querySelector('input')!.addEventListener('keydown', (e) => e.preventDefault())
    await run('ui_click', { target: 'e1' })
    expect(submitted).not.toHaveBeenCalled()
  })
})

describe('rebind a re-rendered element (extension opt-in)', () => {
  it('acts on the identical replacement when exactly one exists', async () => {
    const { run } = setup('<header><a href="/sport">Sport</a></header>')
    document.querySelector('header')!.innerHTML = '<a href="/sport">Sport</a>' // page re-render
    const spy = vi.fn((e: Event) => e.preventDefault())
    document.querySelector('header a')!.addEventListener('click', spy)
    expect((await run('ui_click', { target: 'e1' })).abort).toBe('page_changed') // default: unchanged
    const out = await run('ui_click', { target: 'e1' }, { rebind: true })
    expect(out.ok).toBe(true)
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('identical links (same label, same href) are one destination: the first is used', async () => {
    const { run } = setup('<header><a href="/sport">Sport</a></header><footer></footer>')
    document.querySelector('header')!.innerHTML = '<a href="/sport">Sport</a>'
    document.querySelector('footer')!.innerHTML = '<a href="/sport">Sport</a>'
    const spy = vi.fn((e: Event) => e.preventDefault())
    document.querySelector('header a')!.addEventListener('click', spy)
    expect((await run('ui_click', { target: 'e1' }, { rebind: true })).ok).toBe(true)
    expect(spy).toHaveBeenCalledTimes(1)
  })

  it('never guesses between two identical buttons, nor takes a changed element', async () => {
    const { run } = setup('<div id="w"><button type="button">Delete</button></div>')
    document.getElementById('w')!.innerHTML = '<button type="button">Delete</button><button type="button">Delete</button>'
    expect((await run('ui_click', { target: 'e1' }, { rebind: true })).abort).toBe('page_changed')
    const { run: run2 } = setup('<header><a href="/sport">Sport</a></header>')
    document.querySelector('header')!.innerHTML = '<a href="/sports-new">Sport</a>'
    expect((await run2('ui_click', { target: 'e1' }, { rebind: true })).abort).toBe('page_changed')
  })
})

describe('rebind after the old node is gone (garbage-collected)', () => {
  it('a link is found again by its stored preimage; a button is not', async () => {
    const { run, registry } = setup('<header><a href="/sport">Sport</a><button type="button">Delete</button></header>')
    document.querySelector('header')!.innerHTML = '<a href="/sport">Sport</a><button type="button">Delete</button>'
    for (const entry of registry.values()) entry.el = { deref: () => undefined } as unknown as WeakRef<Element>
    const spy = vi.fn((e: Event) => e.preventDefault())
    document.querySelector('header a')!.addEventListener('click', spy)
    expect((await run('ui_click', { target: 'e1' })).abort).toBe('page_changed') // off by default
    expect((await run('ui_click', { target: 'e1' }, { rebind: true })).ok).toBe(true)
    expect(spy).toHaveBeenCalledTimes(1)
    expect((await run('ui_click', { target: 'e2' }, { rebind: true })).abort).toBe('page_changed')
  })
})

describe('widget-hidden selects and script links (extension widgets option)', () => {
  it('ui_select sets the hidden native select of a widget (option 60 of 67) and fires change', async () => {
    const opts = Array.from({ length: 67 }, (_, i) => `<option value="${i}">Topic ${i}</option>`).join('')
    document.body.innerHTML = `<div><select id="t" name="type" multiple aria-hidden="true">${opts}</select><span class="select2">w</span></div>`
    const { registry } = takeSnapshot(document, { widgets: true })
    const spy = vi.fn()
    document.getElementById('t')!.addEventListener('change', spy)
    const out = await executeUiStep('ui_select', { target: 'e1', value: '60' }, registry, {
      doc: document, win: window as Window & typeof globalThis, expectedOrigin: location.origin, settleMs: 0,
    })
    expect(out).toEqual({ ok: true, outcome: 'selected "Topic 60"' })
    expect((document.getElementById('t') as HTMLSelectElement).selectedOptions[0].value).toBe('60')
    expect(spy).toHaveBeenCalledOnce()
  })

  it('a script link is clicked like a button', async () => {
    document.body.innerHTML = '<a id="go" style="cursor:pointer">Go</a>'
    const { registry } = takeSnapshot(document, { widgets: true })
    const spy = vi.fn()
    document.getElementById('go')!.addEventListener('click', spy)
    const out = await executeUiStep('ui_click', { target: 'e1' }, registry, {
      doc: document, win: window as Window & typeof globalThis, expectedOrigin: location.origin, settleMs: 0,
    })
    expect(out).toEqual({ ok: true, outcome: 'clicked "Go"' })
    expect(spy).toHaveBeenCalledOnce()
  })
})

describe('ui_select syncs the select widget that draws the select (widgets option)', () => {
  const run = (registry: ReturnType<typeof takeSnapshot>['registry'], value: string, widgets = true) =>
    executeUiStep('ui_select', { target: 'e1', value }, registry, {
      doc: document, win: window as Window & typeof globalThis, expectedOrigin: location.origin, settleMs: 0, widgets,
    })
  const opts = '<option value="1">Alpha</option><option value="2">Beta</option>'

  it('chosen-style: the update event redraws the widget, no clicks needed', async () => {
    document.body.innerHTML = `<div><select id="s" style="display:none">${opts}</select><div class="chosen-container"><span>Alpha</span></div></div>`
    const sel = document.getElementById('s') as HTMLSelectElement
    sel.addEventListener('chosen:updated', () => (sel.nextElementSibling!.querySelector('span')!.textContent = sel.selectedOptions[0].text))
    const clicks = vi.fn()
    sel.nextElementSibling!.addEventListener('mousedown', clicks)
    const { registry } = takeSnapshot(document, { widgets: true })
    expect(await run(registry, '2')).toEqual({ ok: true, outcome: 'selected "Beta"' })
    expect(sel.nextElementSibling!.textContent).toBe('Beta')
    expect(clicks).not.toHaveBeenCalled()
  })

  it('choices-style: opens the widget and picks the item with the same text', async () => {
    document.body.innerHTML = `<div class="choices__inner"><select id="s" hidden>${opts}</select><div class="choices__list" id="w">Alpha</div></div>`
    const sel = document.getElementById('s') as HTMLSelectElement
    const w = document.getElementById('w')!
    w.addEventListener('mousedown', () => {
      for (const t of ['Alpha', 'Beta']) {
        const it = document.createElement('div')
        it.setAttribute('role', 'option')
        it.textContent = t
        it.getClientRects = () => [{}] as unknown as DOMRectList
        it.addEventListener('mousedown', () => (w.textContent = t))
        document.body.append(it)
      }
    })
    const { registry } = takeSnapshot(document, { widgets: true })
    expect(await run(registry, '2')).toEqual({ ok: true, outcome: 'selected "Beta"' })
    expect(w.textContent).toBe('Beta')
    expect(sel.value).toBe('2')
  })

  it('widgets off (embedded widget): only the native change, no widget events', async () => {
    document.body.innerHTML = `<div><select id="s" aria-label="Pick">${opts}</select><div class="chosen-container" id="w">Alpha</div></div>`
    const spy = vi.fn()
    document.getElementById('s')!.addEventListener('chosen:updated', spy)
    const { registry } = takeSnapshot(document)
    await run(registry, '2', false)
    expect(spy).not.toHaveBeenCalled()
  })
})
