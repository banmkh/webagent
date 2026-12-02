// The panel's fixed loop texts (stop reasons, refusals) follow the language of the user's request,
// like the server's fixed replies (copilot/i18n.py). Same detection rule as the server.
const VI_MARKS = new Set(['̛', '̉', '̣', '̆'])
const VI_WORDS = new Set(
  'toi ban khong cua nay gi duoc la cho va tim muon cac nhung voi trong tren giup xem hay trang sau xin chao'.split(' '),
)

export function isVietnamese(text: string): boolean {
  if (/[đĐ]/.test(text)) return true
  const d = text.normalize('NFD')
  let prevMark = false
  for (const c of d) {
    const mark = /\p{M}/u.test(c)
    if (VI_MARKS.has(c) || (mark && prevMark)) return true
    prevMark = mark
  }
  const words = d.replace(/\p{M}/gu, '').toLowerCase().match(/[a-z]+/g) ?? []
  return new Set(words.filter((w) => VI_WORDS.has(w))).size >= 2
}

export const STOP_TEXT_VI: Record<string, string> = {
  step_limit: 'Đã dừng sau 8 bước (giới hạn số bước). Các bước ở trên đã xong — gõ “tiếp tục” để làm tiếp từ trang này.',
  no_effect: 'Đã dừng: hai bước vừa rồi không làm trang thay đổi.',
  origin_left: 'Đã dừng: trang đã chuyển sang một website khác.',
  origin_denied: 'WebAgent không hoạt động trên loại trang này (ngân hàng, y tế, chính phủ, đăng nhập hoặc mạng nội bộ).',
  auth: 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.',
  rate_limited: 'Đang có quá nhiều yêu cầu. Vui lòng đợi một phút.',
  quota: 'Bạn đã dùng hết lượt của hôm nay.',
  persist_failed: 'Đã dừng: bộ nhớ trình duyệt đã đầy.',
  interrupted: 'Bước trước bị gián đoạn (trình duyệt tạm dừng extension). Vui lòng hỏi lại.',
  navigation_timeout: 'Đã dừng: trang tải quá lâu.',
  not_granted: 'WebAgent cần bạn cho phép để làm việc trên trang này.',
  network: 'Không kết nối được tới máy chủ WebAgent.',
  cancelled: 'Đã huỷ.',
  page_changed: 'Trang đã thay đổi trước khi bước kịp chạy. Vui lòng hỏi lại.',
  refused: 'Bước đó bị từ chối vì lý do an toàn.',
}

export const REFUSAL_TEXT_VI: Record<string, string> = {
  ui_origin_denied: 'WebAgent không hoạt động trên trang này.',
  ui_challenge_page: 'Trang này yêu cầu xác minh bạn là người. Bạn vui lòng tự hoàn tất.',
  ui_sensitive_field: 'Ô này cần bạn tự nhập (mật khẩu, thẻ hoặc mã).',
  ui_level_refused: 'Trợ lý bị chặn làm thao tác đó trên trang này.',
  verification_failed: 'Mã xác nhận không đúng.',
  verification_locked: 'Nhập sai mã quá nhiều lần, bước đã bị huỷ. Vui lòng hỏi lại.',
  ui_cross_origin: 'Liên kết đó dẫn sang website khác, trợ lý sẽ không mở.',
  quota_exceeded: 'Bạn đã dùng hết lượt của hôm nay.',
  unknown_action: 'Tôi chưa tìm được bước phù hợp trên trang này. Bạn nói rõ hơn được không?',
  ui_invalid_step: 'Tôi chưa biết cách làm bước đó trên trang này. Bạn làm giúp phần đó, hoặc hỏi theo cách khác nhé.',
  ui_slider_stuck: 'Tôi không kéo được thanh trượt đó. Bạn kéo giúp rồi gõ "tiếp tục" nhé.',
}
