import { init, initFromConfig, readConfigFromScript } from './auto-core'
import type { AutoConfig } from './auto-core'
import { runReset, runRestore } from './control'

// This file is the IIFE entry point (see vite.config.auto.ts). Its exports are `init`, `reset`
// and `restore` — Vite's lib-mode IIFE wrapper assigns `window.Copilot = <this module's exports>`
// itself (because of `lib.name: 'Copilot'`) after this module body finishes running, so the
// public global ends up being exactly `{ init, reset, restore }`. Do not re-export
// readConfigFromScript/initFromConfig here or they would leak onto window.Copilot as public API.
export { init }

// Clears the ON-SCREEN chat and switches to the anonymous guest identity. The host calls this on
// logout: the current session shows a fresh conversation, but the logged-in user's saved
// transcript is retained so restore() can bring it back.
export function reset(): void {
  runReset()
}

// Makes `userRef` the active identity and rehydrates their saved transcript into the view. The
// host calls this on login so a returning user sees their previous conversation, not an empty one.
export function restore(userRef: string): void {
  runRestore(userRef)
}

declare global {
  interface Window {
    Copilot?: { init: (cfg: AutoConfig) => void; reset: () => void; restore: (userRef: string) => void }
  }
}

if (typeof document !== 'undefined') {
  const scriptEl =
    (document.currentScript as HTMLScriptElement | null) ??
    document.querySelector<HTMLScriptElement>('script[data-api-base]')
  const cfg = readConfigFromScript(scriptEl)
  if (cfg) initFromConfig(cfg)
}
