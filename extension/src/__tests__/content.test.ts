import { beforeEach, describe, expect, it } from 'vitest'
import { createHandler } from '../content'
import type { CsRequest, CsResponse } from '../protocol'

const SW = { id: 'ext-id' } as chrome.runtime.MessageSender
let handle: (m: CsRequest, s: chrome.runtime.MessageSender) => Promise<CsResponse>

beforeEach(() => {
  document.title = 'Shop'
  document.body.innerHTML = `
    <form><label for="q">Search</label><input id="q" type="search" name="q"></form>
    <button id="add">Add to cart</button>`
  handle = createHandler({ doc: document, win: window as Window & typeof globalThis, runtimeId: 'ext-id' })
})

async function init(nonce = 'N') {
  expect((await handle({ kind: 'init', nonce }, SW)).ok).toBe(true)
}

describe('content script', () => {
  it('snapshot then exec round-trip', async () => {
    await init()
    const snap = await handle({ kind: 'snapshot', nonce: 'N' }, SW)
    if (!snap.ok || snap.kind !== 'snapshot') throw new Error('no snapshot')
    expect(snap.challenge).toBeNull()
    const btn = snap.payload.elements.find((e) => e.label === 'Add to cart')!
    let clicked = 0
    document.getElementById('add')!.addEventListener('click', () => clicked++)
    const r = await handle({ kind: 'exec', nonce: 'N', tool: 'ui_click', args: { target: btn.ref } }, SW)
    expect(r.ok && r.kind === 'exec' && r.result.ok).toBe(true)
    expect(clicked).toBe(1)
  })

  it('a page just opened is read once its content is there; any other read does not wait', async () => {
    const text = async (fresh: boolean) => {
      const r = await handle({ kind: 'snapshot', nonce: 'N', fresh }, SW)
      if (!r.ok || r.kind !== 'snapshot') throw new Error('no snapshot')
      return JSON.stringify((r.payload as unknown as { main_text: unknown }).main_text)
    }
    await init()
    setTimeout(() => document.body.insertAdjacentHTML('beforeend', `<p>Result 42. ${'More words. '.repeat(30)}</p>`), 900)
    expect(await text(false)).not.toContain('Result 42')
    expect(await text(true)).toContain('Result 42')
  })

  it('exec without snapshot → invalid', async () => {
    await init()
    const r = await handle({ kind: 'exec', nonce: 'N', tool: 'ui_click', args: { target: 'e1' } }, SW)
    expect(r).toEqual({ ok: false, error: 'no_snapshot' })
  })

  it('double injection keeps one listener', async () => {
    const listeners: unknown[] = []
    ;(globalThis as unknown as { chrome: unknown }).chrome = {
      runtime: { id: 'ext-id', onMessage: { addListener: (fn: unknown) => listeners.push(fn) } },
    }
    delete (window as { __webagentCS?: boolean }).__webagentCS
    vi.resetModules()
    await import('../content')
    vi.resetModules()
    await import('../content')
    expect(listeners).toHaveLength(1)
    delete (globalThis as unknown as { chrome?: unknown }).chrome
  })

  it('foreign sender ignored', async () => {
    await init()
    expect(await handle({ kind: 'snapshot', nonce: 'N' }, { id: 'other-ext' })).toEqual({ ok: false, error: 'bad_sender' })
    const fromTab = { id: 'ext-id', tab: { id: 3 } } as chrome.runtime.MessageSender
    expect(await handle({ kind: 'init', nonce: 'X' }, fromTab)).toEqual({ ok: false, error: 'bad_sender' })
  })

  it('wrong nonce ignored', async () => {
    await init('N')
    expect(await handle({ kind: 'snapshot', nonce: 'guess' }, SW)).toEqual({ ok: false, error: 'bad_nonce' })
  })

  it('exec outcome never contains a value', async () => {
    await init()
    const snap = await handle({ kind: 'snapshot', nonce: 'N' }, SW)
    if (!snap.ok || snap.kind !== 'snapshot') throw new Error('no snapshot')
    const q = snap.payload.elements.find((e) => e.name === 'q')!
    const secret = 'my-unique-search-term-42'
    const r = await handle({ kind: 'exec', nonce: 'N', tool: 'ui_fill', args: { fields: [{ target: q.ref, value: secret }] } }, SW)
    expect(r.ok && r.kind === 'exec' && r.result.ok).toBe(true)
    expect((document.getElementById('q') as HTMLInputElement).value).toBe(secret)
    expect(JSON.stringify(r)).not.toContain(secret)
  })

  it('snapshot is redacted and never carries field values', async () => {
    await init()
    ;(document.getElementById('q') as HTMLInputElement).value = 'typed-by-user-77'
    const snap = await handle({ kind: 'snapshot', nonce: 'N' }, SW)
    expect(JSON.stringify(snap)).not.toContain('typed-by-user-77')
  })

  it('exec refused inside challenge overlay', async () => {
    document.body.insertAdjacentHTML('beforeend', '<div class="g-recaptcha" style="display:block"><button id="cb">I am not a bot</button></div>')
    const box = { left: 0, top: 0, right: 300, bottom: 80, width: 300, height: 80, x: 0, y: 0, toJSON: () => ({}) }
    ;(document.querySelector('.g-recaptcha') as HTMLElement).getBoundingClientRect = () => box as DOMRect
    ;(document.getElementById('cb') as HTMLElement).getBoundingClientRect = () => ({ ...box, left: 10, top: 10, right: 60, bottom: 40, width: 50, height: 30 }) as DOMRect
    await init()
    const snap = await handle({ kind: 'snapshot', nonce: 'N' }, SW)
    if (!snap.ok || snap.kind !== 'snapshot') throw new Error('no snapshot')
    expect(snap.challenge?.reason).toBe('challenge')
    const cb = snap.payload.elements.find((e) => e.label.includes('not a bot'))!
    let clicked = 0
    document.getElementById('cb')!.addEventListener('click', () => clicked++)
    const r = await handle({ kind: 'exec', nonce: 'N', tool: 'ui_click', args: { target: cb.ref } }, SW)
    expect(r.ok && r.kind === 'exec' && r.result.abort).toBe('refused_challenge')
    expect(clicked).toBe(0)
  })
  it('a synchronous change made by the step counts as an effect', async () => {
    document.getElementById('add')!.addEventListener('click', () => {
      document.body.insertAdjacentHTML('beforeend', '<p>Added Blue shirt to the cart.</p>')
    })
    await init()
    const snap = await handle({ kind: 'snapshot', nonce: 'N' }, SW)
    if (!snap.ok || snap.kind !== 'snapshot') throw new Error('no snapshot')
    const btn = snap.payload.elements.find((e) => e.label === 'Add to cart')!
    await handle({ kind: 'exec', nonce: 'N', tool: 'ui_click', args: { target: btn.ref } }, SW)
    const r = await handle({ kind: 'settle', nonce: 'N', quietMs: 20, maxMs: 200 }, SW)
    expect(r.ok && r.kind === 'settle' && r.effect).toBe('dom')
  })
})
