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


@pytest.mark.parametrize("en,vi", [
    ("Done — the requested steps have been completed.", "Xong — các bước bạn yêu cầu đã được thực hiện."),
    ("Stopped: step limit reached (8 UI steps). Tell me what to do next.",
     "Đã dừng: đạt giới hạn 8 bước thao tác. Bạn muốn làm gì tiếp?"),
    ("Could you provide the 'game_id' for this action?", "Bạn cho tôi biết 'game_id' để thực hiện thao tác này nhé?"),
    ("I didn't understand your request. Could you rephrase or let me know what you'd like to do?",
     "Tôi chưa hiểu yêu cầu của bạn. Bạn có thể nói lại hoặc cho tôi biết bạn muốn làm gì không?"),
])
def test_every_fixed_text_has_a_vietnamese_form(en, vi):
    assert localize(en, "giúp tôi với") == vi
    assert localize(en, "help me please") == en


def test_every_exact_entry_is_a_real_server_string():
    """Guards against the table drifting from the code: each English key must exist in src."""
    from pathlib import Path

    from copilot import i18n

    src = " ".join(p.read_text(encoding="utf-8") for p in Path(i18n.__file__).parent.rglob("*.py")
                   if p.name != "i18n.py")
    flat = " ".join(src.split()).replace('" "', "").replace("\\n", "\n")
    for key in i18n._EXACT_VI:
        probe = key.split("\n")[0][:40]
        assert probe in flat, probe


def test_cycle_stop_is_localized():
    from copilot.i18n import localize

    out = localize('Stopped before clicking "Men" again: I was going back and forth between the same pages.', "áo nam đẹp")
    assert out == 'Tôi dừng trước khi bấm lại "Men": tôi đang đi qua đi lại giữa cùng các trang.'


def test_one_item_or_a_price_is_not_a_repetition_request():
    from copilot.ui_agent import asks_repetition

    assert not asks_repetition("1 bộ trang phục nam đẹp")
    assert not asks_repetition("áo polo giá dưới 500000")
    assert asks_repetition("thêm 3 váy vào giỏ") and asks_repetition("Go forward 3 pages")
