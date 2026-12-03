// WebAgent backend client, used ONLY from the service worker (the token never reaches a page or
// the panel). Personal token → `Authorization: Bearer wa_pt_…`; the server ignores body identity.
import type { DomSnapshot } from '../../widget/src/dom-snapshot'
import type { Quota } from './protocol'

export interface ToolResult {
  plan_id: string
  tool_name: string
  args: Record<string, unknown>
  ok: boolean
  // found / explore: sent by the server with a step that leaves a page which did not (fully) answer
  // the question, and echoed here so the next page's answer can use what was already found.
  output: { outcome: string; url: string; found?: string; explore?: true }
}

export interface HistoryTurn {
  role: 'user' | 'assistant'
  text: string
}

export interface ChatBody {
  message: string
  history: HistoryTurn[]
  dom_snapshot?: DomSnapshot
  tool_results: ToolResult[]
  host_context: { session_ref: string; user_ref: string; page_url: string }
}

export type AgentResult = Record<string, unknown> & { status: string }

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) {
    super(message)
  }
}
export class AuthError extends ApiError {}
export class RateLimited extends ApiError {}
export class QuotaError extends ApiError {}

export interface TokenResponse {
  token: string
  token_id: string
  kind: 'account' | 'guest'
  username: string | null
  expires_at: string | null
  quota: Quota
}

export interface Api {
  chat(body: ChatBody, correlationId: string): Promise<AgentResult>
  confirm(planId: string, correlationId: string, code?: string): Promise<AgentResult>
  login(username: string, password: string): Promise<TokenResponse>
  register(username: string, password: string, inviteCode: string): Promise<TokenResponse>
  guest(): Promise<TokenResponse>
  logout(): Promise<void>
  me(): Promise<{ kind: string; username: string | null; quota: Quota; history: boolean }>
  history(limit?: number): Promise<{ turns: Array<{ role: string; text: string }> }>
  clearHistory(): Promise<void>
  events(events: Array<{ kind: string; ts: number; data: Record<string, unknown> }>): Promise<void>
  feedback(body: FeedbackBody): Promise<void>
}

export interface FeedbackBody {
  turn_id: string
  rating: 'up' | 'down'
  reasons: string[]
  note: string
  origin: string
  outcome: string
  // 👎 only: keep what the agent saw on this turn (server side) + the page now (final_page).
  context?: boolean
  final_page?: unknown
}

export interface ApiConfig {
  baseUrl: string
  getToken: () => Promise<string | null>
  fetchImpl?: typeof fetch
  version?: string
}

// The body never carries real identity: the token decides session and user server-side.
export const EMPTY_HOST_CONTEXT = { session_ref: 'ext', user_ref: '', page_url: '' }

export function createApi(cfg: ApiConfig): Api {
  const f = cfg.fetchImpl ?? fetch

  async function call(method: string, path: string, body?: unknown, extra: Record<string, string> = {}, auth = true): Promise<Response> {
    const headers: Record<string, string> = { 'Content-Type': 'application/json', 'X-Copilot-Client': 'extension', ...extra }
    if (auth) {
      const tok = await cfg.getToken()
      if (tok) headers.Authorization = `Bearer ${tok}`
    }
    const res = await f(`${cfg.baseUrl}${path}`, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
    if (res.ok) return res
    let code = `http_${res.status}`
    let message = res.statusText
    try {
      const j = await res.json()
      code = j?.error?.code ?? (res.status === 404 ? 'not_found' : code)
      message = j?.error?.message ?? message
    } catch {
      /* non-JSON error */
    }
    if (res.status === 401) throw new AuthError(401, code, message)
    if (res.status === 429 && (code === 'quota_exceeded' || code === 'guest_budget_exhausted')) throw new QuotaError(429, code, message)
    if (res.status === 429) throw new RateLimited(429, code, message)
    throw new ApiError(res.status, code, message)
  }
  const json = async (r: Response) => r.json()

  return {
    chat: (body, cid) => call('POST', '/v1/chat', body, { 'X-Correlation-ID': cid }).then(json),
    confirm: (planId, cid, code) =>
      call(
        'POST',
        `/v1/confirm/${encodeURIComponent(planId)}`,
        code === undefined ? { host_context: EMPTY_HOST_CONTEXT } : { host_context: EMPTY_HOST_CONTEXT, code },
        { 'X-Correlation-ID': cid },
      ).then(json),
    login: (username, password) => call('POST', '/v1/ext/login', { username, password, device_label: 'chrome-extension' }, {}, false).then(json),
    register: (username, password, inviteCode) =>
      call('POST', '/v1/ext/register', { username, password, invite_code: inviteCode, device_label: 'chrome-extension' }, {}, false).then(json),
    guest: () => call('POST', '/v1/ext/guest', { device_label: 'chrome-extension' }, {}, false).then(json),
    logout: async () => {
      await call('POST', '/v1/ext/logout')
    },
    me: () => call('GET', '/v1/ext/me').then(json),
    history: (limit = 100) => call('GET', `/v1/ext/history?limit=${limit}`).then(json),
    clearHistory: async () => {
      await call('DELETE', '/v1/ext/history')
    },
    feedback: async (body) => {
      await call('POST', '/v1/ext/feedback', { ...body, client_version: cfg.version ?? '' })
    },
    events: async (events) => {
      try {
        await call('POST', '/v1/events', { source: 'extension', client_version: cfg.version ?? '', events })
      } catch {
        /* telemetry never affects the loop */
      }
    },
  }
}
