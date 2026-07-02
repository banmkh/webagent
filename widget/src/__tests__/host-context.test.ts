import { beforeEach, describe, expect, it, vi } from 'vitest'
import { buildHostContext, getOrCreateAnonId } from '../host-context'

const SESSION_REF_KEY = '__copilot_session_ref__'

beforeEach(() => {
  localStorage.clear()
})

describe('getOrCreateAnonId', () => {
  it('returns the same id across two calls and persists it under the namespaced key', () => {
    const first = getOrCreateAnonId()
    const second = getOrCreateAnonId()

    expect(second).toBe(first)
    expect(localStorage.getItem(SESSION_REF_KEY)).toBe(first)
  })

  it('falls back to a non-crypto id when crypto.randomUUID is unavailable', () => {
    vi.stubGlobal('crypto', {})

    try {
      const id = getOrCreateAnonId()
      expect(id).toMatch(/^anon-/)
      expect(localStorage.getItem(SESSION_REF_KEY)).toBe(id)
    } finally {
      vi.unstubAllGlobals()
    }
  })

  it('still returns an id when localStorage throws (e.g. private-browsing mode)', () => {
    const getSpy = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('storage disabled')
    })

    try {
      const id = getOrCreateAnonId()
      expect(id).toBeTruthy()
    } finally {
      getSpy.mockRestore()
    }
  })
})

describe('buildHostContext', () => {
  it('captures page_url from location and defaults user_ref to the anon session_ref', () => {
    const ctx = buildHostContext()

    expect(ctx.page_url).toBe(location.href)
    expect(ctx.session_ref).toBe(getOrCreateAnonId())
    expect(ctx.user_ref).toBe(ctx.session_ref)
  })

  it('uses the explicit userRef when provided', () => {
    const ctx = buildHostContext({ userRef: 'explicit-user' })

    expect(ctx.user_ref).toBe('explicit-user')
    expect(ctx.session_ref).toBe(getOrCreateAnonId())
  })
})
