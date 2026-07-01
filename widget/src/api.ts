import { ApiClientError, type AgentResult, type HostContext } from './types'

export interface ApiClientConfig {
  apiBase: string
  serviceToken?: string
}

export interface ApiClient {
  chat(message: string, hostContext: HostContext): Promise<AgentResult>
  confirm(planId: string, hostContext: HostContext, code?: string): Promise<AgentResult>
}

type FetchImpl = typeof fetch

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

export function createApiClient(fetchImpl: FetchImpl, config: ApiClientConfig): ApiClient {
  const { apiBase, serviceToken } = config
  const headers = buildHeaders(serviceToken)

  return {
    async chat(message: string, hostContext: HostContext): Promise<AgentResult> {
      const res = await doFetch(fetchImpl, `${apiBase}/v1/chat`, {
        method: 'POST',
        headers,
        body: JSON.stringify({ message, host_context: hostContext }),
      })
      return parseResponse(res)
    },

    async confirm(planId: string, hostContext: HostContext, code?: string): Promise<AgentResult> {
      const body: { host_context: HostContext; code?: string } = { host_context: hostContext }
      if (code !== undefined) body.code = code
      const res = await doFetch(fetchImpl, `${apiBase}/v1/confirm/${encodeURIComponent(planId)}`, {
        method: 'POST',
        headers,
        body: JSON.stringify(body),
      })
      return parseResponse(res)
    },
  }
}
