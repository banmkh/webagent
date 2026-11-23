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
    "toi ban khong cua nay gi duoc la cho va tim muon cac nhung voi trong tren giup xem hay trang sau".split()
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
}
_VERB_VI = {"clicked": "bấm", "filled": "điền", "selected": "chọn"}
_STEP_DONE = re.compile(r'^That step was just completed \((clicked|filled|selected) "(.*)"\); stopping so it isn\'t repeated\.$', re.S)
_NAV_DONE = re.compile(r'^Done: clicked "(.*)" and the page changed; stopping instead of clicking it again\.$', re.S)


def localize(answer: str, message: str) -> str:
    """The Vietnamese form of a known fixed reply when the user wrote Vietnamese; else unchanged."""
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
    return answer
