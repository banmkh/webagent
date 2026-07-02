import { act, fireEvent } from '@testing-library/preact'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { AutoConfig } from '../auto-core'

// React's createRoot().render() (used by mountCopilot) schedules work; act() flushes it
// synchronously so assertions can inspect the rendered shadow DOM immediately.
// @testing-library/preact's act is preact/test-utils' act, which correctly matches the
// preact/compat runtime the Preact alias routes react-dom/client's createRoot through.

function makeScript(attrs: Record<string, string>): HTMLScriptElement {
  const el = document.createElement('script')
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value)
  return el
}

function stubFetchOk(): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn().mockResolvedValue({
    ok: true,
    status: 200,
    json: async () => ({ status: 'answered', answer: 'hi' }),
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

async function mount(
  initFromConfig: (cfg: AutoConfig) => (() => void) | undefined,
  cfg: AutoConfig,
): Promise<void> {
  await act(async () => {
    initFromConfig(cfg)
  })
}

beforeEach(() => {
  vi.resetModules()
})

afterEach(() => {
  document.getElementById('copilot-host-root')?.remove()
  document.body.innerHTML = ''
  localStorage.clear()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('readConfigFromScript', () => {
  it('reads the full config from a constructed <script> tag', async () => {
    const { readConfigFromScript } = await import('../auto-core')
    const el = makeScript({
      'data-api-base': 'https://api.example',
      'data-service-token': 'tok-1',
      'data-user-ref': 'user-1',
    })

    expect(readConfigFromScript(el)).toEqual({
      apiBase: 'https://api.example',
      serviceToken: 'tok-1',
      userRef: 'user-1',
    })
  })

  it('returns null when there is no script element to read', async () => {
    const { readConfigFromScript } = await import('../auto-core')

    expect(readConfigFromScript(null)).toBeNull()
  })

  it('returns null and stays silent when a bare script tag has no data-api-base (host may call window.Copilot.init manually)', async () => {
    const { readConfigFromScript } = await import('../auto-core')
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const el = makeScript({ src: './copilot-embed.iife.js' })

    expect(readConfigFromScript(el)).toBeNull()
    expect(errorSpy).not.toHaveBeenCalled()
  })

  it('returns null and warns when the tag carries other copilot config but is missing data-api-base', async () => {
    const { readConfigFromScript } = await import('../auto-core')
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const el = makeScript({ 'data-user-ref': 'user-1' })

    expect(readConfigFromScript(el)).toBeNull()
    expect(errorSpy).toHaveBeenCalledWith('[Copilot] data-api-base is required')
  })

  it('reads data-accent/data-position/data-title theming attributes', async () => {
    const { readConfigFromScript } = await import('../auto-core')
    const el = makeScript({
      'data-api-base': 'https://api.example',
      'data-accent': '#ff0000',
      'data-position': 'left',
      'data-title': 'Help Desk',
    })

    expect(readConfigFromScript(el)).toEqual({
      apiBase: 'https://api.example',
      accent: '#ff0000',
      position: 'left',
      title: 'Help Desk',
    })
  })
})

describe('auto entry init export', () => {
  // The IIFE entry (`auto.ts`) exports only `init`; the Rollup lib-mode wrapper (`name:
  // 'Copilot'` in vite.config.auto.ts) is what actually assigns `window.Copilot` to this
  // module's exports in the *built* bundle — that wrapper does not run when this file is
  // imported as a plain ES module here, so `window.Copilot` itself isn't asserted on in this
  // jsdom suite. The exact shape of the shipped global (`{ init }` only, no internal seams
  // leaking) is verified by inspecting `dist/copilot-embed.iife.js` after building (see
  // handoff report). Here we exercise the real `init` function the bundle exposes.
  it('exports init, which mounts the widget the same way window.Copilot.init would in the built bundle', async () => {
    const { init } = await import('../auto')

    await act(async () => {
      init({ apiBase: 'https://api.example' })
    })

    expect(document.getElementById('copilot-host-root')).not.toBeNull()
  })
})

describe('initFromConfig mounting', () => {
  it('creates #copilot-host-root with an attached open shadow root', async () => {
    const { initFromConfig } = await import('../auto-core')

    await mount(initFromConfig, { apiBase: 'https://api.example' })

    const hostDiv = document.getElementById('copilot-host-root')
    expect(hostDiv).not.toBeNull()
    expect(hostDiv!.shadowRoot).not.toBeNull()
    expect(hostDiv!.shadowRoot!.mode).toBe('open')
  })

  it('mounts only a single host node when called twice (double-init guard)', async () => {
    const { initFromConfig } = await import('../auto-core')

    await mount(initFromConfig, { apiBase: 'https://api.example' })
    await mount(initFromConfig, { apiBase: 'https://api.example' })

    expect(document.querySelectorAll('#copilot-host-root')).toHaveLength(1)
  })

  it('does not call /v1/confirm (or anything else) between init and a simulated click (no-auto-send invariant)', async () => {
    const fetchMock = stubFetchOk()
    const { initFromConfig } = await import('../auto-core')

    await mount(initFromConfig, { apiBase: 'https://api.example', serviceToken: 'super-secret-token' })

    const hostDiv = document.getElementById('copilot-host-root')!
    const button = hostDiv.shadowRoot!.querySelector('button') as HTMLButtonElement
    await act(async () => {
      fireEvent.click(button)
    })

    expect(fetchMock).not.toHaveBeenCalled()
    const confirmCalls = fetchMock.mock.calls.filter(([url]) => String(url).includes('/v1/confirm'))
    expect(confirmCalls).toHaveLength(0)
  })

  it('forwards data-title/data-position through to the mounted widget', async () => {
    const { initFromConfig } = await import('../auto-core')

    await mount(initFromConfig, { apiBase: 'https://api.example', title: 'Help Desk', position: 'left' })

    const hostDiv = document.getElementById('copilot-host-root')!
    const toggle = hostDiv.shadowRoot!.querySelector('button') as HTMLButtonElement
    expect(toggle.style.left).toBe('24px')
    expect(toggle.style.right).toBe('')

    await act(async () => {
      fireEvent.click(toggle)
    })
    expect(hostDiv.shadowRoot!.textContent).toContain('Help Desk')
  })

  it('never exposes the serviceToken in the DOM or in console output', async () => {
    stubFetchOk()
    const errorSpy = vi.spyOn(console, 'error').mockImplementation(() => {})
    const warnSpy = vi.spyOn(console, 'warn').mockImplementation(() => {})
    const logSpy = vi.spyOn(console, 'log').mockImplementation(() => {})
    const { initFromConfig } = await import('../auto-core')
    const token = 'super-secret-token-xyz'

    await mount(initFromConfig, { apiBase: 'https://api.example', serviceToken: token })

    const hostDiv = document.getElementById('copilot-host-root')!
    expect(document.body.innerHTML).not.toContain(token)
    expect(hostDiv.shadowRoot!.innerHTML).not.toContain(token)
    for (const spy of [errorSpy, warnSpy, logSpy]) {
      for (const call of spy.mock.calls) {
        expect(call.join(' ')).not.toContain(token)
      }
    }
  })
})
