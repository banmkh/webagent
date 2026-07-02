import { describe, expect, it } from 'vitest'
import { createSSEParser } from '../sse'

describe('createSSEParser', () => {
  it('parses a single complete message with event and data', () => {
    const parser = createSSEParser()
    const messages = parser.push('event: token\ndata: {"text":"hi"}\n\n')
    expect(messages).toEqual([{ event: 'token', data: '{"text":"hi"}' }])
  })

  it('defaults to event "message" when no event: line is present', () => {
    const parser = createSSEParser()
    const messages = parser.push('data: hello\n\n')
    expect(messages).toEqual([{ event: 'message', data: 'hello' }])
  })

  it('yields nothing for a partial message split across chunks, then the message once complete', () => {
    const parser = createSSEParser()
    expect(parser.push('event: token\ndata: {"tex')).toEqual([])
    expect(parser.push('t":"hi"}\n\n')).toEqual([{ event: 'token', data: '{"text":"hi"}' }])
  })

  it('splits the boundary itself across two chunks', () => {
    const parser = createSSEParser()
    expect(parser.push('event: token\ndata: x\n')).toEqual([])
    expect(parser.push('\n')).toEqual([{ event: 'token', data: 'x' }])
  })

  it('yields multiple messages delivered in a single chunk', () => {
    const parser = createSSEParser()
    const messages = parser.push('event: token\ndata: a\n\nevent: token\ndata: b\n\n')
    expect(messages).toEqual([
      { event: 'token', data: 'a' },
      { event: 'token', data: 'b' },
    ])
  })

  it('joins multiple data: lines within one block with newlines', () => {
    const parser = createSSEParser()
    const messages = parser.push('event: result\ndata: line one\ndata: line two\n\n')
    expect(messages).toEqual([{ event: 'result', data: 'line one\nline two' }])
  })

  it('ignores a block with no data: lines', () => {
    const parser = createSSEParser()
    const messages = parser.push(': keep-alive comment\n\nevent: token\ndata: x\n\n')
    expect(messages).toEqual([{ event: 'token', data: 'x' }])
  })

  it('normalizes CRLF and CR-only line endings', () => {
    const parser = createSSEParser()
    expect(parser.push('event: token\r\ndata: a\r\n\r\n')).toEqual([{ event: 'token', data: 'a' }])
    const parser2 = createSSEParser()
    expect(parser2.push('event: token\rdata: b\r\r')).toEqual([{ event: 'token', data: 'b' }])
  })

  it('flush() recovers a final message left without a trailing blank line', () => {
    const parser = createSSEParser()
    expect(parser.push('event: result\ndata: {"status":"answered"}')).toEqual([])
    expect(parser.flush()).toEqual([{ event: 'result', data: '{"status":"answered"}' }])
  })

  it('flush() yields nothing when the buffer is empty or whitespace-only', () => {
    const parser = createSSEParser()
    parser.push('event: token\ndata: a\n\n')
    expect(parser.flush()).toEqual([])

    const parser2 = createSSEParser()
    parser2.push('   \n')
    expect(parser2.flush()).toEqual([])
  })
})
