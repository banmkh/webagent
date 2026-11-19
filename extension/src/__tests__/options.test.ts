import { describe, expect, it } from 'vitest'
import { parseAllowOrigins, validateBackend } from '../options-logic'
import { saveOptions } from '../options'
import { fakeChrome } from './fake-chrome'

describe('options', () => {
  it('options rejects http non-loopback', () => {
    expect(validateBackend('http://agent.example').ok).toBe(false)
    expect(validateBackend('http://192.168.1.5:8000').ok).toBe(false)
    expect(validateBackend('ftp://agent.example').ok).toBe(false)
    expect(validateBackend('https://u:p@agent.example').ok).toBe(false)
    expect(validateBackend('http://localhost:8000')).toEqual({ ok: true, origin: 'http://localhost:8000' })
    expect(validateBackend('http://127.0.0.1:8000/x')).toEqual({ ok: true, origin: 'http://127.0.0.1:8000' })
    expect(validateBackend(' https://agent.example/path ')).toEqual({ ok: true, origin: 'https://agent.example' })
  })

  it('options stores token locally and requests backend origin', async () => {
    const fc = fakeChrome()
    fc.local.backend = 'https://old.example'
    fc.local.auth = { token: 'wa_pt_x', kind: 'guest', username: null }
    const r = await saveOptions(fc.chrome, 'https://agent.example', 'http://localhost:5173')
    expect(r.ok).toBe(true)
    expect(fc.chrome.permissions.request).toHaveBeenCalledWith({ origins: ['https://agent.example/*'] })
    expect(fc.local.backend).toBe('https://agent.example')
    expect(fc.local.allowOrigins).toEqual(['http://localhost:5173'])
    expect(fc.local.auth).toBeUndefined() // a token belongs to one server
    expect(fc.session).toEqual({})
  })

  it('permission refused → nothing saved', async () => {
    const fc = fakeChrome()
    fc.requestResult.value = false
    const r = await saveOptions(fc.chrome, 'https://agent.example', '')
    expect(r.ok).toBe(false)
    expect(fc.local.backend).toBeUndefined()
  })

  it('allow list accepts only local origins', () => {
    expect(parseAllowOrigins('http://localhost:5173\nhttp://192.168.1.4:8080\n')).toEqual({
      ok: true, origins: ['http://localhost:5173', 'http://192.168.1.4:8080'],
    })
    expect(parseAllowOrigins('https://www.paypal.com').ok).toBe(false)
    expect(parseAllowOrigins('https://example.com').ok).toBe(false)
    expect(parseAllowOrigins('javascript:alert(1)').ok).toBe(false)
  })
})
