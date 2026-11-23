"""Reply language for the server's FIXED texts (abstain, "no actions", loop-stop notes).

LLM-written answers already follow the user's language; the fixed strings were English only, so a
Vietnamese user got "I couldn't find that on this page." `localize` swaps a known fixed reply for
its Vietnamese form when the user's message is Vietnamese. Anything else passes through unchanged,
so English users and all LLM-written text are untouched. Applied once, in respond_node.
"""

from __future__ import annotations

import re
import unicodedata

# In NFD form: horn (ơ ư), hook above (ả), dot below (ạ) and breve (ă) are (practically)
# Vietnamese-only marks; so is a letter carrying TWO marks (ế = e + circumflex + acute).
_VI_MARKS = {"\u031b", "\u0309", "\u0323", "\u0306"}
_VI_WORDS = frozenset(
    "toi ban khong cua nay gi duoc la cho va tim muon cac nhung voi trong tren giup xem hay trang sau xin chao".split()
)


def is_vietnamese(text: str) -> bool:
    """Vietnamese marks (or đ), or — for unaccented typing — two common Vietnamese words."""
    if "đ" in text or "Đ" in text:
        return True
    decomposed = unicodedata.normalize("NFD", text)
    prev_mark = False
    for c in decomposed:
        mark = unicodedata.combining(c) != 0
        if c in _VI_MARKS or (mark and prev_mark):
            return True
        prev_mark = mark
    words = set(re.findall(r"[a-z]+", "".join(c for c in decomposed if not unicodedata.combining(c)).lower()))
    return len(words & _VI_WORDS) >= 2


_EXACT_VI = {
    "I couldn't find that on this page.": "Tôi không tìm thấy thông tin này trên trang.",
    "I don't have enough information in the knowledge base to answer that. Please contact support for help.":
        "Tôi chưa có đủ thông tin trong tài liệu để trả lời câu này. Bạn vui lòng liên hệ bộ phận hỗ trợ.",
    "Right now I can answer questions from the site docs. No account actions are available in this session.":
        "Hiện tôi có thể trả lời câu hỏi dựa trên tài liệu của trang. Phiên này chưa có thao tác tài khoản nào.",
    "Done — the requested steps have been completed.": "Xong — các bước bạn yêu cầu đã được thực hiện.",
    "👋 Hi! I can answer questions from the docs and help you with supported actions. What would you like to know or do?":
        "👋 Xin chào! Tôi có thể trả lời câu hỏi và giúp bạn thực hiện các thao tác được hỗ trợ. Bạn muốn biết hay làm gì?",
    "I didn't understand your request. Could you rephrase or let me know what you'd like to do?":
        "Tôi chưa hiểu yêu cầu của bạn. Bạn có thể nói lại hoặc cho tôi biết bạn muốn làm gì không?",
    "On this page I can:\n"
    "- **Answer questions** about what the page shows, citing the parts I used.\n"
    "- **Operate the page** for you: fill fields, choose options, click buttons and links "
    "(search, filters, opening items). Simple steps run right away; anything that submits or "
    "changes data asks you to confirm first.\n"
    "- I never type passwords, card numbers or codes, and I don't solve CAPTCHAs: I hand those "
    "steps to you.":
        "Trên trang này tôi có thể:\n"
        "- **Trả lời câu hỏi** về nội dung trang, kèm trích dẫn phần đã dùng.\n"
        "- **Thao tác trang** giúp bạn: điền ô, chọn mục, bấm nút và link (tìm kiếm, bộ lọc, mở "
        "sản phẩm…). Bước đơn giản chạy ngay; bước gửi hoặc thay đổi dữ liệu sẽ hỏi bạn xác nhận trước.\n"
        "- Tôi không bao giờ gõ mật khẩu, số thẻ hay mã xác thực, và không giải CAPTCHA: những bước "
        "đó tôi chuyển lại cho bạn.",
}
_VERB_VI = {"clicked": "bấm", "filled": "điền", "selected": "chọn"}
_STEP_DONE = re.compile(r'^That step was just completed \((clicked|filled|selected) "(.*)"\); stopping so it isn\'t repeated\.$', re.S)
_STEP_CAP = re.compile(r"^Stopped: step limit reached \((\d+) UI steps\)\. Tell me what to do next\.$")
_PROVIDE = re.compile(r"^Could you provide the '([^']*)' for this action\?$")
_DONE_SO_FAR = re.compile(r"^Done so far: (.*)\. Tell me what to do next\.$", re.S)
_LOGOUT_STOP = re.compile(r'^Stopped before clicking "(.*)": you did not ask to sign out\.$', re.S)
_CYCLE_STOP = re.compile(r'^Stopped before clicking "(.*)" again: I was going back and forth between the same pages\.$', re.S)
_NAV_DONE = re.compile(r'^Done: clicked "(.*)" and the page changed; stopping instead of clicking it again\.$', re.S)


def localize(answer: str, message: str) -> str:
    """The Vietnamese form of a known fixed reply (answer or clarifying question) when the user
    wrote Vietnamese; else unchanged."""
    if not answer or not is_vietnamese(message or ""):
        return answer
    if answer in _EXACT_VI:
        return _EXACT_VI[answer]
    m = _STEP_DONE.match(answer)
    if m:
        return f'Bước này vừa làm xong ({_VERB_VI[m.group(1)]} "{m.group(2)}"); tôi dừng lại để không lặp lại.'
    m = _NAV_DONE.match(answer)
    if m:
        return f'Xong: đã bấm "{m.group(1)}" và trang đã chuyển; tôi dừng lại thay vì bấm lần nữa.'
    m = _DONE_SO_FAR.match(answer)
    if m:
        steps = m.group(1)
        for en, vi in (("filled ", "đã điền "), ("clicked ", "đã bấm "), ("selected ", "đã chọn ")):
            steps = steps.replace(en, vi)
        return f"Những gì đã làm: {steps}. Bạn muốn làm gì tiếp?"
    m = _CYCLE_STOP.match(answer)
    if m:
        return f'Tôi dừng trước khi bấm lại "{m.group(1)}": tôi đang đi qua đi lại giữa cùng các trang.'
    m = _LOGOUT_STOP.match(answer)
    if m:
        return f'Tôi dừng trước khi bấm "{m.group(1)}": bạn không yêu cầu đăng xuất.'
    m = _STEP_CAP.match(answer)
    if m:
        return f"Đã dừng: đạt giới hạn {m.group(1)} bước thao tác. Bạn muốn làm gì tiếp?"
    m = _PROVIDE.match(answer)
    if m:
        return f"Bạn cho tôi biết '{m.group(1)}' để thực hiện thao tác này nhé?"
    return answer
