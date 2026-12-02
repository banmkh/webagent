// Sliders (extension `widgets` option): naming, position, and moving them by keys or by drag.
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { executeUiStep } from '../dom-actions'
import { takeSnapshot } from '../dom-snapshot'

const run = (fields: Array<{ target: string; value: string }>, registry: ReturnType<typeof takeSnapshot>['registry'], widgets = true) =>
  executeUiStep('ui_fill', { fields }, registry, {
    doc: document, win: window as Window & typeof globalThis, expectedOrigin: location.origin, settleMs: 0, widgets,
  })

// A two-thumb slider like noUiSlider 10: mouse only, uneven stops, percent in aria-valuenow, the
// real value in aria-valuetext, a tooltip inside the thumb. 100 px per stop.
const STOPS = [0, 0.5, 1, 1.9, 2.1, 3, 100]
function dragSlider(frozen = false): { values: () => number[]; changes: ReturnType<typeof vi.fn> } {
  document.body.innerHTML =
    '<form action="/problems/" method="get"><div class="form-label">Point range</div>' +
    '<div id="sl"><div class="base"><div class="o"><div class="h" role="slider"><div class="tip"></div></div></div>' +
    '<div class="o"><div class="h" role="slider"><div class="tip"></div></div></div></div></div><a id="go" style="cursor:pointer">Go</a></form>'
  const idx = [0, STOPS.length - 1]
  const changes = vi.fn()
  const thumbs = Array.from(document.querySelectorAll('.h')) as HTMLElement[]
  const draw = (): void => thumbs.forEach((h, i) => {
    h.setAttribute('aria-valuenow', String(Math.round((idx[i] / (STOPS.length - 1)) * 100)))
    h.setAttribute('aria-valuetext', STOPS[idx[i]].toFixed(2))
    h.firstElementChild!.textContent = String(STOPS[idx[i]])
    h.getBoundingClientRect = () => ({ left: idx[i] * 100, top: 10, width: 0, height: 0 }) as DOMRect
  })
  let held = -1
  thumbs.forEach((h, i) => h.addEventListener('mousedown', () => { if (!frozen) held = i }))
  document.addEventListener('mousemove', (e) => {
    if (held < 0) return
    let n = Math.max(0, Math.min(STOPS.length - 1, Math.round((e as MouseEvent).clientX / 100)))
    n = held === 0 ? Math.min(n, idx[1]) : Math.max(n, idx[0])
    idx[held] = n
    draw()
  })
  document.addEventListener('mouseup', () => {
    if (held >= 0) changes(idx.map((i) => STOPS[i]))
    held = -1
  })
  draw()
  return { values: () => idx.map((i) => STOPS[i]), changes }
}

beforeEach(() => {
  document.body.innerHTML = ''
})

describe('slider snapshot', () => {
  it('names the two ends from the text above and reports the real value, not the percent', () => {
    dragSlider()
    const { payload } = takeSnapshot(document, { widgets: true })
    expect(payload.elements.map((e) => [e.label, e.role, e.range])).toEqual([
      ['Point range (from)', 'slider', { now: '0', min: '', max: '' }],
      ['Point range (to)', 'slider', { now: '100', min: '', max: '' }],
      ['Go', '', undefined],
    ])
  })

  it('embedded widget (option off): ARIA sliders are not listed, a range input has no position', () => {
    dragSlider()
    expect(takeSnapshot(document).payload.elements).toEqual([])
    document.body.innerHTML = '<input type="range" min="0" max="10" value="4" aria-label="Volume">'
    expect('range' in takeSnapshot(document).payload.elements[0]).toBe(false)
  })

  it('separately named sliders keep their own names', () => {
    document.body.innerHTML = '<div><input type="range" aria-label="Min price"><input type="range" aria-label="Max price"></div>'
    expect(takeSnapshot(document, { widgets: true }).payload.elements.map((e) => e.label)).toEqual(['Min price', 'Max price'])
  })
})

describe('ui_fill moves sliders', () => {
  it('drag-only slider with uneven stops: both ends in one step, tie goes inside the asked range', async () => {
    const s = dragSlider()
    const { registry } = takeSnapshot(document, { widgets: true })
    const out = await run([{ target: 'e1', value: '0' }, { target: 'e2', value: '2' }], registry)
    expect(out).toEqual({ ok: true, outcome: 'set "Point range (from)" to 0; set "Point range (to)" to 1.9 (the closest stop to 2)' })
    expect(s.values()).toEqual([0, 1.9])
    expect(s.changes).toHaveBeenLastCalledWith([0, 1.9])
  })

  it('an end blocked by the other one is retried after the other moved', async () => {
    const s = dragSlider()
    const snap = (): ReturnType<typeof takeSnapshot>['registry'] => takeSnapshot(document, { widgets: true }).registry
    await run([{ target: 'e2', value: '1' }], snap())
    await run([{ target: 'e1', value: '2.1' }, { target: 'e2', value: '3' }], snap())
    expect(s.values()).toEqual([2.1, 3])
  })

  it('keyboard slider: steps to the value with arrow keys', async () => {
    document.body.innerHTML = '<span id="t" role="slider" tabindex="0" aria-label="Volume" aria-valuemin="0" aria-valuemax="100" aria-valuenow="50"></span>'
    const t = document.getElementById('t')!
    t.addEventListener('keydown', (e) => {
      const d = { ArrowRight: 5, ArrowLeft: -5 }[(e as KeyboardEvent).key] ?? 0
      t.setAttribute('aria-valuenow', String(Number(t.getAttribute('aria-valuenow')) + d))
    })
    const { registry, payload } = takeSnapshot(document, { widgets: true })
    expect(payload.elements[0].range).toEqual({ now: '50', min: '0', max: '100' })
    expect((await run([{ target: 'e1', value: '30' }], registry)).outcome).toBe('set "Volume" to 30')
    expect((await run([{ target: 'e1', value: '41' }], registry)).outcome).toBe('set "Volume" to 40 (the closest stop to 41)')
  })

  it('range input: native value plus input/change events', async () => {
    document.body.innerHTML = '<label>Level <input id="r" type="range" min="0" max="10" step="1" value="4"></label>'
    const spy = vi.fn()
    document.getElementById('r')!.addEventListener('change', spy)
    const { registry } = takeSnapshot(document, { widgets: true })
    expect(await run([{ target: 'e1', value: '7' }], registry)).toEqual({ ok: true, outcome: 'set "Level" to 7' })
    expect(spy).toHaveBeenCalledOnce()
  })

  it('a slider that will not move is reported, not passed off as done', async () => {
    dragSlider(true)
    const { registry } = takeSnapshot(document, { widgets: true })
    expect(await run([{ target: 'e2', value: '2' }], registry)).toMatchObject({ ok: false, abort: 'slider_stuck' })
  })

  it('refuses a non-number, and the embedded widget never moves a slider', async () => {
    document.body.innerHTML = '<input type="range" aria-label="Level">'
    const on = takeSnapshot(document, { widgets: true }).registry
    expect(await run([{ target: 'e1', value: 'high' }], on)).toMatchObject({ abort: 'invalid' })
    const off = takeSnapshot(document).registry
    expect(await run([{ target: 'e1', value: '7' }], off, false)).toMatchObject({ abort: 'invalid' })
  })
})

describe('multi-choice select', () => {
  const page = (multiple: string): void => {
    document.body.innerHTML = `<select aria-label="Type" ${multiple}><option value="1">A</option><option value="2">B</option><option value="3" selected>C</option></select>`
  }
  const pick = (value: unknown, registry: ReturnType<typeof takeSnapshot>['registry']) =>
    executeUiStep('ui_select', { target: 'e1', value }, registry, {
      doc: document, win: window as Window & typeof globalThis, expectedOrigin: location.origin, settleMs: 0, widgets: true,
    })

  it('sets exactly the listed options with one change event', async () => {
    page('multiple')
    const { payload, registry } = takeSnapshot(document, { widgets: true })
    expect(payload.elements[0].multiple).toBe(true)
    expect('multiple' in takeSnapshot(document).payload.elements[0]).toBe(false)
    const spy = vi.fn()
    document.querySelector('select')!.addEventListener('change', spy)
    expect(await pick(['1', '2'], registry)).toEqual({ ok: true, outcome: 'selected "A", "B"' })
    expect(Array.from(document.querySelector('select')!.selectedOptions).map((o) => o.value)).toEqual(['1', '2'])
    expect(spy).toHaveBeenCalledOnce()
  })

  it('refuses a list on a single select and an unknown option, changing nothing', async () => {
    page('')
    expect(await pick(['1', '2'], takeSnapshot(document, { widgets: true }).registry)).toMatchObject({ abort: 'invalid' })
    page('multiple')
    expect(await pick(['1', '9'], takeSnapshot(document, { widgets: true }).registry)).toMatchObject({ abort: 'invalid' })
    expect(document.querySelector('select')!.value).toBe('3')
  })
})

describe('same-origin links that ask for a new tab', () => {
  const click = async (href: string, widgets: boolean): Promise<{ out: unknown; target: string | null }> => {
    document.body.innerHTML = `<a href="${href}" target="_blank">Models</a>`
    const a = document.querySelector('a')!
    let target: string | null = null
    a.addEventListener('click', (e) => {
      e.preventDefault()
      target = a.getAttribute('target')
    })
    const { registry } = takeSnapshot(document, { widgets })
    const out = await executeUiStep('ui_click', { target: 'e1' }, registry, {
      doc: document, win: window as Window & typeof globalThis, expectedOrigin: location.origin, settleMs: 0, widgets,
    })
    expect(a.getAttribute('target')).toBe('_blank')
    return { out, target }
  }

  it('open in this tab in the extension only; another origin never opens', async () => {
    expect(await click('/models', true)).toEqual({ out: { ok: true, outcome: 'clicked "Models"' }, target: '_self' })
    expect((await click('/models', false)).out).toMatchObject({ abort: 'refused_cross_origin' })
    expect((await click('https://other.example/models', true)).out).toMatchObject({ abort: 'refused_cross_origin' })
  })
})

describe('toggles that are on', () => {
  it('are marked in the extension snapshot only, without changing the preimage', () => {
    document.body.innerHTML = '<input type="checkbox" aria-label="A" checked><span role="checkbox" aria-checked="true">Image</span>' +
      '<span role="checkbox" aria-checked="false">Text</span><button role="tab" aria-selected="true">All</button><button aria-pressed="true">Like</button>'
    const { payload, registry } = takeSnapshot(document, { widgets: true })
    expect(payload.elements.map((e) => e.on === true)).toEqual([true, true, false, true, true])
    expect(takeSnapshot(document).payload.elements.every((e) => !('on' in e))).toBe(true)
    const before = registry.get('e2')!.preimage
    document.querySelector('span')!.setAttribute('aria-checked', 'false')
    expect(takeSnapshot(document, { widgets: true }).registry.get('e2')!.preimage).toBe(before)
  })
})
