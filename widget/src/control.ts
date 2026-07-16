// Bridge between the public `window.Copilot.reset()` / `window.Copilot.restore()` globals and
// the mounted React widget.
//
// The IIFE build assigns `window.Copilot` = the exports of auto.ts, which runs before any widget
// is mounted. So these can't call into the component directly — instead the widget registers its
// handlers here on mount, and the globals delegate to whatever is registered (a no-op if nothing
// is mounted yet).

let resetHandler: (() => void) | null = null
let restoreHandler: ((userRef: string) => void) | null = null

export function registerResetHandler(handler: () => void): () => void {
  resetHandler = handler
  return () => {
    if (resetHandler === handler) resetHandler = null
  }
}

export function runReset(): void {
  resetHandler?.()
}

export function registerRestoreHandler(handler: (userRef: string) => void): () => void {
  restoreHandler = handler
  return () => {
    if (restoreHandler === handler) restoreHandler = null
  }
}

export function runRestore(userRef: string): void {
  restoreHandler?.(userRef)
}
