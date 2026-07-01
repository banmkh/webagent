import { createElement } from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { createApiClient } from './api'
import { CopilotWidget } from './CopilotWidget'
import type { HostContext } from './types'

export interface MountCopilotOptions {
  apiBase: string
  serviceToken?: string
  hostContext: HostContext
}

export function mountCopilot(el: Element, options: MountCopilotOptions): () => void {
  const { apiBase, serviceToken, hostContext } = options
  const api = createApiClient(window.fetch.bind(window), { apiBase, serviceToken })

  const root: Root = createRoot(el)
  root.render(createElement(CopilotWidget, { api, hostContext }))

  return () => root.unmount()
}
