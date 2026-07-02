export interface SSEMessage {
  event: string
  data: string
}

function parseBlock(block: string): SSEMessage | null {
  let event = 'message'
  const dataLines: string[] = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) {
      event = line.slice('event:'.length).trimStart()
    } else if (line.startsWith('data:')) {
      dataLines.push(line.slice('data:'.length).trimStart())
    }
    // id:/retry:/comment (":"-prefixed) lines are not used by this contract; ignored.
  }
  if (dataLines.length === 0) return null
  return { event, data: dataLines.join('\n') }
}

export interface SSEParser {
  push: (chunk: string) => SSEMessage[]
  flush: () => SSEMessage[]
}

// Buffers raw text across fetch-stream chunk boundaries and yields complete SSE messages
// (blocks separated by a blank line) as they become available. All line-ending styles are
// normalized to '\n' up front since the SSE spec permits CRLF/CR/LF.
export function createSSEParser(): SSEParser {
  let buffer = ''

  function extract(includeTrailingPartial: boolean): SSEMessage[] {
    const messages: SSEMessage[] = []
    let boundary: number
    while ((boundary = buffer.indexOf('\n\n')) !== -1) {
      const msg = parseBlock(buffer.slice(0, boundary))
      buffer = buffer.slice(boundary + 2)
      if (msg) messages.push(msg)
    }
    if (includeTrailingPartial && buffer.trim().length > 0) {
      const msg = parseBlock(buffer)
      buffer = ''
      if (msg) messages.push(msg)
    }
    return messages
  }

  return {
    push(chunk: string): SSEMessage[] {
      buffer += chunk.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
      return extract(false)
    },
    flush(): SSEMessage[] {
      return extract(true)
    },
  }
}
