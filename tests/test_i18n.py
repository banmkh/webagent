"""Fixed server replies follow the user's language; everything else passes through."""

import pytest

from copilot.i18n import is_vietnamese, localize
from copilot.nodes.answer_plan import PAGE_ABSTAIN_ANSWER


@pytest.mark.parametrize("text", ["tìm giúp tôi áo polo", "các thương hiệu của sản phẩm", "toi muon tim ao", "Đặt hàng"])
def test_vietnamese_detected(text):
    assert is_vietnamese(text)


@pytest.mark.parametrize("text", ["What can I do on this page?", "café menu", "", "Ở"[:0] + "price of this?"])
def test_other_text_not_vietnamese(text):
    assert not is_vietnamese(text)


def test_fixed_replies_localized_for_vietnamese():
    assert localize(PAGE_ABSTAIN_ANSWER, "thương hiệu nào?") == "Tôi không tìm thấy thông tin này trên trang."
    assert localize('Done: clicked "Trang 2" and the page changed; stopping instead of clicking it again.',
                    "sang trang sau") == 'Xong: đã bấm "Trang 2" và trang đã chuyển; tôi dừng lại thay vì bấm lần nữa.'


def test_english_and_llm_text_pass_through():
    assert localize(PAGE_ABSTAIN_ANSWER, "which brands?") == PAGE_ABSTAIN_ANSWER
    assert localize("Áo polo có 4 mẫu.", "áo polo có mấy mẫu?") == "Áo polo có 4 mẫu."
