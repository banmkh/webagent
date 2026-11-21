// User-chosen look for the panel and the options page: a preset palette (accent → accent-2 gradient)
// or any custom accent colour, plus light / dark / follow-the-system. Pure helpers are unit-tested;
// applyTheme only writes CSS custom properties through the CSSOM (allowed by the page CSP).
// Future (roadmap): a user-uploaded image as the panel background.

export type ThemeMode = 'auto' | 'light' | 'dark'

export interface Theme {
  preset: string // a PRESETS id, or 'custom'
  accent: string // #rrggbb
  mode: ThemeMode
}

export interface Preset {
  id: string
  name: string
  accent: string
  accent2: string
}

export const PRESETS: Preset[] = [
  { id: 'ocean', name: 'Ocean', accent: '#2563eb', accent2: '#06b6d4' },
  { id: 'violet', name: 'Violet', accent: '#7c3aed', accent2: '#ec4899' },
  { id: 'sunset', name: 'Sunset', accent: '#f97316', accent2: '#e11d48' },
  { id: 'forest', name: 'Forest', accent: '#059669', accent2: '#65a30d' },
  { id: 'rose', name: 'Rose', accent: '#db2777', accent2: '#f59e0b' },
  { id: 'midnight', name: 'Midnight', accent: '#4f46e5', accent2: '#0ea5e9' },
]

export const DEFAULT_THEME: Theme = { preset: 'ocean', accent: '#2563eb', mode: 'auto' }

const HEX = /^#[0-9a-f]{6}$/i

export function isHex(s: unknown): s is string {
  return typeof s === 'string' && HEX.test(s)
}

export function normalizeTheme(raw: unknown): Theme {
  const r = (raw && typeof raw === 'object' ? raw : {}) as Partial<Theme>
  const mode: ThemeMode = r.mode === 'light' || r.mode === 'dark' ? r.mode : 'auto'
  const preset = PRESETS.find((p) => p.id === r.preset)
  if (preset) return { preset: preset.id, accent: preset.accent, mode }
  if (r.preset === 'custom' && isHex(r.accent)) return { preset: 'custom', accent: r.accent.toLowerCase(), mode }
  return { ...DEFAULT_THEME, mode }
}

function rgb(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16)
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255]
}

function toHex(r: number, g: number, b: number): string {
  return '#' + [r, g, b].map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('')
}

export function hexToHsl(hex: string): [number, number, number] {
  const [r, g, b] = rgb(hex).map((v) => v / 255)
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const l = (max + min) / 2
  if (max === min) return [0, 0, l]
  const d = max - min
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min)
  const h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4
  return [h * 60, s, l]
}

export function hslToHex(h: number, s: number, l: number): string {
  const k = (n: number): number => (n + h / 30) % 12
  const a = s * Math.min(l, 1 - l)
  const f = (n: number): number => l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))
  return toHex(f(0) * 255, f(8) * 255, f(4) * 255)
}

// The gradient partner: the preset's own, or the custom accent rotated 40° around the hue circle.
export function secondColor(theme: Theme): string {
  const preset = PRESETS.find((p) => p.id === theme.preset)
  if (preset) return preset.accent2
  const [h, s, l] = hexToHsl(theme.accent)
  return hslToHex((h + 40) % 360, Math.min(1, s * 1.05), Math.min(0.62, Math.max(0.38, l)))
}

function luminance(hex: string): number {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p)
  return (x + 0.05) / (y + 0.05)
}

// Text colour on the accent: white unless dark ink reads better (WCAG contrast ratio).
export function inkOn(hex: string): string {
  return contrast(hex, '#ffffff') >= contrast(hex, '#0b1020') ? '#ffffff' : '#0b1020'
}

// Ink for text drawn over the accent gradient: the one whose WORST contrast across both ends is best.
export function inkOnGradient(a: string, b: string): string {
  const score = (ink: string): number => Math.min(contrast(a, ink), contrast(b, ink))
  return score('#ffffff') >= score('#0b1020') ? '#ffffff' : '#0b1020'
}

export function themeVars(theme: Theme): Record<string, string> {
  const a2 = secondColor(theme)
  const [r, g, b] = rgb(theme.accent)
  return {
    '--accent': theme.accent,
    '--accent-2': a2,
    '--accent-fg': inkOnGradient(theme.accent, a2),
    '--accent-soft': `rgba(${r}, ${g}, ${b}, 0.12)`,
    '--accent-ring': `rgba(${r}, ${g}, ${b}, 0.35)`,
    '--grad': `linear-gradient(135deg, ${theme.accent}, ${a2})`,
  }
}

export function applyTheme(doc: Document, theme: Theme): void {
  const root = doc.documentElement
  for (const [k, v] of Object.entries(themeVars(theme))) root.style.setProperty(k, v)
  if (theme.mode === 'auto') root.removeAttribute('data-theme')
  else root.setAttribute('data-theme', theme.mode)
}

export async function loadTheme(rt: typeof chrome): Promise<Theme> {
  try {
    return normalizeTheme((await rt.storage.local.get('theme')).theme)
  } catch {
    return DEFAULT_THEME
  }
}

export async function saveTheme(rt: typeof chrome, theme: Theme): Promise<void> {
  await rt.storage.local.set({ theme: normalizeTheme(theme) })
}
