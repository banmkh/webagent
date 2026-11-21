import { describe, expect, it } from 'vitest'
import { maskPii } from '../pii'

describe('maskPii', () => {
  it('pii formats recall table', () => {
    const cases: Array<[string, string]> = [
      ['Call +84 90 123 4567 today', '[phone]'],
      ['Hotline (090) 123-4567', '[phone]'],
      ['SĐT 0901234567', '[phone]'],
      ['SSN 123-45-6789', '[id]'],
      ['Card 4111 1111 1111 1111', '[card]'],
      ['IBAN GB82WEST12345698765432', '[iban]'],
      ['jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJlX2hlcmU', '[token]'],
      ['mail me at an.nguyen@example.com', '[email]'],
      ['link ?reset=abc123def456ghi789jkl012mno', '[token]'],
      ['#access_token=xyz', 'access_token=…'],
    ]
    for (const [input, mark] of cases) {
      const out = maskPii(input)
      expect([input, out.includes(mark)]).toEqual([input, true])
    }
    expect(maskPii('Call +84 90 123 4567 today')).not.toMatch(/\d{3} \d{4}/)
  })

  it('prices not masked', () => {
    for (const p of ['Price £53.74', '£45.17', '1,234.00 USD', 'Giá 250.000đ', '1.250.000 VND', '$19.99', 'Total 12,345,678.90']) {
      expect(maskPii(p)).toBe(p)
    }
  })

  it('ordinary numbers and dates are kept', () => {
    for (const p of ['Published 2026-11-20', 'Order #12345', 'In stock (22 available)', 'Page 3 of 50', '2-3 days']) {
      expect(maskPii(p)).toBe(p)
    }
  })

  it('pii masked unless user typed', () => {
    const page = 'Contact: an.nguyen@example.com, 0901234567'
    expect(maskPii(page)).toBe('Contact: [email], [phone]')
    expect(maskPii(page, ['my email is an.nguyen@example.com'])).toBe('Contact: an.nguyen@example.com, [phone]')
    expect(maskPii(page, ['call 0901234567'])).toBe('Contact: [email], 0901234567')
  })
})
