import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen } from '@testing-library/preact'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { CopilotWidget } from '../CopilotWidget'
import { DEFAULT_SIZE, loadSize } from '../size'
import type { ApiClient } from '../api'
import type { HostContext } from '../types'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'https://host.example/page' }

function makeApi(): ApiClient {
  return { chat: vi.fn(), confirm: vi.fn(),
  revise: vi.fn(), chatStream: vi.fn(() => new Promise<void>(() => {})) }
}

// Clear the size cookie between tests so one test's pick can't leak into the next.
afterEach(() => {
  document.cookie = 'copilot_size=; path=/; max-age=0'
})

describe('size preference', () => {
  it('defaults to medium when no cookie is set', () => {
    expect(loadSize()).toBe('md')
    expect(DEFAULT_SIZE).toBe('md')
  })

  it('ignores a garbage cookie value and falls back to the default', () => {
    document.cookie = 'copilot_size=enormous; path=/'
    expect(loadSize()).toBe('md')
  })
})

describe('CopilotWidget size lever', () => {
  it('applies data-cp-size="md" on the root by default', () => {
    const { container } = render(<CopilotWidget api={makeApi()} hostContext={hostContext} />)
    const wrapper = container.firstElementChild as HTMLElement
    expect(wrapper.getAttribute('data-cp-size')).toBe('md')
  })

  it('switches the root size and persists it when a size is picked in Settings', () => {
    const { container } = render(<CopilotWidget api={makeApi()} hostContext={hostContext} />)
    fireEvent.click(screen.getByRole('button', { name: 'Ask co-pilot' }))
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }))
    fireEvent.click(screen.getByRole('menuitemradio', { name: 'Large' }))

    const wrapper = container.firstElementChild as HTMLElement
    expect(wrapper.getAttribute('data-cp-size')).toBe('lg')
    expect(document.cookie).toContain('copilot_size=lg')
  })
})
