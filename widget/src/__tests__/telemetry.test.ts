import { afterEach, describe, expect, it, vi } from 'vitest'
import { configureTelemetry, emit, flush, telemetryEnabled } from '../telemetry'
import { readConfigFromScript } from '../auto-core'

afterEach(() => configureTelemetry(null))

function fakeFetch() {
  return vi.fn(async () => ({ ok: true, status: 204 }) as Response)
}

describe('telemetry', () => {
  it('is a no-op until configured (default widget sends nothing)', async () => {
    expect(telemetryEnabled()).toBe(false)
    emit('panel_open')
    await flush()
    // nothing to assert on a fetch that was never given — the queue must simply stay empty:
    const f = fakeFetch()
    configureTelemetry({ apiBase: 'https://api.test', fetchImpl: f })
    await flush()
    expect(f).not.toHaveBeenCalled()
  })

  it('batches events to /v1/events with auth and identity', async () => {
    const f = fakeFetch()
    configureTelemetry({ apiBase: 'https://api.test', serviceToken: 'tok', sessionRef: 's1', userRef: 'u1', fetchImpl: f })
    emit('panel_open')
    emit('message_sent', { chars: 5 })
    await flush()
    expect(f).toHaveBeenCalledTimes(1)
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('https://api.test/v1/events')
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer tok')
    const body = JSON.parse(init.body as string)
    expect(body.source).toBe('widget')
    expect(body.session_ref).toBe('s1')
    expect(body.user_ref).toBe('u1')
    expect(body.events.map((e: { kind: string }) => e.kind)).toEqual(['panel_open', 'message_sent'])
    expect(body.events[1].data).toEqual({ chars: 5 })
  })

  it('drops invalid kinds and never throws on network failure', async () => {
    const f = vi.fn(async () => {
      throw new Error('offline')
    })
    configureTelemetry({ apiBase: 'https://api.test', fetchImpl: f as unknown as typeof fetch })
    emit('Bad Kind')
    emit('ok_kind')
    await expect(flush()).resolves.toBeUndefined()
    const body = JSON.parse((f.mock.calls[0] as unknown as [string, RequestInit])[1].body as string)
    expect(body.events).toHaveLength(1)
  })

  it('flushes immediately once a batch fills', async () => {
    const f = fakeFetch()
    configureTelemetry({ apiBase: 'https://api.test', fetchImpl: f, flushMs: 60_000 })
    for (let i = 0; i < 20; i++) emit('tick', { i })
    await Promise.resolve()
    expect(f).toHaveBeenCalledTimes(1)
  })

  it('data-telemetry="on" opts in; absent stays off', () => {
    const on = document.createElement('script')
    on.dataset.apiBase = 'https://api.test'
    on.dataset.telemetry = 'on'
    expect(readConfigFromScript(on)?.telemetry).toBe(true)
    const off = document.createElement('script')
    off.dataset.apiBase = 'https://api.test'
    expect(readConfigFromScript(off)?.telemetry).toBeUndefined()
  })
})
