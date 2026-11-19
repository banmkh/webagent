// Client-side experiment telemetry → POST {apiBase}/v1/events (server copilot.trace).
//
// OFF unless the host opts in (`data-telemetry="on"` / `telemetry: true`): until configure()
// runs, emit() is a no-op and nothing is sent, so the default widget is unchanged.
// Events carry what the USER did or what the UI SAW — never typed field values, verification
// codes or tokens (callers pass only kinds, ids, statuses and lengths). Fire-and-forget: a
// failed flush is dropped silently and never surfaces in the chat.

export interface TelemetryConfig {
  apiBase: string
  serviceToken?: string
  sessionRef?: string
  userRef?: string
  source?: 'widget' | 'extension'
  version?: string
  fetchImpl?: typeof fetch
  flushMs?: number
}

interface PendingEvent {
  kind: string
  ts: number
  data: Record<string, unknown>
}

const MAX_BATCH = 20
const MAX_QUEUE = 200
const KIND_RE = /^[a-z][a-z0-9_.]{0,47}$/

let cfg: TelemetryConfig | null = null
let queue: PendingEvent[] = []
let timer: ReturnType<typeof setTimeout> | null = null

export function configureTelemetry(next: TelemetryConfig | null): void {
  cfg = next
  queue = []
  if (timer) clearTimeout(timer)
  timer = null
  if (next && typeof window !== 'undefined') {
    window.addEventListener('pagehide', () => void flush(true))
  }
}

export function telemetryEnabled(): boolean {
  return cfg !== null
}

export function setTelemetryUser(userRef: string): void {
  if (cfg) cfg = { ...cfg, userRef }
}

export function emit(kind: string, data: Record<string, unknown> = {}): void {
  if (!cfg || !KIND_RE.test(kind)) return
  queue.push({ kind, ts: Date.now(), data })
  if (queue.length > MAX_QUEUE) queue = queue.slice(-MAX_QUEUE)
  if (queue.length >= MAX_BATCH) {
    void flush()
  } else if (!timer) {
    timer = setTimeout(() => void flush(), cfg.flushMs ?? 2000)
  }
}

export async function flush(keepalive = false): Promise<void> {
  if (timer) clearTimeout(timer)
  timer = null
  if (!cfg || queue.length === 0) return
  const batch = queue.slice(0, MAX_BATCH)
  queue = queue.slice(MAX_BATCH)
  const c = cfg
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (c.serviceToken) headers['Authorization'] = `Bearer ${c.serviceToken}`
  try {
    await (c.fetchImpl ?? fetch)(`${c.apiBase}/v1/events`, {
      method: 'POST',
      headers,
      keepalive,
      body: JSON.stringify({
        source: c.source ?? 'widget',
        session_ref: c.sessionRef ?? '',
        user_ref: c.userRef ?? '',
        client_version: c.version ?? '',
        events: batch,
      }),
    })
  } catch {
    // dropped: telemetry never affects the chat
  }
  if (queue.length > 0) void flush(keepalive)
}
