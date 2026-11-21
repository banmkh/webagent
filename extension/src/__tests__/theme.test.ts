import { describe, expect, it } from 'vitest'
import { applyTheme, contrast, DEFAULT_THEME, inkOn, inkOnGradient, isHex, normalizeTheme, PRESETS, secondColor, themeVars } from '../theme'

describe('theme', () => {
  it('normalizes anything stored into a valid theme', () => {
    expect(normalizeTheme(undefined)).toEqual(DEFAULT_THEME)
    expect(normalizeTheme({ preset: 'violet', accent: '#000000', mode: 'dark' })).toEqual({ preset: 'violet', accent: '#7c3aed', mode: 'dark' })
    expect(normalizeTheme({ preset: 'custom', accent: '#ABCDEF' })).toEqual({ preset: 'custom', accent: '#abcdef', mode: 'auto' })
    expect(normalizeTheme({ preset: 'custom', accent: 'red; background:url(x)' })).toEqual(DEFAULT_THEME)
    expect(normalizeTheme({ preset: 'nope', mode: 'neon' })).toEqual(DEFAULT_THEME)
    expect(isHex('#12345')).toBe(false)
  })

  it('header text on every preset gradient keeps at least 3:1 at both ends', () => {
    for (const p of PRESETS) {
      const ink = inkOnGradient(p.accent, p.accent2)
      expect([p.id, Math.min(contrast(p.accent, ink), contrast(p.accent2, ink)) >= 3]).toEqual([p.id, true])
    }
  })

  it('a light custom accent gets dark text, a dark one white text', () => {
    expect(inkOn('#fde047')).toBe('#0b1020')
    expect(inkOn('#1e3a8a')).toBe('#ffffff')
  })

  it('custom accent gets a hue-shifted gradient partner; presets use their own', () => {
    expect(secondColor({ preset: 'sunset', accent: '#f97316', mode: 'auto' })).toBe('#e11d48')
    const two = secondColor({ preset: 'custom', accent: '#ff0000', mode: 'auto' })
    expect(isHex(two) && two !== '#ff0000').toBe(true)
  })

  it('applyTheme writes CSS variables and the mode attribute', () => {
    applyTheme(document, { preset: 'forest', accent: '#059669', mode: 'dark' })
    const st = document.documentElement.style
    expect(st.getPropertyValue('--accent')).toBe('#059669')
    expect(st.getPropertyValue('--accent-2')).toBe('#65a30d')
    expect(document.documentElement.getAttribute('data-theme')).toBe('dark')
    applyTheme(document, DEFAULT_THEME)
    expect(document.documentElement.hasAttribute('data-theme')).toBe(false)
    expect(Object.keys(themeVars(DEFAULT_THEME))).toContain('--grad')
  })
})
