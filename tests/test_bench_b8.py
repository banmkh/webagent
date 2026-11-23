"""B8 page-grounded benchmark: the data set is self-consistent and the grader is mechanical.

Skipped in the Docker builder (bench/ is not copied into the image)."""

import json
import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parents[1] / "bench"
if not (BENCH / "b8_page.py").exists():
    pytest.skip("bench/ not present (Docker builder stage)", allow_module_level=True)
sys.path.insert(0, str(BENCH))

import b8_page as b8  # noqa: E402
from copilot.config import load_config  # noqa: E402
from copilot.ui_page_model import has_page_text, parse_v2  # noqa: E402

DATA = json.loads((BENCH / "data" / "page_questions.json").read_text(encoding="utf-8"))


def page_text(page: dict) -> str:
    return " ".join([page["title"]] + [s["heading"] + " " + s["text"] for s in page["main_text"]]
                    + [f["label"] + " " + f["value"] for f in page["facts"]])


@pytest.mark.parametrize("q", [q for q in DATA["questions"] if q["type"] != "neg"], ids=lambda q: q["id"])
def test_every_answerable_question_has_a_fact_on_its_page(q):
    text = page_text(DATA["pages"][q["page"]])
    for group in q["facts"]:
        assert any(b8.has(alt, text) for alt in group), (q["id"], group)


def test_question_mix():
    types = [q["type"] for q in DATA["questions"]]
    assert len(types) == 33 and types.count("neg") == 9 and types.count("deictic") == 11
    assert all(q["referent"] for q in DATA["questions"] if q["type"] == "deictic")
    assert len({q["id"] for q in DATA["questions"]}) == len(types)


@pytest.mark.parametrize("name", sorted(DATA["pages"]))
def test_pages_parse_as_v2_and_v1(name):
    page = DATA["pages"][name]
    snap = parse_v2(b8.raw_v2(page), load_config(), b8.EXT)
    assert has_page_text(snap)
    v1 = b8.raw_v1(page)
    assert "main_text" not in v1 and "v" not in v1


def test_grader():
    q = {"type": "direct", "facts": [["5.000.000", "5 triệu"], ["giải nhất"]]}
    assert b8.grade(q, "Giải nhất được 5 000 000 đồng", False)
    assert b8.grade(q, "giai nhat: 5 trieu", False)  # diacritics folded
    assert not b8.grade(q, "Giải nhất được 3.000.000 đồng", False)
    assert not b8.grade(q, "5.000.000 giải nhất", True)  # an abstention never scores an answerable item
    neg = {"type": "neg"}
    assert b8.grade(neg, "", True) and not b8.grade(neg, "Phí 100k", False)
    assert b8.is_abstain(b8.PAGE_ABSTAIN_ANSWER) and b8.is_abstain("<ABSTAIN>") and b8.is_abstain("Tôi không tìm thấy thông tin này trên trang.") and not b8.is_abstain("12 left")


def test_referent_check():
    q = {"referent": "Khai Xuân 2026"}
    assert b8.referent_ok(q, {"resolved": "cuoc thi Khai Xuan 2026 dien ra khi nao"})
    assert not b8.referent_ok(q, {"resolved": "cuộc thi này"})
