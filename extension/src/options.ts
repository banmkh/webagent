// Options page: the backend URL (https only unless loopback) and optional local origins. Saving a
// new backend requests that origin's host permission (a user gesture: the Save click).
import { parseAllowOrigins, validateBackend } from './options-logic'
import { icon, themePicker } from './panel-view'
import { applyTheme, loadTheme, normalizeTheme, saveTheme, type Theme } from './theme'

export async function saveOptions(
  rt: typeof chrome,
  backendRaw: string,
  allowRaw: string,
): Promise<{ ok: boolean; message: string }> {
  const b = validateBackend(backendRaw)
  if (!b.ok) return { ok: false, message: b.error }
  const a = parseAllowOrigins(allowRaw)
  if (!a.ok) return { ok: false, message: a.error }
  const granted = await rt.permissions.request({ origins: [`${b.origin}/*`] })
  if (!granted) return { ok: false, message: 'Permission to reach the server was not granted.' }
  const prev = (await rt.storage.local.get('backend')).backend as string | undefined
  const update: Record<string, unknown> = { backend: b.origin, allowOrigins: a.origins }
  await rt.storage.local.set(update)
  // A token belongs to one server: changing servers signs out.
  if (prev && prev !== b.origin) await rt.storage.local.remove('auth')
  return { ok: true, message: 'Saved.' }
}

if (typeof document !== 'undefined' && typeof chrome !== 'undefined' && chrome.storage && document.getElementById('backend-form')) {
  const form = document.getElementById('backend-form') as HTMLFormElement
  const backend = document.getElementById('backend') as HTMLInputElement
  const allow = document.getElementById('allow') as HTMLTextAreaElement
  const status = document.getElementById('status') as HTMLElement
  void chrome.storage.local.get(['backend', 'allowOrigins']).then((v) => {
    backend.value = (v.backend as string) || __WEBAGENT_DEFAULT_BACKEND__
    allow.value = ((v.allowOrigins as string[]) ?? []).join('\n')
  })
  // Colours: the same picker as the panel; saving reaches open panels through storage.onChanged.
  document.querySelector('.options-hero .logo')?.append(icon(document, 'spark'))
  const themeBox = document.getElementById('theme') as HTMLElement
  const paintTheme = (t: Theme): void => {
    applyTheme(document, t)
    themeBox.replaceChildren(themePicker(document, { theme: t }, {
      setTheme: (next) => {
        const n = normalizeTheme(next)
        void saveTheme(chrome, n)
        paintTheme(n)
      },
    }))
  }
  void loadTheme(chrome).then(paintTheme)
  form.addEventListener('submit', (ev) => {
    ev.preventDefault()
    void saveOptions(chrome, backend.value, allow.value).then((r) => {
      status.textContent = r.message
      status.className = r.ok ? 'ok' : 'error'
    })
  })
}
