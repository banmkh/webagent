export interface HostContext {
  session_ref: string
  user_ref: string
  page_url: string
  // Short-lived host-signed user JWT, merged in per request by the API client
  // (never built into the static mount context). Absent for a guest.
  auth_token?: string
  // The user's REAL host-session token (e.g. the site's own login bearer). The
  // aud=copilot JWT above only authenticates the user TO the co-pilot; this is
  // what the co-pilot forwards on action calls so the host's own API accepts
  // them. Merged in per request alongside auth_token. Absent for a guest.
  api_token?: string
}

// A distilled prior turn sent with a request so follow-ups resolve. Assistant text is
// distilled from the turn's STRUCTURE (see history.ts) — never the raw action result body.
export interface HistoryTurn {
  role: 'user' | 'assistant'
  text: string
}

export interface Citation {
  source?: string
  title?: string
  url?: string
}

export interface Plan {
  action_name: string
  action_args: Record<string, unknown>
  sensitivity: string
  plan_id: string
  consequences?: string[]
  verification_required?: boolean
}

export interface Step {
  action: string
  status_code: number
  ok: boolean
  error?: string
  result?: unknown
}

export type AgentResult =
  | { status: 'answered'; answer: string; citations?: Citation[] }
  | { status: 'needs_clarification'; question: string }
  | { status: 'needs_confirmation'; plan: Plan }
  | { status: 'needs_verification'; plan: Plan }
  | { status: 'executed'; answer?: string; result: { steps: Step[] } }
  | { status: 'refused'; refusal_code: string }
  | { status: 'blocked'; refusal_code: string }

export interface ApiError {
  code: string
  message: string
  correlationId?: string
}

export class ApiClientError extends Error {
  code: string
  correlationId?: string

  constructor(code: string, message: string, correlationId?: string) {
    super(message)
    this.name = 'ApiClientError'
    this.code = code
    this.correlationId = correlationId
  }
}
