import { createElement } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { createApiClient } from './api'
import { CopilotWidget } from './CopilotWidget'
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
}

export function mountCopilot(el: Element, options: MountCopilotOptions): () => void {
  const { apiBase, serviceToken, hostContext, accent, position, title, getAuthToken } = options
  const api = createApiClient(window.fetch.bind(window), { apiBase, serviceToken, getAuthToken })

  const root: Root = createRoot(el)
  root.render(createElement(CopilotWidget, { api, hostContext, accent, position, title }))

  return () => root.unmount()
}
