import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { observeEffect, waitForQuiet } from '../settle'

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
