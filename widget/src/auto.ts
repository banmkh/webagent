import { init, initFromConfig, readConfigFromScript } from './auto-core'
import type { AutoConfig } from './auto-core'

// This file is the IIFE entry point (see vite.config.auto.ts). Its only export is `init` —
// Vite's lib-mode IIFE wrapper assigns `window.Copilot = <this module's exports>` itself
// (because of `lib.name: 'Copilot'`) after this module body finishes running, so the public
// global ends up being exactly `{ init }`. Do not re-export readConfigFromScript/
// initFromConfig here or they would leak onto window.Copilot as public API.
export { init }

declare global {
  interface Window {
    Copilot?: { init: (cfg: AutoConfig) => void }
  }
}

if (typeof document !== 'undefined') {
  const scriptEl =
    (document.currentScript as HTMLScriptElement | null) ??
    document.querySelector<HTMLScriptElement>('script[data-api-base]')
  const cfg = readConfigFromScript(scriptEl)
  if (cfg) initFromConfig(cfg)
}
