import type { JSX } from 'react'
import { lexer } from 'marked'
import type { Token, Tokens } from 'marked'
import { safeHref } from './url'

const preWrap = { whiteSpace: 'pre-wrap' as const }

// Any token we don't have an explicit renderer for (including 'html', which marked emits for
// raw HTML in the source) is rendered as its literal source text, never parsed as markup or
// injected as raw HTML — JSX text children are auto-escaped by Preact.
function renderRaw(token: Token, key: number): JSX.Element {
  return (
    <span key={key} style={preWrap}>
      {token.raw}
    </span>
  )
}

function renderTokens(tokens: Token[]): (JSX.Element | string | null)[] {
  return tokens.map((token, i) => renderToken(token, i))
}

function renderToken(token: Token, key: number): JSX.Element | string | null {
  switch (token.type) {
    case 'space':
      return null
    case 'heading': {
      const depth = Math.min(6, Math.max(1, token.depth))
      const Tag = `h${depth}` as keyof JSX.IntrinsicElements
      return <Tag key={key}>{renderTokens(token.tokens ?? [])}</Tag>
    }
    case 'paragraph':
      return <p key={key}>{renderTokens(token.tokens ?? [])}</p>
    case 'list': {
      const items = (token.items as Tokens.ListItem[]).map((item, i) => (
        <li key={i}>{renderTokens(item.tokens)}</li>
      ))
      return token.ordered ? (
        <ol key={key}>{items}</ol>
      ) : (
        <ul key={key}>{items}</ul>
      )
    }
    case 'code':
      return (
        <pre key={key}>
          <code>{token.text}</code>
        </pre>
      )
    case 'strong':
      return <strong key={key}>{renderTokens(token.tokens ?? [])}</strong>
    case 'em':
      return <em key={key}>{renderTokens(token.tokens ?? [])}</em>
    case 'codespan':
      return <code key={key}>{token.text}</code>
    case 'text':
      return token.tokens ? <span key={key}>{renderTokens(token.tokens)}</span> : token.text
    case 'link': {
      const href = safeHref(token.href)
      const kids = renderTokens(token.tokens ?? [])
      return href === null ? (
        <span key={key}>{kids}</span>
      ) : (
        <a key={key} href={href} target="_blank" rel="noopener noreferrer">
          {kids}
        </a>
      )
    }
    case 'image':
      // No <img> rendering of model/citation-adjacent markdown: alt text only.
      return token.text
    default:
      return renderRaw(token, key)
  }
}

export function Markdown({ text }: { text: string }): JSX.Element {
  if (!text) {
    return <p style={preWrap}>{text}</p>
  }
  return <>{renderTokens(lexer(text))}</>
}
