import '@testing-library/jest-dom/vitest'
import { fireEvent, render, screen } from '@testing-library/preact'
import { describe, expect, it, vi } from 'vitest'
import { CopilotWidget } from '../CopilotWidget'
import { safeColor } from '../color'
import type { ApiClient } from '../api'
import type { HostContext } from '../types'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'https://host.example/page' }

function makeApi(): ApiClient {
  return { chat: vi.fn(), confirm: vi.fn(),
  revise: vi.fn(), chatStream: vi.fn(() => new Promise<void>(() => {})) }
}

describe('safeColor', () => {
  it('accepts hex colors of every valid length', () => {
    expect(safeColor('#f00')).toBe('#f00')
    expect(safeColor('#ff0000')).toBe('#ff0000')
    expect(safeColor('#ff0000cc')).toBe('#ff0000cc')
  })

  it('accepts alphabetic named colors', () => {
    expect(safeColor('indigo')).toBe('indigo')
    expect(safeColor('red')).toBe('red')
  })

  it('accepts rgb/rgba/hsl/hsla functional notation', () => {
    expect(safeColor('rgb(79, 70, 229)')).toBe('rgb(79, 70, 229)')
    expect(safeColor('rgba(79, 70, 229, .4)')).toBe('rgba(79, 70, 229, .4)')
    expect(safeColor('hsl(243, 75%, 59%)')).toBe('hsl(243, 75%, 59%)')
  })

  it('rejects a stylesheet-breakout attempt', () => {
    expect(safeColor('red;} body{background:url(https://evil.example)}')).toBeNull()
  })

  it('rejects url() and other non-color functions', () => {
    expect(safeColor('url(javascript:alert(1))')).toBeNull()
    expect(safeColor('expression(alert(1))')).toBeNull()
  })

  it('rejects an empty or whitespace-only value', () => {
    expect(safeColor('')).toBeNull()
    expect(safeColor('   ')).toBeNull()
  })
})

describe('CopilotWidget theming', () => {
  it('applies a valid accent as the --copilot-accent custom property', () => {
    const { container } = render(<CopilotWidget api={makeApi()} hostContext={hostContext} accent="#ff0000" />)
    const wrapper = container.firstElementChild as HTMLElement
    expect(wrapper.style.getPropertyValue('--copilot-accent')).toBe('#ff0000')
  })

  it('falls back to the default accent and never lets a CSS-breakout string reach the DOM', () => {
    const malicious = 'red;} body{background:url(https://evil.example)}'
    const { container } = render(<CopilotWidget api={makeApi()} hostContext={hostContext} accent={malicious} />)
    const wrapper = container.firstElementChild as HTMLElement

    expect(wrapper.style.getPropertyValue('--copilot-accent')).toBe('#20242c')
    expect(container.innerHTML).not.toContain('evil.example')
    expect(container.innerHTML).not.toContain('body{')
  })

  it('uses the default accent when none is provided', () => {
    const { container } = render(<CopilotWidget api={makeApi()} hostContext={hostContext} />)
    const wrapper = container.firstElementChild as HTMLElement
    expect(wrapper.style.getPropertyValue('--copilot-accent')).toBe('#20242c')
  })

  it('positions the toggle button on the right by default', () => {
    render(<CopilotWidget api={makeApi()} hostContext={hostContext} />)
    const button = screen.getByRole('button', { name: 'Ask co-pilot' })
    expect(button.style.right).toBe('24px')
    expect(button.style.left).toBe('')
  })

  it('positions the toggle button on the left when position="left"', () => {
    render(<CopilotWidget api={makeApi()} hostContext={hostContext} position="left" />)
    const button = screen.getByRole('button', { name: 'Ask co-pilot' })
    expect(button.style.left).toBe('24px')
    expect(button.style.right).toBe('')
  })

  it('treats any non-"left" position value as right (including garbage input)', () => {
    render(<CopilotWidget api={makeApi()} hostContext={hostContext} position="not-a-real-side" />)
    const button = screen.getByRole('button', { name: 'Ask co-pilot' })
    expect(button.style.right).toBe('24px')
  })

  it('renders a custom title, escaped as plain text, in the open panel header', () => {
    render(<CopilotWidget api={makeApi()} hostContext={hostContext} title="<b>Evil</b> Bot" />)
    fireEvent.click(screen.getByRole('button', { name: 'Ask co-pilot' }))

    // The full string renders escaped as one text node; the header's own <b> (the
    // assistant name) holds it verbatim, and no injected bold "Evil" element exists.
    expect(screen.getByText('<b>Evil</b> Bot')).toBeInTheDocument()
    expect(screen.queryByText('Evil')).toBeNull()
  })

  it('defaults the header title to "Co-pilot" when none is provided', () => {
    render(<CopilotWidget api={makeApi()} hostContext={hostContext} />)
    fireEvent.click(screen.getByRole('button', { name: 'Ask co-pilot' }))

    expect(screen.getByText('Co-pilot')).toBeInTheDocument()
  })
})
