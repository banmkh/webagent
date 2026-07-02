import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/preact'
import { describe, expect, it } from 'vitest'
import { Markdown } from '../markdown'

describe('Markdown rendering', () => {
  it('renders headings, emphasis, code, lists and links as real elements, not literal markup', () => {
    const { container } = render(
      <Markdown
        text={'# Title\n\n**bold** and *emphasis* and `snippet`\n\n- one\n- two\n\n[docs](https://example.com/docs)'}
      />,
    )

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Title')
    expect(screen.getByText('bold').tagName).toBe('STRONG')
    expect(screen.getByText('emphasis').tagName).toBe('EM')
    expect(screen.getByText('snippet').tagName).toBe('CODE')

    const items = screen.getAllByRole('listitem')
    expect(items.map((li) => li.textContent)).toEqual(['one', 'two'])

    const link = screen.getByRole('link', { name: 'docs' })
    expect(link).toHaveAttribute('href', 'https://example.com/docs')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')

    expect(container.textContent).not.toContain('**')
    expect(container.textContent).not.toContain('# ')
  })

  it('renders ordered lists as <ol>', () => {
    const { container } = render(<Markdown text={'1. first\n2. second'} />)
    expect(container.querySelector('ol')).not.toBeNull()
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
  })

  it('renders fenced code blocks as <pre><code> with literal content', () => {
    const { container } = render(<Markdown text={'```\nconst a = "<b>&"\n```'} />)
    const code = container.querySelector('pre > code')
    expect(code).not.toBeNull()
    expect(code?.textContent).toBe('const a = "<b>&"')
    expect(code?.querySelector('b')).toBeNull()
  })

  it('renders empty text as a pre-wrap paragraph without crashing', () => {
    const { container } = render(<Markdown text="" />)
    expect(container.querySelector('p')).not.toBeNull()
  })
})

describe('Markdown security', () => {
  it('renders a javascript: link as plain text with no anchor', () => {
    render(<Markdown text="[click me](javascript:alert(1))" />)
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
    expect(screen.getByText('click me')).toBeInTheDocument()
  })

  it('renders a data: link as plain text with no anchor', () => {
    render(<Markdown text="[click me](data:text/html,<script>alert(1)</script>)" />)
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })

  it('renders raw <img onerror> as literal escaped text, never an element', () => {
    const { container } = render(<Markdown text={'before\n\n<img src=x onerror=alert(1)>\n\nafter'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('<img src=x onerror=alert(1)>')
  })

  it('renders a raw <script> block as literal escaped text, never an element', () => {
    const { container } = render(<Markdown text={'<script>alert(1)</script>'} />)
    expect(container.querySelector('script')).toBeNull()
    expect(container.textContent).toContain('<script>alert(1)</script>')
  })

  it('renders inline raw HTML inside a paragraph as literal text with no element or handler', () => {
    const { container } = render(<Markdown text={'hello <b onclick=alert(1)>hi</b> there'} />)
    expect(container.querySelector('b')).toBeNull()
    expect(container.textContent).toContain('<b onclick=alert(1)>')
  })

  it('renders inline code containing <b> and & as escaped text, not entities or elements', () => {
    const { container } = render(<Markdown text={'`a <b> & c`'} />)
    const code = container.querySelector('code')
    expect(code?.textContent).toBe('a <b> & c')
    expect(code?.querySelector('b')).toBeNull()
  })

  it('never renders <img> for image markdown — alt text only', () => {
    const { container } = render(<Markdown text={'![diagram](https://example.com/x.png)'} />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('diagram')
  })
})

describe('static guard', () => {
  it('widget source never uses dangerouslySetInnerHTML or innerHTML', () => {
    const sources = import.meta.glob(['../**/*.{ts,tsx}', '!../**/__tests__/**'], {
      query: '?raw',
      import: 'default',
      eager: true,
    }) as Record<string, string>
    const files = Object.keys(sources)
    expect(files.length).toBeGreaterThan(0)
    const offenders = files.filter((f) => /dangerouslySetInnerHTML|innerHTML/.test(sources[f]))
    expect(offenders).toEqual([])
  })
})
