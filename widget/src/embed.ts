import { createElement } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { createApiClient } from './api'
import { CopilotWidget } from './CopilotWidget'
import { configureTelemetry, emit } from './telemetry'
import type { HostContext } from './types'

export interface MountCopilotOptions {
  apiBase: string
  serviceToken?: string
  hostContext: HostContext
  accent?: string
  position?: string
  title?: string
  // Per-request fresh host-signed user JWT (CDP-style). Omit for guest-only.
  getAuthToken?: () => string | null | undefined | Promise<string | null | undefined>
  // Per-request real host-session token, forwarded so the host API accepts action calls.
  getApiToken?: () => string | null | undefined | Promise<string | null | undefined>
  // Opt-in DOM agent: the widget snapshots the page and runs server-planned UI steps.
  uiAgent?: boolean
  // Opt-in experiment telemetry (POST {apiBase}/v1/events). Off by default.
  telemetry?: boolean
  // Element the agent must never act on (defaults to the mount element).
  widgetRoot?: Element | null
}

export function mountCopilot(el: Element, options: MountCopilotOptions): () => void {
  const { apiBase, serviceToken, hostContext, accent, position, title, getAuthToken, getApiToken, uiAgent } = options
  const widgetRoot = options.widgetRoot ?? el
  const api = createApiClient(window.fetch.bind(window), { apiBase, serviceToken, getAuthToken, getApiToken })

  if (options.telemetry) {
    configureTelemetry({ apiBase, serviceToken, sessionRef: hostContext.session_ref, userRef: hostContext.user_ref, source: 'widget' })
    emit('widget_mounted', { ui_agent: !!uiAgent, path: window.location.pathname })
  }

  const root: Root = createRoot(el)
  root.render(createElement(CopilotWidget, { api, hostContext, accent, position, title, uiAgent, widgetRoot }))

  return () => root.unmount()
}
