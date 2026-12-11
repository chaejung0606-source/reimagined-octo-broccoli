"""출장증빙 — 포인트 · 마일리지로 낸 금액은 청구금액에서 뺀다(담당자 2026-12-11, CLAUDE.md 28절).

보완 요청 "철도운임을 포인트로 결제한 금액은 청구금액에서 제외하여 주시기 바랍니다" — 코레일 영수증의 영수금액 40,000원이
'포인트 결제 · 결제금액 100원' + '계좌이체 결제 · 결제금액 39,900원' 인데 앱은 40,000원을 적었다.
값(역 · 금액 · 번호)은 모두 지어낸 것이다.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from test_travel_people import FakeWorker, _image, _receipt_pdf

from claim_downloader.travel import model


@pytest.fixture()
def qapp():
    pytest.importorskip("PySide6")
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        pytest.skip(str(exc))
    return QApplication.instance() or QApplication([])

KORAIL = """영수증(고객용) KORAIL
2026년 11월 20일(금) KTX 414 일반실
가나송정 11:05 → 다라 12:39
어른 1매 정차 할인
영수금액 40,000원
포인트 결제
승인일시 20261119
승인번호 1111222233
결제금액 100원
계좌이체 결제
승인일시 20261105
승인번호 20261105NP1111222233
결제금액 39,900원
발행일시 2026년 11월 24일"""


def test_paid_amount_takes_the_money_part_of_each_payment_block():
    paid = model.paid_amount(KORAIL)
    assert (paid.amount, paid.points, paid.unsure) == (39900, 100, False)
    assert model.guess_amount(KORAIL) == 40000                       # 전에는 이것(가장 큰 금액)을 적었다
    # 결제금액과 금액이 줄로 나뉜 글자 · 콤마 숫자만
    split = KORAIL.replace("결제금액 100원", "결제금액\n100원").replace("결제금액 39,900원", "결제금액\n39,900")
    assert model.paid_amount(split).amount == 39900
    # 머리 줄에 금액이 붙은 꼴 · 쿠폰
    assert model.paid_amount("합계 13,000원\n포인트사용 : 1,000원\n신용카드 결제 12,000원").amount == 12000
    assert model.paid_amount("쿠폰 사용 2,000원\n카카오페이 결제\n결제금액 8,000원") == model.Paid(8000, 2000)


def test_paid_amount_ignores_earned_or_zero_points_and_is_unsure_without_the_money_part():
    card = "가맹점 가나식당\n합계 12,000원\n카드 결제\n승인번호 12345678\n결제금액 12,000원\n포인트 적립 120원\n사용가능 포인트 1,234원"
    assert model.paid_amount(card) == model.Paid(None)                # 적립 · 사용가능은 낸 것이 아니다
    assert model.paid_amount("카드 결제\n결제금액 12,000원\n사용포인트 0원") == model.Paid(None)
    assert model.paid_amount("가나 영수증\n결제금액 12,000원") == model.Paid(None)
    # 포인트로 냈는데 돈으로 낸 금액을 못 가림 — 모른다(금액을 비워 AI · 사람이 본다)
    assert model.paid_amount("포인트 결제 1,000원\n합계 13,000원").unsure
    assert model.paid_amount("포인트 결제 계좌이체 결제\n결제금액 100원 39,900원").unsure


def test_text_ticket_pdf_claims_only_the_money_and_says_so(qapp, tmp_path):
    """글자가 있는 승차권 PDF — 39,900원을 적고, 금액 칸 말풍선과 출장증빙 글에 '(포인트 100원 제외)'. 사람이 금액을 고치면 그 글은 붙이지 않는다."""
    pytest.importorskip("pypdf")
    from claim_downloader.ui.pages import travel as travel_page
    path = _receipt_pdf(tmp_path / "홍길동_대중교통 증빙.pdf", KORAIL.splitlines())
    ev = model.guess(path, 2026, route=True)
    if not model.pdf_text(path).strip():
        pytest.skip("이 PC 의 글꼴로는 PDF 에 글자가 들어가지 않는다")
    assert (ev.amount, ev.points, ev.scanned) == (39900, 100, False)
    table = travel_page.EvidenceTable(model.PUBLIC)
    table.add_files([path], 2026)
    assert table.item(0, 2).text() == "39,900"
    assert "100원은 뺐습니다" in table.item(0, 2).toolTip() and "40,000원" in table.item(0, 2).toolTip()
    table.mark_unclear()
    assert "100원은 뺐습니다" in table.item(0, 2).toolTip()           # '확인 필요' 칠하기가 말풍선을 지우지 않는다
    shown = table.evidence(2026)[0]
    assert shown.points == 100 and model.public_caption(shown).endswith("39,900원(포인트 100원 제외)")
    table.item(0, 2).setText("40000")
    shown = table.evidence(2026)[0]
    assert shown.amount == 40000 and shown.points is None and "포인트" not in model.public_caption(shown)


def test_points_without_the_money_part_leave_the_amount_for_ai(qapp, tmp_path):
    pytest.importorskip("pypdf")
    from claim_downloader.ui.pages import travel as travel_page
    path = _receipt_pdf(tmp_path / "홍길동_대중교통 증빙 2.pdf",
                        ["2026년 11월 20일 KTX", "가나 → 다라", "영수금액 40,000원", "포인트 결제 100원", "발행일시 2026년 11월 24일"])
    if not model.pdf_text(path).strip():
        pytest.skip("이 PC 의 글꼴로는 PDF 에 글자가 들어가지 않는다")
    ev = model.guess(path, 2026, route=True)
    assert ev.amount is None and ev.scanned
    table = travel_page.EvidenceTable(model.PUBLIC)
    table.add_files([path], 2026)
    assert table.ai_wanted() == [path] and table.item(0, 2).text() == ""


def test_ai_reads_points_apart_from_the_amount(qapp, tmp_path):
    from claim_downloader.travel import ai_read
    from claim_downloader.ui.pages import travel as travel_page
    prompt = ai_read.build_prompt([("/x/a.png", model.PUBLIC)], "x.json")
    assert '"points"' in prompt and "포인트 · 마일리지" in prompt and "amount 39900 · points 100" in prompt
    receipt = ai_read.clean_receipt({"date": "2026-11-20", "amount": "39,900", "points": 100, "mode": "열차",
                                     "origin": "가나송정", "goal": "다라"})
    assert (receipt["amount"], receipt["points"]) == (39900, 100)
    assert ai_read.clean_receipt({"amount": 9000, "points": None})["points"] is None
    found = ai_read.summary(model.PUBLIC, {"receipts": [receipt]})
    assert (found["amount"], found["points"]) == (39900, 100)
    path = _image(tmp_path / "홍길동_대중교통 증빙.png")
    table = travel_page.EvidenceTable(model.PUBLIC)
    table.add_files([path], 2026)
    table.apply_ai(path, found)
    assert table.item(0, 2).text() == "39,900" and "AI" in table.item(0, 2).toolTip() and "100원은 뺐습니다" in table.item(0, 2).toolTip()
    assert table.evidence(2026)[0].points == 100
    # 영수증 둘을 나눌 때도 영수증마다
    two = ai_read.summary(model.PUBLIC, {"receipts": [receipt, dict(receipt, date="2026-11-21", amount=12000, points=None)]})
    assert two["points"] == 100 and [r["points"] for r in two["receipts"]] == [100, None]


def test_older_ai_reads_of_tickets_are_read_again_once(qapp, tmp_path, isolated_home, monkeypatch):
    """포인트를 따로 읽지 않던 판(ai_read.POINTS_V 전)이 읽어 둔 승차권은 한 번 다시 읽는다 — 다시 읽은 뒤에는 캐시로."""
    from claim_downloader.travel import ai_read
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.11.20. 다라)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(
        "출장자 연구원 홍길동\n출장기간 2026. 11. 20.(금) ~ 2026. 11. 20.(금)\n출장지 다라 가나센터\n", encoding="utf-8")
    ktx = _image(folder / "홍길동_대중교통 증빙.png")
    stay = _image(folder / "홍길동_체류 증빙.png")
    old = {"date": "2026-11-20", "amount": 40000, "mode": "열차", "origin": "가나송정", "goal": "다라", "address": "",
           "approvalNo": "", "nights": None}
    ai_read.remember({str(ktx): {"receipts": [old]},
                      str(stay): {"receipts": [dict(old, amount=9000, mode="", origin="", goal="", address="다라시 가나로 1")]}})
    data = json.loads(ai_read.cache_path().read_text(encoding="utf-8"))
    for entry in data["items"].values():
        entry["v"] = 4
    ai_read.cache_path().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    calls = []
    qapp.processEvents()

    def fake_read(files):
        files = [(p, k) for p, k in files if Path(p).is_relative_to(folder)]
        calls.append([Path(p).name for p, _ in files])
        return {p: {"receipts": [dict(old, amount=39900, points=100)]} for p, _ in files}
    monkeypatch.setattr(ai_read, "find_claude", lambda: "claude")
    monkeypatch.setattr(ai_read, "read", fake_read)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    page._go("files")
    public = page.tables["public"]
    for _ in range(200):
        qapp.processEvents()
        if public.item(0, 2) and public.item(0, 2).text() and not page._ai_running:
            break
        time.sleep(0.02)
    assert [c for c in calls if c] == [["홍길동_대중교통 증빙.png"]]     # 체류 영수증은 금액이 없어 다시 읽지 않는다
    assert public.item(0, 2).text() == "39,900"
    trip = page.trips()[0]
    assert trip.public[0].points == 100
    page._reload(str(folder))
    for _ in range(5):
        qapp.processEvents()
    assert [c for c in calls if c] == [["홍길동_대중교통 증빙.png"]] and public.item(0, 2).text() == "39,900"
