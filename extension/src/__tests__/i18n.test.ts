import { describe, expect, it } from 'vitest'
import { isVietnamese, REFUSAL_TEXT_VI, STOP_TEXT_VI } from '../i18n'

describe('panel fixed-text language', () => {
  it('detects Vietnamese like the server', () => {
    for (const t of ['tìm giúp tôi áo polo', 'Đặt hàng', 'toi muon tim ao', 'thêm vào giỏ hàng']) expect(isVietnamese(t)).toBe(true)
    for (const t of ['What can I do here?', 'café menu', '', 'add it to my cart']) expect(isVietnamese(t)).toBe(false)
  })
  it('every stop reason and refusal has a Vietnamese text', () => {
    for (const k of ['step_limit', 'no_effect', 'page_changed', 'network', 'refused', 'interrupted']) expect(STOP_TEXT_VI[k]).toBeTruthy()
    for (const k of ['ui_sensitive_field', 'ui_level_refused', 'unknown_action']) expect(REFUSAL_TEXT_VI[k]).toBeTruthy()
  })
})
