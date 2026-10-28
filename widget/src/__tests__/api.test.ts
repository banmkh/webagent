import { describe, expect, it, vi } from 'vitest'
import { createApiClient } from '../api'
import { ApiClientError } from '../types'
import type { AgentResult, ApiError, HostContext } from '../types'
import type { StreamHandlers } from '../api'

const hostContext: HostContext = { session_ref: 's', user_ref: 'u', page_url: 'https://host.example/page' }

function jsonResponse(body: unknown, init: { ok: boolean; status?: number; statusText?: string }) {
  return {
    ok: init.ok,
    status: init.status ?? (init.ok ? 200 : 500),
    statusText: init.statusText ?? '',
    json: async () => body,
  } as Response
}

// Hand-rolled ReadableStream reader stub — jsdom's fetch mocks in this file are already
// plain objects, not real Response instances (see jsonResponse above), so a real
// ReadableStream is avoided here too for consistency and control over chunk boundaries.
function streamResponse(chunks: string[], init: { status?: number } = {}) {
  let i = 0
  const encoder = new TextEncoder()
  const cancel = vi.fn(async () => undefined)
  const reader = {
    read: vi.fn(async () => {
      if (i < chunks.length) {
        const value = encoder.encode(chunks[i])
        i += 1
        return { done: false, value }
      }
      return { done: true, value: undefined }
    }),
    cancel,
  }
  return {
    ok: true,
    status: init.status ?? 200,
    statusText: '',
    body: { getReader: () => reader },
    cancel,
  } as unknown as Response & { cancel: typeof cancel }
}

function collectingHandlers(): StreamHandlers & { tokens: string[]; results: AgentResult[]; errors: ApiError[] } {
  const tokens: string[] = []
  const results: AgentResult[] = []
  const errors: ApiError[] = []
  return {
    tokens,
    results,
    errors,
    onToken: (text) => tokens.push(text),
    onResult: (result) => results.push(result),
    onError: (error) => errors.push(error),
  }
}

describe('createApiClient chat', () => {
  it('parses an answered result', async () => {
    const body = { status: 'answered', answer: 'hi', citations: [{ url: 'https://a.example' }] }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a needs_clarification result', async () => {
    const body = { status: 'needs_clarification', question: 'which one?' }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a needs_confirmation result', async () => {
    const body = {
      status: 'needs_confirmation',
      plan: { action_name: 'delete_item', action_args: {}, sensitivity: 'L2', plan_id: 'p1' },
    }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a needs_verification result', async () => {
    const body = {
      status: 'needs_verification',
      plan: {
        action_name: 'checkout',
        action_args: {},
        sensitivity: 'L3',
        plan_id: 'p2',
        consequences: ['charges card'],
        verification_required: true,
      },
    }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses an executed result', async () => {
    const body = { status: 'executed', result: { steps: [{ action: 'checkout', status_code: 200, ok: true }] } }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a refused result', async () => {
    const body = { status: 'refused', refusal_code: 'out_of_scope' }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('parses a blocked result', async () => {
    const body = { status: 'blocked', refusal_code: 'guardrail' }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(body, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    const result = await client.chat('hello', hostContext)

    expect(result).toEqual(body)
  })

  it('omits the Authorization header when no serviceToken is provided', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'answered', answer: 'ok' }, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await client.chat('hello', hostContext)

    const [, init] = fetchImpl.mock.calls[0]
    expect((init.headers as Record<string, string>)['Authorization']).toBeUndefined()
  })

  it('sends the Authorization bearer header when a serviceToken is provided', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'answered', answer: 'ok' }, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example', serviceToken: 'secret-token' })

    await client.chat('hello', hostContext)

    const [, init] = fetchImpl.mock.calls[0]
    expect((init.headers as Record<string, string>)['Authorization']).toBe('Bearer secret-token')
  })

  it('throws an ApiClientError built from the error envelope on non-2xx responses', async () => {
    const errorBody = { error: { code: 'invalid_request', message: 'bad input' }, correlation_id: 'cid-1' }
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse(errorBody, { ok: false, status: 422 }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await expect(client.chat('hello', hostContext)).rejects.toMatchObject({
      code: 'invalid_request',
      message: 'bad input',
      correlationId: 'cid-1',
    })
    await expect(client.chat('hello', hostContext)).rejects.toBeInstanceOf(ApiClientError)
  })

  it('throws an invalid_response ApiClientError when a 2xx body is malformed JSON', async () => {
    const malformedResponse = {
      ok: true,
      status: 200,
      statusText: 'OK',
      json: async () => {
        throw new SyntaxError('Unexpected token in JSON')
      },
    } as unknown as Response
    const fetchImpl = vi.fn().mockResolvedValue(malformedResponse)
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await expect(client.chat('hello', hostContext)).rejects.toMatchObject({
      code: 'invalid_response',
      message: 'Malformed response from co-pilot',
    })
    await expect(client.chat('hello', hostContext)).rejects.toBeInstanceOf(ApiClientError)
  })

  it('throws a network_error ApiClientError when fetch rejects', async () => {
    const fetchImpl = vi.fn().mockRejectedValue(new TypeError('failed to fetch'))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await expect(client.chat('hello', hostContext)).rejects.toMatchObject({
      code: 'network_error',
      message: 'Could not reach co-pilot',
    })
  })
})

describe('createApiClient confirm', () => {
  it('posts to /v1/confirm/{planId} with the encoded plan id and omits code when undefined', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'executed', result: { steps: [] } }, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await client.confirm('plan/with slash', hostContext)

    const [url, init] = fetchImpl.mock.calls[0]
    expect(url).toBe('https://api.example/v1/confirm/plan%2Fwith%20slash')
    const body = JSON.parse(init.body as string)
    expect(body).toEqual({ host_context: hostContext })
    expect(body.code).toBeUndefined()
  })

  it('includes the code when provided', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'executed', result: { steps: [] } }, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await client.confirm('p1', hostContext, '123456')

    const [, init] = fetchImpl.mock.calls[0]
    const body = JSON.parse(init.body as string)
    expect(body).toEqual({ host_context: hostContext, code: '123456' })
  })
})

describe('createApiClient chatStream', () => {
  it('renders token deltas incrementally then the authoritative result', async () => {
    const result = { status: 'answered', answer: 'hi there' }
    const fetchImpl = vi.fn().mockResolvedValue(
      streamResponse([
        'event: token\ndata: {"text":"hi"}\n\n',
        'event: token\ndata: {"text":" there"}\n\n',
        `event: result\ndata: ${JSON.stringify(result)}\n\n`,
      ]),
    )
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, new AbortController().signal)

    expect(handlers.tokens).toEqual(['hi', ' there'])
    expect(handlers.results).toEqual([result])
    expect(handlers.errors).toEqual([])
    expect(fetchImpl).toHaveBeenCalledTimes(1)
    expect(fetchImpl.mock.calls[0][0]).toBe('https://api.example/v1/chat/stream')
  })

  it('reassembles a single SSE message split across two stream chunks', async () => {
    const result = { status: 'answered', answer: 'ok' }
    const fullEvent = `event: result\ndata: ${JSON.stringify(result)}\n\n`
    const splitAt = Math.floor(fullEvent.length / 2)
    const fetchImpl = vi.fn().mockResolvedValue(streamResponse([fullEvent.slice(0, splitAt), fullEvent.slice(splitAt)]))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, new AbortController().signal)

    expect(handlers.results).toEqual([result])
    expect(handlers.errors).toEqual([])
  })

  it('renders an error event as a terminal ApiError, not a result', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(
      streamResponse(['event: error\ndata: {"error":{"code":"guardrail","message":"blocked"},"correlation_id":"cid-9"}\n\n']),
    )
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, new AbortController().signal)

    expect(handlers.errors).toEqual([{ code: 'guardrail', message: 'blocked', correlationId: 'cid-9' }])
    expect(handlers.results).toEqual([])
  })

  it('ignores a malformed data line and continues processing the rest of the stream', async () => {
    const result = { status: 'answered', answer: 'fine' }
    const fetchImpl = vi.fn().mockResolvedValue(
      streamResponse([
        'event: token\ndata: not json\n\n',
        'event: token\ndata: {"text":"ok"}\n\n',
        `event: result\ndata: ${JSON.stringify(result)}\n\n`,
      ]),
    )
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, new AbortController().signal)

    expect(handlers.tokens).toEqual(['ok'])
    expect(handlers.results).toEqual([result])
    expect(handlers.errors).toEqual([])
  })

  it('reports an error when the stream closes without ever sending a terminal event', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(streamResponse(['event: token\ndata: {"text":"partial"}\n\n']))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, new AbortController().signal)

    expect(handlers.tokens).toEqual(['partial'])
    expect(handlers.results).toEqual([])
    expect(handlers.errors).toHaveLength(1)
    expect(handlers.errors[0].code).toBe('invalid_response')
  })

  it('falls back to POST /v1/chat on a 404 from the stream endpoint, with no tokens', async () => {
    const result = { status: 'answered', answer: 'fallback answer' }
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 404, statusText: 'Not Found', json: async () => ({}) })
      .mockResolvedValueOnce(jsonResponse(result, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, new AbortController().signal)

    expect(handlers.tokens).toEqual([])
    expect(handlers.results).toEqual([result])
    expect(fetchImpl).toHaveBeenCalledTimes(2)
    expect(fetchImpl.mock.calls[0][0]).toBe('https://api.example/v1/chat/stream')
    expect(fetchImpl.mock.calls[1][0]).toBe('https://api.example/v1/chat')
  })

  it('falls back to POST /v1/chat on a 405 from the stream endpoint', async () => {
    const result = { status: 'answered', answer: 'fallback answer' }
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 405, statusText: 'Method Not Allowed', json: async () => ({}) })
      .mockResolvedValueOnce(jsonResponse(result, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, new AbortController().signal)

    expect(handlers.results).toEqual([result])
  })

  it('remembers a 404 for the rest of the session and never retries the stream endpoint again', async () => {
    const first = { status: 'answered', answer: 'first' }
    const second = { status: 'answered', answer: 'second' }
    const fetchImpl = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 404, statusText: 'Not Found', json: async () => ({}) })
      .mockResolvedValueOnce(jsonResponse(first, { ok: true }))
      .mockResolvedValueOnce(jsonResponse(second, { ok: true }))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })

    await client.chatStream('one', hostContext, collectingHandlers(), new AbortController().signal)
    const handlers2 = collectingHandlers()
    await client.chatStream('two', hostContext, handlers2, new AbortController().signal)

    expect(fetchImpl).toHaveBeenCalledTimes(3)
    expect(fetchImpl.mock.calls[2][0]).toBe('https://api.example/v1/chat')
    expect(handlers2.results).toEqual([second])
  })

  it('parses the error envelope like plain chat() for a non-2xx, non-404/405 initial response', async () => {
    const errorBody = { error: { code: 'invalid_request', message: 'bad input' }, correlation_id: 'cid-1' }
    const fetchImpl = vi.fn().mockResolvedValue({ ok: false, status: 422, statusText: '', json: async () => errorBody })
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, new AbortController().signal)

    expect(handlers.errors).toEqual([{ code: 'invalid_request', message: 'bad input', correlationId: 'cid-1' }])
    expect(fetchImpl).toHaveBeenCalledTimes(1)
  })

  it('reports a network_error when the initial fetch rejects, without marking streaming unsupported', async () => {
    const result = { status: 'answered', answer: 'still streams' }
    const fetchImpl = vi
      .fn()
      .mockRejectedValueOnce(new TypeError('failed to fetch'))
      .mockResolvedValueOnce(streamResponse([`event: result\ndata: ${JSON.stringify(result)}\n\n`]))
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers1 = collectingHandlers()

    await client.chatStream('one', hostContext, handlers1, new AbortController().signal)
    expect(handlers1.errors).toEqual([{ code: 'network_error', message: 'Could not reach co-pilot' }])

    const handlers2 = collectingHandlers()
    await client.chatStream('two', hostContext, handlers2, new AbortController().signal)

    // second attempt still hits the stream endpoint (not marked unsupported by a network error)
    expect(fetchImpl.mock.calls[1][0]).toBe('https://api.example/v1/chat/stream')
    expect(handlers2.results).toEqual([result])
  })

  it('calls no handler when a read rejects with AbortError after the signal is aborted', async () => {
    // Mirrors real fetch/ReadableStream behavior: aborting the controller rejects any pending
    // reader.read() with an AbortError.
    const controller = new AbortController()
    let rejectRead: (err: unknown) => void = () => {}
    const cancel = vi.fn(async () => undefined)
    const reader = {
      read: vi.fn(() => new Promise((_resolve, reject) => { rejectRead = reject })),
      cancel,
    }
    const fetchImpl = vi.fn().mockResolvedValue({ ok: true, status: 200, body: { getReader: () => reader } })
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    const pending = client.chatStream('hello', hostContext, handlers, controller.signal)
    controller.abort()
    rejectRead(new DOMException('The operation was aborted', 'AbortError'))
    await pending

    expect(handlers.tokens).toEqual([])
    expect(handlers.results).toEqual([])
    expect(handlers.errors).toEqual([])
  })

  it('cancels the reader without reading further when the signal is already aborted before the first read', async () => {
    const controller = new AbortController()
    controller.abort()
    const cancel = vi.fn(async () => undefined)
    const read = vi.fn(async () => ({ done: true, value: undefined }))
    const reader = { read, cancel }
    const fetchImpl = vi.fn().mockResolvedValue({ ok: true, status: 200, body: { getReader: () => reader } })
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, controller.signal)

    expect(read).not.toHaveBeenCalled()
    expect(cancel).toHaveBeenCalledTimes(1)
    expect(handlers.tokens).toEqual([])
    expect(handlers.results).toEqual([])
    expect(handlers.errors).toEqual([])
  })

  it('resolves silently with no handler calls when the initial fetch is aborted', async () => {
    const controller = new AbortController()
    const fetchImpl = vi.fn().mockImplementation(() => {
      const err = new DOMException('The operation was aborted', 'AbortError')
      return Promise.reject(err)
    })
    const client = createApiClient(fetchImpl, { apiBase: 'https://api.example' })
    const handlers = collectingHandlers()

    await client.chatStream('hello', hostContext, handlers, controller.signal)

    expect(handlers.tokens).toEqual([])
    expect(handlers.results).toEqual([])
    expect(handlers.errors).toEqual([])
  })
})

describe('createApiClient auth-token forwarding', () => {
  const bodyOf = (init: RequestInit | undefined) => JSON.parse((init as RequestInit).body as string)

  it('merges a fresh auth_token into host_context on chat when getAuthToken is set', async () => {
    const fetchImpl = vi.fn(async (_u: RequestInfo | URL, _i?: RequestInit) =>
      jsonResponse({ status: 'answered', answer: 'a' }, { ok: true }),
    )
    const client = createApiClient(fetchImpl as unknown as typeof fetch, {
      apiBase: 'https://api',
      getAuthToken: () => 'jwt-123',
    })
    await client.chat('hi', hostContext)
    expect(bodyOf(fetchImpl.mock.calls[0][1]).host_context.auth_token).toBe('jwt-123')
  })

  it('omits auth_token for a guest (no getAuthToken, or getter returns null)', async () => {
    const fetchImpl = vi.fn(async (_u: RequestInfo | URL, _i?: RequestInit) =>
      jsonResponse({ status: 'answered', answer: 'a' }, { ok: true }),
    )
    const guest = createApiClient(fetchImpl as unknown as typeof fetch, { apiBase: 'https://api' })
    await guest.chat('hi', hostContext)
    expect(bodyOf(fetchImpl.mock.calls[0][1]).host_context.auth_token).toBeUndefined()

    const nullToken = createApiClient(fetchImpl as unknown as typeof fetch, {
      apiBase: 'https://api',
      getAuthToken: () => null,
    })
    await nullToken.chat('hi', hostContext)
    expect(bodyOf(fetchImpl.mock.calls[1][1]).host_context.auth_token).toBeUndefined()
  })

  it('degrades to a guest request when getAuthToken throws', async () => {
    const fetchImpl = vi.fn(async (_u: RequestInfo | URL, _i?: RequestInit) =>
      jsonResponse({ status: 'answered', answer: 'a' }, { ok: true }),
    )
    const client = createApiClient(fetchImpl as unknown as typeof fetch, {
      apiBase: 'https://api',
      getAuthToken: () => {
        throw new Error('token backend down')
      },
    })
    await expect(client.chat('hi', hostContext)).resolves.toBeDefined()
    expect(bodyOf(fetchImpl.mock.calls[0][1]).host_context.auth_token).toBeUndefined()
  })

  it('merges api_token (the real host-session token) alongside auth_token', async () => {
    const fetchImpl = vi.fn(async (_u: RequestInfo | URL, _i?: RequestInit) =>
      jsonResponse({ status: 'answered', answer: 'a' }, { ok: true }),
    )
    const client = createApiClient(fetchImpl as unknown as typeof fetch, {
      apiBase: 'https://api',
      getAuthToken: () => 'copilot-jwt',
      getApiToken: () => 'session-tok',
    })
    await client.chat('hi', hostContext)
    const hc = bodyOf(fetchImpl.mock.calls[0][1]).host_context
    expect(hc.auth_token).toBe('copilot-jwt')
    expect(hc.api_token).toBe('session-tok')
  })

  it('omits api_token for a guest and when getApiToken throws', async () => {
    const fetchImpl = vi.fn(async (_u: RequestInfo | URL, _i?: RequestInit) =>
      jsonResponse({ status: 'answered', answer: 'a' }, { ok: true }),
    )
    const guest = createApiClient(fetchImpl as unknown as typeof fetch, { apiBase: 'https://api' })
    await guest.chat('hi', hostContext)
    expect(bodyOf(fetchImpl.mock.calls[0][1]).host_context.api_token).toBeUndefined()

    const throwing = createApiClient(fetchImpl as unknown as typeof fetch, {
      apiBase: 'https://api',
      getApiToken: () => {
        throw new Error('no session')
      },
    })
    await expect(throwing.chat('hi', hostContext)).resolves.toBeDefined()
    expect(bodyOf(fetchImpl.mock.calls[1][1]).host_context.api_token).toBeUndefined()
  })

  it('forwards a fresh token on the streaming path too', async () => {
    const fetchImpl = vi.fn(async (_u: RequestInfo | URL, _i?: RequestInit) =>
      streamResponse(['event: result\ndata: {"status":"answered","answer":"a"}\n\n']),
    )
    const client = createApiClient(fetchImpl as unknown as typeof fetch, {
      apiBase: 'https://api',
      getAuthToken: async () => 'jwt-stream',
    })
    const handlers: StreamHandlers = { onToken: vi.fn(), onResult: vi.fn(), onError: vi.fn() }
    await client.chatStream('hi', hostContext, handlers, new AbortController().signal)
    expect(bodyOf(fetchImpl.mock.calls[0][1]).host_context.auth_token).toBe('jwt-stream')
  })
})

describe('createApiClient chat DOM-agent options', () => {
  it('chat without opts body keys unchanged', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'answered', answer: 'a' }, { ok: true }))
    await createApiClient(fetchImpl, { apiBase: 'https://api.example' }).chat('hi', hostContext)
    const init = fetchImpl.mock.calls[0][1] as RequestInit
    expect(Object.keys(JSON.parse(init.body as string))).toEqual(['message', 'host_context', 'history'])
    expect(Object.keys(init.headers as object)).not.toContain('X-Correlation-ID')
  })

  it('chat with opts sends dom_snapshot, tool_results, X-Correlation-ID', async () => {
    const fetchImpl = vi.fn().mockResolvedValue(jsonResponse({ status: 'done', answer: 'a' }, { ok: true }))
    const dom_snapshot = { origin: 'http://h', url: 'http://h/', title: '', truncated: false, elements: [] }
    const tool_results = [{ plan_id: 'p', tool_name: 'ui_click', args: {}, ok: true, output: { outcome: 'clicked "x"', url: '/' } }] as never
    await createApiClient(fetchImpl, { apiBase: 'https://api.example' }).chat('hi', hostContext, [], { dom_snapshot, tool_results, correlationId: 'ui-ab-s0' })
    const init = fetchImpl.mock.calls[0][1] as RequestInit
    const body = JSON.parse(init.body as string)
    expect(body.dom_snapshot).toEqual(dom_snapshot)
    expect(body.tool_results).toHaveLength(1)
    expect((init.headers as Record<string, string>)['X-Correlation-ID']).toBe('ui-ab-s0')
  })
})
