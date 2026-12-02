import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { observeEffect, textSignature, waitForQuiet } from '../settle'

let resolved = false
const track = (p: Promise<unknown>) => p.then(() => (resolved = true))

beforeEach(() => {
  document.body.innerHTML = '<div id="a">hello</div>'
  resolved = false
  vi.useFakeTimers()
})
afterEach(() => vi.useRealTimers())

describe('settle', () => {
  it('quiet window resolves after last mutation (fake timers)', async () => {
    track(waitForQuiet(document, { quietMs: 400, maxMs: 8000 }))
    await vi.advanceTimersByTimeAsync(300)
    document.getElementById('a')!.textContent = 'changed'
    await vi.advanceTimersByTimeAsync(399)
    expect(resolved).toBe(false)
    await vi.advanceTimersByTimeAsync(2)
    expect(resolved).toBe(true)
  })

  it('max wait caps never-quiet page (fake timers)', async () => {
    track(waitForQuiet(document, { quietMs: 400, maxMs: 2000 }))
    const tick = setInterval(() => (document.getElementById('a')!.textContent = String(Math.random())), 100)
    await vi.advanceTimersByTimeAsync(1999)
    expect(resolved).toBe(false)
    await vi.advanceTimersByTimeAsync(2)
    expect(resolved).toBe(true)
    clearInterval(tick)
  })

  it('busy indicator removed mid-wait resolves one quiet window later (fake timers)', async () => {
    document.body.insertAdjacentHTML('beforeend', '<div id="sp" aria-busy="true"></div>')
    track(waitForQuiet(document, { quietMs: 400, maxMs: 8000 }))
    await vi.advanceTimersByTimeAsync(1200)
    expect(resolved).toBe(false)
    document.getElementById('sp')!.remove()
    await vi.advanceTimersByTimeAsync(399)
    expect(resolved).toBe(false)
    await vi.advanceTimersByTimeAsync(2)
    expect(resolved).toBe(true)
  })

  it('our nonce-marked overlay is ignored; page-set data-copilot-overlay attr spoof is not', async () => {
    document.body.insertAdjacentHTML('beforeend', '<div id="ov" data-webagent-ov="N1"></div><div id="spoof" data-copilot-overlay></div>')
    track(waitForQuiet(document, { quietMs: 400, maxMs: 8000, nonce: 'N1' }))
    await vi.advanceTimersByTimeAsync(300)
    document.getElementById('ov')!.setAttribute('style', 'top:1px') // ours: ignored
    await vi.advanceTimersByTimeAsync(101)
    expect(resolved).toBe(true)

    resolved = false
    track(waitForQuiet(document, { quietMs: 400, maxMs: 8000, nonce: 'N1' }))
    await vi.advanceTimersByTimeAsync(300)
    document.getElementById('spoof')!.setAttribute('style', 'top:1px') // page's: observed
    await vi.advanceTimersByTimeAsync(101)
    expect(resolved).toBe(false)
    await vi.advanceTimersByTimeAsync(300)
    expect(resolved).toBe(true)
  })

  it('effect none when unchanged', async () => {
    const p = observeEffect(document, () => undefined, { quietMs: 100, maxMs: 1000 })
    await vi.advanceTimersByTimeAsync(200)
    expect((await p).effect).toBe('none')
  })

  it('React re-render with identical text is none', async () => {
    const p = observeEffect(document, () => {
      const a = document.getElementById('a')!
      a.replaceWith(Object.assign(document.createElement('div'), { id: 'a', textContent: 'hello' }))
    }, { quietMs: 100, maxMs: 1000 })
    await vi.advanceTimersByTimeAsync(300)
    expect((await p).effect).toBe('none')
  })

  it('effect dom when visible text changes', async () => {
    const p = observeEffect(document, () => {
      document.getElementById('a')!.textContent = 'cart: 1 item'
    }, { quietMs: 100, maxMs: 1000 })
    await vi.advanceTimersByTimeAsync(300)
    expect((await p).effect).toBe('dom')
  })

  it('effect url on hashchange', async () => {
    const p = observeEffect(document, () => {
      window.location.hash = '#/cart'
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    }, { quietMs: 100, maxMs: 1000 })
    await vi.advanceTimersByTimeAsync(300)
    const r = await p
    expect(r.effect).toBe('url')
    expect(r.url).toContain('#/cart')
    window.location.hash = ''
  })

  it('fill counts as value', async () => {
    const p = observeEffect(document, () => undefined, { quietMs: 100, maxMs: 1000, hint: 'value' })
    await vi.advanceTimersByTimeAsync(300)
    expect((await p).effect).toBe('value')
  })
})

describe('what the page shows', () => {
  // jsdom has no checkVisibility: stand in for Chrome's, display:none only.
  const proto = Element.prototype as unknown as { checkVisibility?: () => boolean }
  beforeEach(() => {
    proto.checkVisibility = function (this: Element) {
      for (let n: Element | null = this; n; n = n.parentElement) if ((n as HTMLElement).style?.display === 'none') return false
      return true
    }
  })
  afterEach(() => delete proto.checkVisibility)

  it('a menu already in the page that is only switched to visible is a change, and so is closing it', () => {
    document.body.innerHTML = '<button>More</button><div id="m" style="display:none"><button>Add to queue</button></div>'
    const menu = document.getElementById('m')!
    const closed = textSignature(document)
    menu.style.display = ''
    expect(textSignature(document)).not.toBe(closed)
    menu.style.display = 'none'
    expect(textSignature(document)).toBe(closed)
  })

  it('text that changes while hidden is not a change', () => {
    document.body.innerHTML = '<p>Shown</p><p id="h" style="display:none">1</p>'
    const before = textSignature(document)
    document.getElementById('h')!.textContent = '2'
    expect(textSignature(document)).toBe(before)
  })

  it('a pressed or ticked control and text inside an open shadow root count', () => {
    document.body.innerHTML = '<button id="b" aria-pressed="false">Like</button><input id="c" type="checkbox"><div id="s"></div>'
    const root = document.getElementById('s')!.attachShadow({ mode: 'open' })
    const seen = [textSignature(document)]
    document.getElementById('b')!.setAttribute('aria-pressed', 'true')
    seen.push(textSignature(document))
    ;(document.getElementById('c') as HTMLInputElement).checked = true
    seen.push(textSignature(document))
    root.innerHTML = '<p>Saved</p>'
    seen.push(textSignature(document))
    expect(new Set(seen).size).toBe(4)
  })
})
