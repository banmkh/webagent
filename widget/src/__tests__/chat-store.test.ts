import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { clearChat, normalizeTurns, persistChat, rehydrateChat } from '../chat-store'
import type { Turn } from '../reducer'
import type { AgentResult, Citation } from '../types'

const COOKIE = '__copilot_chat__'

function clearCookie(): void {
  document.cookie = `${COOKIE}=; Path=/; Max-Age=0`
}

function readCookieValue(): string | null {
  const m = document.cookie.match(new RegExp(`(?:^|; )${COOKIE}=([^;]*)`))
  return m ? m[1] : null
}

// Mirror the store's UTF-8 base64 so tests can hand-craft cookie envelopes.
function encode(json: string): string {
  return btoa(String.fromCharCode(...new TextEncoder().encode(json)))
}
function writeEnvelopeCookie(env: unknown): void {
  document.cookie = `${COOKIE}=${encode(JSON.stringify(env))}; Path=/`
}

const user = (text: string): Turn => ({ role: 'user', text })
const answered = (answer: string, citations?: Citation[]): Turn => ({
  role: 'assistant',
  result: { status: 'answered', answer, ...(citations ? { citations } : {}) } as AgentResult,
})
const confirm = (): Turn => ({
  role: 'assistant',
  result: { status: 'needs_confirmation', plan: { action_name: 'x', action_args: {}, sensitivity: 'L2', plan_id: 'p1' } } as AgentResult,
})

beforeEach(clearCookie)
afterEach(() => {
  vi.useRealTimers()
  clearCookie()
})

describe('chat-store', () => {
  it('round-trips user + assistant turns through an opaque base64 cookie', () => {
    const turns = [user('hi'), answered('hello there', [{ source: 's', title: 't', url: 'https://x' }])]
    persistChat('s1', turns)
    const raw = readCookieValue()
    expect(raw).not.toBeNull()
    // stored value is base64, not readable JSON
    expect(raw).not.toContain('hello there')
    expect(rehydrateChat('s1')).toEqual(turns)
  })

  it('survives a Unicode (emoji/CJK) round-trip', () => {
    const turns = [user('価格は？ 🎮'), answered('割引は 20% です 🎉')]
    persistChat('s1', turns)
    expect(rehydrateChat('s1')).toEqual(turns)
  })

  it('caps to the byte budget, keeping the newest turns', () => {
    const big = 'x'.repeat(400)
    const turns: Turn[] = Array.from({ length: 30 }, (_, i) => answered(`${i}-${big}`))
    persistChat('s1', turns)
    const raw = readCookieValue()!
    expect(raw.length).toBeLessThanOrEqual(3500)
    const out = rehydrateChat('s1')!
    expect(out.length).toBeLessThan(turns.length)
    // newest kept, oldest dropped
    const lastText = (out[out.length - 1] as { result: { answer: string } }).result.answer
    expect(lastText.startsWith('29-')).toBe(true)
    expect(JSON.stringify(out)).not.toContain('"0-')
  })

  it('drops transient streaming/cancelled turns', () => {
    const turns: Turn[] = [
      user('q'),
      { role: 'assistant-streaming', text: 'partial' },
      { role: 'assistant-cancelled' },
      answered('final'),
    ]
    expect(normalizeTurns(turns).some((t) => (t as Turn).role.startsWith('assistant-') && (t as Turn).role !== 'assistant')).toBe(false)
    persistChat('s1', turns)
    const out = rehydrateChat('s1')!
    expect(out.some((t) => t.role === 'assistant-streaming' || t.role === 'assistant-cancelled')).toBe(false)
    expect(out).toEqual([user('q'), answered('final')])
  })

  it('strips a TRAILING actionable prompt but keeps a non-trailing one', () => {
    expect(normalizeTurns([user('a'), confirm()])).toEqual([user('a')])
    const nonTrailing = [user('a'), confirm(), user('b'), answered('ok')]
    expect(normalizeTurns(nonTrailing)).toEqual(nonTrailing)
  })

  it('returns null on session_ref mismatch', () => {
    persistChat('old', [user('a'), answered('b')])
    expect(rehydrateChat('new')).toBeNull()
  })

  it('returns null once the 24h TTL has elapsed', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-07-10T00:00:00Z'))
    persistChat('s1', [user('a'), answered('b')])
    vi.setSystemTime(new Date('2026-07-11T01:00:00Z')) // +25h
    expect(rehydrateChat('s1')).toBeNull()
  })

  it('returns null on a schema-version mismatch', () => {
    writeEnvelopeCookie({ v: 999, sref: 's1', ts: Date.now(), turns: [user('a')] })
    expect(rehydrateChat('s1')).toBeNull()
  })

  it('returns null and does not throw on a corrupt cookie', () => {
    document.cookie = `${COOKIE}=@@notbase64@@; Path=/`
    expect(() => rehydrateChat('s1')).not.toThrow()
    expect(rehydrateChat('s1')).toBeNull()
  })

  it('clearChat removes the cookie', () => {
    persistChat('s1', [user('a'), answered('b')])
    clearChat()
    expect(rehydrateChat('s1')).toBeNull()
    expect(readCookieValue()).toBeNull()
  })

  it('swallows a write failure (disabled storage) without throwing', () => {
    const spy = vi.spyOn(document, 'cookie', 'set').mockImplementation(() => {
      throw new Error('blocked')
    })
    expect(() => persistChat('s1', [user('a'), answered('b')])).not.toThrow()
    spy.mockRestore()
  })
})
