// A minimal in-memory chrome.* for unit tests (storage, permissions, runtime ports, tabs).
import { vi } from 'vitest'

export interface FakeChrome {
  chrome: typeof chrome
  local: Record<string, unknown>
  session: Record<string, unknown>
  granted: Set<string>
  posted: unknown[]
  requestResult: { value: boolean }
  failSessionSet: { value: boolean }
  portListeners: Array<(msg: unknown) => void>
  tabs: Map<number, { id: number; url: string; status: string }>
}

function area(store: Record<string, unknown>, fail?: { value: boolean }) {
  return {
    get: vi.fn(async (keys?: string | string[]) => {
      if (keys === undefined) return { ...store }
      const list = Array.isArray(keys) ? keys : [keys]
      const out: Record<string, unknown> = {}
      for (const k of list) if (k in store) out[k] = structuredClone(store[k])
      return out
    }),
    set: vi.fn(async (v: Record<string, unknown>) => {
      if (fail?.value) throw new Error('QUOTA_BYTES quota exceeded')
      for (const [k, val] of Object.entries(v)) store[k] = structuredClone(val)
    }),
    remove: vi.fn(async (keys: string | string[]) => {
      for (const k of Array.isArray(keys) ? keys : [keys]) delete store[k]
    }),
  }
}

export function fakeChrome(): FakeChrome {
  const local: Record<string, unknown> = {}
  const session: Record<string, unknown> = {}
  const granted = new Set<string>()
  const posted: unknown[] = []
  const portListeners: Array<(msg: unknown) => void> = []
  const requestResult = { value: true }
  const failSessionSet = { value: false }
  const tabs = new Map<number, { id: number; url: string; status: string }>()
  const c = {
    runtime: {
      id: 'ext-id',
      getManifest: () => ({ version: '0.1.0' }),
      openOptionsPage: vi.fn(async () => undefined),
      connect: vi.fn(() => ({
        postMessage: (m: unknown) => posted.push(m),
        onMessage: { addListener: (fn: (m: unknown) => void) => portListeners.push(fn) },
        onDisconnect: { addListener: () => undefined },
      })),
    },
    storage: { local: area(local), session: area(session, failSessionSet) },
    permissions: {
      contains: vi.fn(async ({ origins }: { origins: string[] }) => origins.every((o) => granted.has(o))),
      request: vi.fn(async ({ origins }: { origins: string[] }) => {
        if (requestResult.value) origins.forEach((o) => granted.add(o))
        return requestResult.value
      }),
    },
    tabs: {
      query: vi.fn(async () => [...tabs.values()].slice(0, 1)),
      get: vi.fn(async (id: number) => {
        const t = tabs.get(id)
        if (!t) throw new Error('no tab')
        return { ...t }
      }),
    },
  }
  return { chrome: c as unknown as typeof chrome, local, session, granted, posted, requestResult, failSessionSet, portListeners, tabs }
}
