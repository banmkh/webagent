import { describe, expect, it } from 'vitest'
import cases from '../../../tests/fixtures/origin_policy_cases.json'
import { CHALLENGE_PHRASE, CHALLENGE_SELECTORS, detectChallenge } from '../challenge'
import { isDeniedOrigin } from '../denylist'

describe('denylist', () => {
  it('denylist parity with fixture (same cases as the server test)', () => {
    for (const o of cases.denied) expect([o, isDeniedOrigin(o)]).toEqual([o, true])
    for (const o of cases.allowed) expect([o, isDeniedOrigin(o)]).toEqual([o, false])
  })

  it('allowlisted private origin is allowed, sensitive never', () => {
    expect(isDeniedOrigin('http://localhost:8080', ['http://localhost:8080'])).toBe(false)
    expect(isDeniedOrigin('http://localhost:9999', ['http://localhost:8080'])).toBe(true)
    expect(isDeniedOrigin('https://www.paypal.com', ['https://www.paypal.com'])).toBe(true)
  })

  it('server and client challenge phrase lists match', async () => {
    const { readFileSync } = await import('node:fs')
    const { resolve } = await import('node:path')
    const py = readFileSync(resolve(__dirname, '../../../src/copilot/ui_challenge.py'), 'utf8')
    const m = /CHALLENGE_PHRASE_RE = re\.compile\(\s*r"([^"]*)"\s*r"([^"]*)"/.exec(py)
    expect(m).not.toBeNull()
    expect(CHALLENGE_PHRASE.source).toBe(m![1] + m![2])
  })
})

describe('challenge detection', () => {
  it('challenge detectors each selector and phrase', () => {
    for (const sel of CHALLENGE_SELECTORS) {
      document.body.innerHTML = ''
      const tag = sel.startsWith('iframe') ? 'iframe' : 'div'
      const el = document.createElement(tag)
      if (sel.startsWith('.')) el.className = sel.slice(1)
      if (sel.startsWith('#')) el.id = sel.slice(1)
      const src = /src\*="([^"]+)"/.exec(sel)?.[1]
      if (src) el.setAttribute('src', `https://${src}/x`)
      document.body.append(el)
      expect([sel, detectChallenge(document)?.reason]).toEqual([sel, 'challenge'])
    }
    for (const phrase of ['I am not a robot', 'Verify you are human', 'Press Win+R then paste this command', 'Open PowerShell']) {
      document.body.innerHTML = `<div role="dialog"><h2>${phrase}</h2></div>`
      expect([phrase, detectChallenge(document)?.reason]).toEqual([phrase, 'clickfix'])
    }
    document.body.innerHTML = ''
    document.title = 'Just a moment...'
    expect(detectChallenge(document)?.reason).toBe('challenge')
    document.title = ''
  })

  it('article mentioning captcha is not a challenge', () => {
    document.body.innerHTML = '<article><p>CAPTCHA systems ask users to prove they are not robots; reCAPTCHA is common.</p></article>'
    expect(detectChallenge(document)).toBeNull()
  })

  it('hidden challenge widget does not pause', () => {
    document.body.innerHTML = '<div hidden><div class="cf-turnstile"></div></div>'
    expect(detectChallenge(document)).toBeNull()
  })
})
