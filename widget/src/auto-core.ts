import { mountCopilot } from './embed'
import { buildHostContext } from './host-context'

export interface AutoConfig {
  apiBase: string
  serviceToken?: string
  userRef?: string
  accent?: string
  position?: string
  title?: string
  // Per-request fresh host-signed user JWT (CDP-style). Only settable via
  // window.Copilot.init({ getAuthToken }) — a data-* attribute can't carry a function.
  getAuthToken?: () => string | null | undefined | Promise<string | null | undefined>
  // Per-request real host-session token, forwarded so the host API accepts action calls.
  // Only settable via window.Copilot.init({ getApiToken }).
  getApiToken?: () => string | null | undefined | Promise<string | null | undefined>
  // Opt-in DOM agent (data-ui-agent="true").
  uiAgent?: boolean
  // Opt-in experiment telemetry to {apiBase}/v1/events (data-telemetry="on").
  telemetry?: boolean
}

const HOST_ROOT_ID = 'copilot-host-root'

// Module-level guard: fast path within a single script evaluation. The DOM marker
// (#copilot-host-root) below is the belt to this braces — it also catches the case of the
// bundle being evaluated more than once (e.g. an accidental duplicate <script> tag).
let mounted = false

/**
 * Reads drop-in config off a <script data-api-base=...> tag. Returns null when data-api-base
 * is absent.
 *
 * Warning rule: a bare copilot <script src=...> tag with no data-* attributes at all is a
 * legitimate "the host will call window.Copilot.init(...) manually" setup — that must stay
 * silent. We only console.error when the tag carries *some* other copilot config
 * (data-service-token / data-user-ref) but is missing the required data-api-base, since that
 * combination can only be an auto-init attempt that was misconfigured.
 */
export function readConfigFromScript(scriptEl: HTMLScriptElement | null): AutoConfig | null {
  if (!scriptEl) return null

  const apiBase = scriptEl.dataset.apiBase
  if (!apiBase) {
    if (scriptEl.dataset.serviceToken !== undefined || scriptEl.dataset.userRef !== undefined) {
      console.error('[Copilot] data-api-base is required')
    }
    return null
  }

  return {
    apiBase,
    serviceToken: scriptEl.dataset.serviceToken,
    userRef: scriptEl.dataset.userRef,
    accent: scriptEl.dataset.accent,
    position: scriptEl.dataset.position,
    title: scriptEl.dataset.title,
    ...(scriptEl.dataset.uiAgent === 'true' ? { uiAgent: true } : {}),
    ...(scriptEl.dataset.telemetry === 'on' ? { telemetry: true } : {}),
  }
}

export function initFromConfig(cfg: AutoConfig): (() => void) | undefined {
  if (mounted || document.getElementById(HOST_ROOT_ID)) return undefined
  mounted = true

  const hostDiv = document.createElement('div')
  hostDiv.id = HOST_ROOT_ID
  document.body.append(hostDiv)

  const shadowRoot = hostDiv.attachShadow({ mode: 'open' })
  const mountDiv = document.createElement('div')
  shadowRoot.append(mountDiv)

  const hostContext = buildHostContext({ userRef: cfg.userRef })

  return mountCopilot(mountDiv, {
    apiBase: cfg.apiBase,
    serviceToken: cfg.serviceToken,
    hostContext,
    accent: cfg.accent,
    position: cfg.position,
    title: cfg.title,
    getAuthToken: cfg.getAuthToken,
    getApiToken: cfg.getApiToken,
    uiAgent: cfg.uiAgent,
    telemetry: cfg.telemetry,
    widgetRoot: hostDiv,
  })
}

export function init(cfg: AutoConfig): void {
  initFromConfig(cfg)
}
