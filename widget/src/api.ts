import { ApiClientError, type AgentResult, type ApiError, type ChatOptions, type HistoryTurn, type HostContext } from './types'
import { createSSEParser, type SSEMessage } from './sse'

export interface ApiClientConfig {
  apiBase: string
  serviceToken?: string
  // Returns a fresh short-lived host-signed user JWT (CDP-style) per request, or
  // null/undefined for a guest. Called before every request so an expired token
  // is refreshed. The backend verifies the signature; features require a valid one.
  getAuthToken?: () => string | null | undefined | Promise<string | null | undefined>
  // Returns the user's REAL host-session token per request (the site's own login
  // bearer), forwarded so the host API authenticates action calls as the user.
  // null/undefined for a guest. The aud=copilot getAuthToken above is for co-pilot
  // gating; this is for downstream host-API auth.
  getApiToken?: () => string | null | undefined | Promise<string | null | undefined>
}

export interface StreamHandlers {
  onToken: (text: string) => void
  onResult: (result: AgentResult) => void
  onError: (error: ApiError) => void
}

export interface ApiClient {
  chat(message: string, hostContext: HostContext, history?: HistoryTurn[], opts?: ChatOptions): Promise<AgentResult>
  confirm(planId: string, hostContext: HostContext, code?: string): Promise<AgentResult>
  revise(planId: string, hostContext: HostContext, args: Record<string, unknown>): Promise<AgentResult>
  chatStream(
    message: string,
    hostContext: HostContext,
    handlers: StreamHandlers,
    signal: AbortSignal,
    history?: HistoryTurn[],
  ): Promise<void>
}

type FetchImpl = typeof fetch

const STREAM_PATH = '/v1/chat/stream'

export function toApiError(err: unknown): ApiError {
  if (err instanceof ApiClientError) {
    return { code: err.code, message: err.message, correlationId: err.correlationId }
  }
  const anyErr = err as { code?: string; message?: string }
  return { code: anyErr.code ?? 'unknown', message: anyErr.message ?? 'Unknown error' }
}

function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError'
}

function tryParseJSON<T>(raw: string): T | null {
  try {
    return JSON.parse(raw) as T
  } catch {
    return null
  }
}

function buildHeaders(serviceToken?: string): Record<string, string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (serviceToken) {
    headers['Authorization'] = `Bearer ${serviceToken}`
  }
  return headers
}

async function parseResponse(res: Response): Promise<AgentResult> {
  if (res.ok) {
    try {
      return (await res.json()) as AgentResult
    } catch {
      throw new ApiClientError('invalid_response', 'Malformed response from co-pilot')
    }
  }
  try {
    const body = (await res.json()) as { error: { code: string; message: string }; correlation_id?: string }
    throw new ApiClientError(body.error.code, body.error.message, body.correlation_id)
  } catch (e) {
    if (e instanceof ApiClientError) throw e
    throw new ApiClientError(`http_${res.status}`, res.statusText)
  }
}

async function doFetch(fetchImpl: FetchImpl, url: string, init: RequestInit): Promise<Response> {
  try {
    return await fetchImpl(url, init)
  } catch {
    throw new ApiClientError('network_error', 'Could not reach co-pilot')
  }
}

// Dispatches the messages extracted from one parser.push()/flush() call. Returns true once a
// terminal event (result or error) has been handled — the caller stops reading the stream then,
// per contract: result/error is always exactly one and always last.
function dispatchMessages(messages: SSEMessage[], handlers: StreamHandlers): boolean {
  for (const msg of messages) {
    if (msg.event === 'token') {
      const parsed = tryParseJSON<{ text: string }>(msg.data)
      if (parsed && typeof parsed.text === 'string') handlers.onToken(parsed.text)
      continue
    }
    if (msg.event === 'result') {
      const parsed = tryParseJSON<AgentResult>(msg.data)
      if (parsed) {
        handlers.onResult(parsed)
        return true
      }
      continue
    }
    if (msg.event === 'error') {
      const parsed = tryParseJSON<{ error: { code: string; message: string }; correlation_id?: string }>(msg.data)
      if (parsed) {
        handlers.onError({ code: parsed.error.code, message: parsed.error.message, correlationId: parsed.correlation_id })
        return true
      }
      continue
    }
    // Unknown event name: ignore, forward-compatible (mirrors markdown.tsx's unknown-token handling).
  }
  return false
}

async function consumeStream(body: ReadableStream<Uint8Array>, handlers: StreamHandlers, signal: AbortSignal): Promise<void> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  const parser = createSSEParser()
  let terminal = false

  try {
    while (!terminal) {
      if (signal.aborted) {
        await reader.cancel().catch(() => {})
        return
      }
      const { done, value } = await reader.read()
      if (done) break
      terminal = dispatchMessages(parser.push(decoder.decode(value, { stream: true })), handlers)
    }
    if (!terminal) {
      terminal = dispatchMessages(parser.flush(), handlers)
    } else {
      await reader.cancel().catch(() => {})
    }
  } catch (err) {
    if (isAbortError(err)) return
    handlers.onError(toApiError(new ApiClientError('network_error', 'Lost connection to co-pilot')))
    return
  }

  if (!terminal) {
    handlers.onError({ code: 'invalid_response', message: 'Stream ended without a result' })
  }
}

export function createApiClient(fetchImpl: FetchImpl, config: ApiClientConfig): ApiClient {
  const { apiBase, serviceToken, getAuthToken, getApiToken } = config
  const headers = buildHeaders(serviceToken)
  let streamingUnsupported = false

  // Merge fresh tokens into host_context for each request. Guarded: a throwing or
  // absent getter degrades to a guest request rather than failing the send.
  // auth_token = the aud=copilot JWT (co-pilot gating); api_token = the real
  // host-session token (forwarded so the host API accepts action calls).
  async function withAuth(hostContext: HostContext): Promise<HostContext> {
    let ctx = hostContext
    if (getAuthToken) {
      try {
        const token = await getAuthToken()
        if (token) ctx = { ...ctx, auth_token: token }
      } catch {
        // ignore — degrade to guest
      }
    }
    if (getApiToken) {
      try {
        const token = await getApiToken()
        if (token) ctx = { ...ctx, api_token: token }
      } catch {
        // ignore — degrade without the api token
      }
    }
    return ctx
  }

  async function chat(
    message: string,
    hostContext: HostContext,
    history: HistoryTurn[] = [],
    opts?: ChatOptions,
  ): Promise<AgentResult> {
    const body: Record<string, unknown> = { message, host_context: await withAuth(hostContext), history }
    if (opts?.dom_snapshot) body.dom_snapshot = opts.dom_snapshot
    if (opts?.tool_results) body.tool_results = opts.tool_results
    const res = await doFetch(fetchImpl, `${apiBase}/v1/chat`, {
      method: 'POST',
      headers: opts?.correlationId ? { ...headers, 'X-Correlation-ID': opts.correlationId } : headers,
      body: JSON.stringify(body),
    })
    return parseResponse(res)
  }

  async function fallbackToChat(
    message: string,
    hostContext: HostContext,
    handlers: StreamHandlers,
    history: HistoryTurn[],
  ): Promise<void> {
    try {
      handlers.onResult(await chat(message, hostContext, history))
    } catch (err) {
      handlers.onError(toApiError(err))
    }
  }

  return {
    chat,

    async confirm(planId: string, hostContext: HostContext, code?: string): Promise<AgentResult> {
      const body: { host_context: HostContext; code?: string } = { host_context: await withAuth(hostContext) }
      if (code !== undefined) body.code = code
      const res = await doFetch(fetchImpl, `${apiBase}/v1/confirm/${encodeURIComponent(planId)}`, {
        method: 'POST',
        headers,
        body: JSON.stringify(body),
      })
      return parseResponse(res)
    },

    async revise(
      planId: string,
      hostContext: HostContext,
      args: Record<string, unknown>,
    ): Promise<AgentResult> {
      // Edited confirm-card params. The server consumes the old plan and returns a
      // fresh needs_confirmation/needs_verification for a NEW plan_id (or a refusal
      // that leaves the original plan untouched).
      const res = await doFetch(fetchImpl, `${apiBase}/v1/revise/${encodeURIComponent(planId)}`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ args, host_context: await withAuth(hostContext) }),
      })
      return parseResponse(res)
    },

    async chatStream(
      message: string,
      hostContext: HostContext,
      handlers: StreamHandlers,
      signal: AbortSignal,
      history: HistoryTurn[] = [],
    ): Promise<void> {
      if (streamingUnsupported) {
        await fallbackToChat(message, hostContext, handlers, history)
        return
      }

      const authedContext = await withAuth(hostContext)
      let res: Response
      try {
        res = await fetchImpl(`${apiBase}${STREAM_PATH}`, {
          method: 'POST',
          headers,
          body: JSON.stringify({ message, host_context: authedContext, history }),
          signal,
        })
      } catch (err) {
        if (isAbortError(err)) return
        handlers.onError(toApiError(new ApiClientError('network_error', 'Could not reach co-pilot')))
        return
      }

      if (res.status === 404 || res.status === 405) {
        streamingUnsupported = true
        await fallbackToChat(message, hostContext, handlers, history)
        return
      }

      if (!res.ok) {
        try {
          await parseResponse(res)
        } catch (err) {
          handlers.onError(toApiError(err))
        }
        return
      }

      if (!res.body) {
        handlers.onError({ code: 'invalid_response', message: 'Malformed response from co-pilot' })
        return
      }

      await consumeStream(res.body, handlers, signal)
    },
  }
}
