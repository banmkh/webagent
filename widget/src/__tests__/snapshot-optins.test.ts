// Extension opt-ins (plan rev 2 PR2 B2.1): deep traversal, redaction, allowCrossOriginTo.
// With the options off the payload must equal the pre-extension golden byte for byte.
import golden from './fixtures/snapshot_v1_golden.json'
import { beforeEach, describe, expect, it } from 'vitest'
import { maskSecretLike, preimage, redactUrl, takeSnapshot } from '../dom-snapshot'
import { executeUiStep } from '../dom-actions'
import { GOLDEN_PAGE } from './snapshot-golden-page'

beforeEach(() => {
  document.body.innerHTML = ''
  document.title = ''
})

const opts = (_registry: ReturnType<typeof takeSnapshot>['registry'], extra = {}) => ({
  doc: document,
  win: window as Window & typeof globalThis,
  expectedOrigin: window.location.origin,
  settleMs: 0,
  ...extra,
})

function frame(html: string): HTMLIFrameElement {
  const f = document.createElement('iframe')
  document.body.append(f)
  const d = f.contentDocument as Document
  d.open()
  d.write(`<!doctype html><body>${html}</body>`)
  d.close()
  return f
}

describe('parity', () => {
  it('deep:false redact:false payload equals v1 golden', () => {
    document.body.innerHTML = GOLDEN_PAGE
    document.title = 'Golden — Shop'
    expect(JSON.parse(JSON.stringify(takeSnapshot(document).payload))).toEqual(golden)
    expect(JSON.parse(JSON.stringify(takeSnapshot(document, { deep: false, redact: false }).payload))).toEqual(golden)
  })

  it('frame/in_shadow absent when not deep', () => {
    document.body.innerHTML = '<button>a</button>'
    const el = takeSnapshot(document).payload.elements[0]
    expect('frame' in el).toBe(false)
    expect('in_shadow' in el).toBe(false)
    const deep = takeSnapshot(document, { deep: true }).payload.elements[0]
    expect(deep.frame).toBe(0)
    expect(deep.in_shadow).toBe(false)
  })
})

describe('deep traversal', () => {
  it('deep traverses open shadow root', () => {
    document.body.innerHTML = '<button>top</button><div id="host"></div>'
    const sr = (document.getElementById('host') as HTMLElement).attachShadow({ mode: 'open' })
    sr.innerHTML = '<button>inside</button>'
    expect(takeSnapshot(document).payload.elements.map((e) => e.label)).toEqual(['top'])
    const deep = takeSnapshot(document, { deep: true }).payload.elements
    expect(deep.map((e) => [e.label, e.in_shadow])).toEqual([['top', false], ['inside', true]])
  })

  it('closed shadow root not traversed', () => {
    document.body.innerHTML = '<div id="host"></div>'
    const sr = (document.getElementById('host') as HTMLElement).attachShadow({ mode: 'closed' })
    sr.innerHTML = '<button>secret</button>'
    expect(takeSnapshot(document, { deep: true }).payload.elements).toEqual([])
  })

  it('hidden shadow host hides children', () => {
    document.body.innerHTML = '<div id="host" style="display:none"></div>'
    const sr = (document.getElementById('host') as HTMLElement).attachShadow({ mode: 'open' })
    sr.innerHTML = '<button>hidden</button>'
    expect(takeSnapshot(document, { deep: true }).payload.elements).toEqual([])
  })

  it('deep traverses same-origin srcdoc iframe', () => {
    document.body.innerHTML = '<button>top</button>'
    frame('<button>in frame</button>')
    const deep = takeSnapshot(document, { deep: true }).payload.elements
    expect(deep.map((e) => [e.label, e.frame])).toEqual([['top', 0], ['in frame', 1]])
    expect(takeSnapshot(document).payload.elements.map((e) => e.label)).toEqual(['top'])
  })

  it('hidden iframe hides its children', () => {
    const f = frame('<button>x</button>')
    f.style.display = 'none'
    expect(takeSnapshot(document, { deep: true }).payload.elements).toEqual([])
  })

  it('refs continuous across roots', () => {
    document.body.innerHTML = '<button>a</button><div id="host"></div><button>c</button>'
    ;(document.getElementById('host') as HTMLElement).attachShadow({ mode: 'open' }).innerHTML = '<button>b</button>'
    frame('<button>d</button>')
    const refs = takeSnapshot(document, { deep: true }).payload.elements.map((e) => e.ref)
    expect(refs).toEqual(['e1', 'e2', 'e3', 'e4'])
  })

  it('400 cap across roots', () => {
    document.body.innerHTML = Array.from({ length: 250 }, (_, i) => `<button>t${i}</button>`).join('') + '<div id="host"></div>'
    ;(document.getElementById('host') as HTMLElement).attachShadow({ mode: 'open' }).innerHTML =
      Array.from({ length: 250 }, (_, i) => `<button>s${i}</button>`).join('')
    const snap = takeSnapshot(document, { deep: true }).payload
    expect(snap.elements.length).toBe(400)
    expect(snap.truncated).toBe(true)
  })

  it('shadow content of an excluded root is excluded', () => {
    document.body.innerHTML = '<div id="widget"><div id="host"></div></div><button>page</button>'
    ;(document.getElementById('host') as HTMLElement).attachShadow({ mode: 'open' }).innerHTML = '<button>w</button>'
    const labels = takeSnapshot(document, { deep: true, exclude: document.getElementById('widget') }).payload.elements.map(
      (e) => e.label,
    )
    expect(labels).toEqual(['page'])
  })

  it('fill inside iframe uses iframe window setter', async () => {
    const f = frame('<input aria-label="Name" />')
    const snap = takeSnapshot(document, { deep: true })
    const out = await executeUiStep('ui_fill', { fields: [{ target: 'e1', value: 'Nguyen' }] }, snap.registry,
      opts(snap.registry, { deep: true }))
    expect(out.ok).toBe(true)
    expect((f.contentDocument!.querySelector('input') as HTMLInputElement).value).toBe('Nguyen')
  })

  it('click inside shadow root', async () => {
    document.body.innerHTML = '<div id="host"></div>'
    const sr = (document.getElementById('host') as HTMLElement).attachShadow({ mode: 'open' })
    sr.innerHTML = '<button>Go</button>'
    let clicked = 0
    sr.querySelector('button')!.addEventListener('click', () => clicked++)
    const snap = takeSnapshot(document, { deep: true })
    const out = await executeUiStep('ui_click', { target: 'e1' }, snap.registry, opts(snap.registry, { deep: true }))
    expect(out.ok).toBe(true)
    expect(clicked).toBe(1)
  })
})

describe('redaction', () => {
  it('redact strips non-route fragment and query values', () => {
    expect(redactUrl('https://a.com/p?token=abc&q=shoes#section')).toBe('https://a.com/p?token=…&q=…')
    expect(redactUrl('https://a.com/app#/cart?x=1')).toBe('https://a.com/app#/cart?x=1')
    expect(redactUrl('https://a.com/app#!/route')).toBe('https://a.com/app#!/route')
    expect(redactUrl('https://a.com/reset#access_token=xyz')).toBe('https://a.com/reset')
    document.body.innerHTML = '<a href="/x?session=s3cr3t#frag">x</a>'
    const el = takeSnapshot(document, { redact: true }).payload.elements[0]
    expect(el.href).toContain('session=…')
    expect(JSON.stringify(takeSnapshot(document, { redact: true }).payload)).not.toContain('s3cr3t')
  })

  it('page url redacted too', () => {
    window.history.replaceState(null, '', '/page?otp=123456#top')
    const payload = takeSnapshot(document, { redact: true }).payload
    expect(payload.url).not.toContain('123456')
    expect(takeSnapshot(document).payload.url).not.toContain('123456') // v1 never sent the query either
    window.history.replaceState(null, '', '/')
  })

  it('masks secret-like element text', () => {
    expect(maskSecretLike('card 4111 1111 1111 1111')).toBe('card [card]')
    expect(maskSecretLike('order 1234 5678 9012 3456')).toBe('order 1234 5678 9012 3456') // not Luhn-valid
    expect(maskSecretLike('GB82WEST12345698765432')).toBe('[iban]')
    expect(maskSecretLike('eyJhbGciOi.eyJzdWIiOi.sig-sig')).toBe('[token]')
    expect(maskSecretLike('api_key=abc123')).toBe('api_key=…')
    expect(maskSecretLike('ref a1b2c3d4e5f6g7h8i9j0k1l2m3')).toBe('ref [token]')
    expect(maskSecretLike('Add Blue shirt to cart — 250.000đ')).toBe('Add Blue shirt to cart — 250.000đ')
  })

  it('preimage stable after href masking', async () => {
    document.body.innerHTML = '<a href="/next?sid=abcdef123">Next</a>'
    let clicked = 0
    document.querySelector('a')!.addEventListener('click', (e) => {
      e.preventDefault()
      clicked++
    })
    const snap = takeSnapshot(document, { redact: true })
    const desc = snap.payload.elements[0]
    expect(snap.registry.get('e1')!.preimage).toBe(preimage(desc))
    const out = await executeUiStep('ui_click', { target: 'e1' }, snap.registry, opts(snap.registry, { redact: true }))
    expect(out.ok).toBe(true)
    expect(clicked).toBe(1)
  })
})

describe('allowCrossOriginTo', () => {
  it('allowCrossOriginTo permits only that origin', async () => {
    document.body.innerHTML = '<a href="https://partner.example/a">P</a><a href="https://evil.example/a">E</a>'
    for (const a of Array.from(document.querySelectorAll('a'))) a.addEventListener('click', (e) => e.preventDefault())
    const snap = takeSnapshot(document)
    const base = opts(snap.registry)
    expect((await executeUiStep('ui_click', { target: 'e1' }, snap.registry, base)).abort).toBe('refused_cross_origin')
    const allow = { ...base, allowCrossOriginTo: 'https://partner.example' }
    expect((await executeUiStep('ui_click', { target: 'e1' }, snap.registry, allow)).ok).toBe(true)
    expect((await executeUiStep('ui_click', { target: 'e2' }, snap.registry, allow)).abort).toBe('refused_cross_origin')
  })

  it('allowCrossOriginTo never permits _blank', async () => {
    document.body.innerHTML = '<a href="https://partner.example/a" target="_blank">P</a>'
    const snap = takeSnapshot(document)
    const out = await executeUiStep('ui_click', { target: 'e1' }, snap.registry,
      opts(snap.registry, { allowCrossOriginTo: 'https://partner.example' }))
    expect(out.abort).toBe('refused_cross_origin')
  })

  it('cross-origin form action stays refused even with allowCrossOriginTo', async () => {
    document.body.innerHTML = '<form action="https://partner.example/post"><button type="submit">Send</button></form>'
    const snap = takeSnapshot(document)
    const out = await executeUiStep('ui_click', { target: 'e1' }, snap.registry,
      opts(snap.registry, { allowCrossOriginTo: 'https://partner.example' }))
    expect(out.abort).toBe('refused_cross_origin')
  })
})
