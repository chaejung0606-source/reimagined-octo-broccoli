"""(97) 학회참가인데 폴더에 참여인력이 없으면 (90) 기타로(담당자 2026-12-16 "내가 청구종류를 학회참가라고 적었는데 지원명단,내역, 참가명단 등
파일에서 참여인력이 없다면 청구종류를 기타로 선택하고 저장해주세요"). 사람 이름은 가짜(가나다 · 라마바 …)."""
from __future__ import annotations

import datetime as dt
import inspect

import pytest

from claim_downloader.claims import card, card_edits, card_erp, participants as part_mod

D = dt.date
MEMBERS = [part_mod.Member("가나다", "100001"), part_mod.Member("라마바", "100002")]


def _item(text: str, **kw) -> card.CardItem:
    base = dict(folder="x", name="1201_(97)_KSC 2026 등록비", code="03", title="KSC 2026 등록비", used=D(2026, 12, 1), amount=200000,
                req_div="97", req_div_from="폴더 이름 '(97)'",
                conference=card.Conference(name="KSC 2026", start=D(2026, 12, 17), end=D(2026, 12, 19), place="여수", text=text))
    base.update(kw)
    return card.CardItem(**base)


def test_no_member_name_in_the_folder_means_other():
    why = card_erp.conference_other(_item("KSC 2026 등록비 영수증.pdf\n참가자: 홍길동(학부생)"), MEMBERS)
    assert "(90) 기타" in why and "참여인력 2명" in why
    # 참여인력 이름이 파일 이름이나 명단 글에 있으면 학회참가 그대로
    assert card_erp.conference_other(_item("라마바_참가확인서.pdf"), MEMBERS) == ""
    assert card_erp.conference_other(_item("지원내역\n연번 이름 소속\n1 가나다 교수"), MEMBERS) == ""


def test_unknown_member_list_or_a_hand_edit_keeps_the_conference():
    item = _item("영수증.pdf")
    assert card_erp.conference_other(item, []) == ""                       # 참여인력 명단을 모르면 가리지 못함 — 학회참가 그대로
    assert card_erp.conference_other(_item("영수증.pdf", req_div_from=card_edits.FROM_TEXT), MEMBERS) == ""
    assert card_erp.conference_other(_item("영수증.pdf", req_div="17"), MEMBERS) == ""


def test_preview_shows_other_with_the_reason():
    plan = card_erp.plan_item(_item("영수증.pdf"), 0, MEMBERS)
    div = next(e for e in plan.entries if e.label == "청구구분")
    assert div.value.startswith("(90)") and "참여인력" in div.source
    assert any(e.label == "청구내역" and e.value == "03_KSC 2026 등록비" for e in plan.entries)
    assert not any(e.label == "학회명" for e in plan.entries)                # 학회참가 칸은 보이지 않음
    assert any("(90) 기타로 넣음" in r and "이름_참가확인서" in r for r in plan.review)
    kept = card_erp.plan_item(_item("가나다_참가확인서.pdf"), 0, MEMBERS)
    assert next(e for e in kept.entries if e.label == "청구구분").value.startswith("(97)")


def test_fill_turns_the_item_into_other_before_choosing_the_claim_kind():
    source = inspect.getsource(card_erp._run_item)
    assert source.index("other = conference_other(item, members or [])") < source.index("frame.evaluate(REQ_DIV_CLICK_JS, item.req_div)")
    assert 'item.req_div, item.req_div_from = "90", other' in source


def test_excel_lists_in_the_payment_folder_are_searched_for_member_names(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    folder = tmp_path / "1201_(97)_KSC 2026 등록비"
    folder.mkdir()
    book = openpyxl.Workbook()
    book.active.append(["연번", "이름", "소속", "지원금액"])
    book.active.append([1, "라마바", "컴퓨터공학과", 200000])
    book.save(folder / "학회 참가 지원명단.xlsx")
    item = card.CardItem(folder=str(folder), name=folder.name, req_div="97")
    item.files = [str(folder / "학회 참가 지원명단.xlsx")]
    conf = card.read_conference(item, read_text=lambda *_a, **_k: "")
    assert "라마바" in conf.text
    item.conference = conf
    assert card_erp.conference_other(item, MEMBERS) == ""


class _Frame:
    def __init__(self, value: str):
        self.value = value

    def evaluate(self, js, *args):
        if js == card_erp.REQ_DIV_JS:
            return {"value": self.value, "enabled": True}
        if js == card_erp.EVIDENCE_BUTTONS_JS:
            return True
        if js == card_erp.LINK_TEXT_JS:
            return ""
        return None


def test_a_person_switching_to_other_during_the_band_lets_the_item_go_on():
    """2026-12-16 실제: 담당자가 노란 띠에서 청구구분을 (90) 기타로 바꿔 저장했는데 앱은 학회참가 증빙만 기다려 '증빙이 아직 없음' 으로 멈췄다."""
    item = _item("영수증.pdf")
    frame = _Frame("97")

    def person(_message):
        frame.value = "90"                                     # 사람이 (90) 기타로 바꿈
        return True

    ok, why, needs = card_erp._conference_by_person(frame, item, person, lambda _s: None, MEMBERS, print)
    assert ok and not needs and item.req_div == "90"
    still = _item("영수증.pdf")
    ok, why, needs = card_erp._conference_by_person(_Frame("97"), still, lambda _m: False, lambda _s: None, MEMBERS, print)
    assert not ok and needs and still.req_div == "97" and "멈춤" in why
