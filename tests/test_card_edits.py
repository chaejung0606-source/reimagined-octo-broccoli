"""카드청구 — 미리 보기에서 고친 값(claims/card_edits · ui/card_edit, 담당자 2026-12-14 "미리보기에서 틀린내용이 있으면 수정할 수 있게")."""
import datetime as dt
import os
import time

import pytest

from claim_downloader.claims import card, card_edits, card_erp

from test_card_ai import make_item_folder, touch


def test_values_are_cleaned_and_kept_per_payment_folder(tmp_path):
    folder = str(tmp_path / "261111_(17)_가나팀")
    saved = card_edits.save(folder, {"amount": "150,000원", "used": "20261111", "start": "17시 30분", "end": "1900",
                                     "place": " 한빛관 201호 ", "content": "가. 진행 상황\n나. 다음 일정", "attendees": "홍길동 · 컴퓨터공학과 · 202400001\n가나 , 사업단",
                                     "snack": True, "merchant": "", "req_div": "(17)"})
    assert saved["amount"] == 150000 and saved["used"] == "2026-11-11" and (saved["start"], saved["end"]) == ("17:30", "19:00")
    assert saved["attendees"] == [["홍길동", "컴퓨터공학과", "202400001"], ["가나", "사업단", ""]] and "merchant" not in saved
    assert card_edits.load(folder + os.sep)["place"] == "한빛관 201호"          # 같은 폴더(끝 빗금 무시)
    assert card_edits.forget(folder) and card_edits.load(folder) == {} and not card_edits.forget(folder)
    assert card_edits.parse_day("11-11") == dt.date(dt.date.today().year, 11, 11) and card_edits.parse_day("26.11.11") == dt.date(2026, 11, 11)
    assert card_edits.parse_time("25:00") == "" and card_edits.parse_day("2026-13-40") is None


def test_edits_win_over_what_the_folder_says_and_survive_a_reread(tmp_path):
    claim, folder = make_item_folder(tmp_path)
    job = card.load_job(str(claim), read_text=lambda p, pages=3: "")
    item = job.items[0]
    assert item.amount is None and any("금액" in n or "영수증" in n for n in item.notes + item.blocking())
    card_edits.save(item.folder, {"amount": 150000, "start": "17:30", "place": "한빛관 201호", "agenda": "2차 회의",
                                  "content": "역할을 나누고 다음 일정을 정하였음. 시제품 설계안을 함께 검토하였음.",
                                  "attendees": [["홍길동", "컴퓨터공학과", "202400001"]], "snack": False})
    job = card.load_job(str(claim), read_text=lambda p, pages=3: "")
    item = job.items[0]
    assert (item.amount, item.amount_from) == (150000, card_edits.FROM_TEXT) and not item.blocking()
    m = item.meeting
    assert (m.start, m.end, m.place, m.agenda) == ("17:30", "18:30", "한빛관 201호", "2차 회의") and m.end_guessed
    assert m.attendees == [("컴퓨터공학과", "홍길동")] and m.numbers == {"홍길동": "202400001"}
    assert m.sources["place"] == card_edits.SOURCE and card.SOURCE_TEXT[card_edits.SOURCE] == "미리 보기에서 고침"
    assert not item.snack and item.snack_from == card_edits.FROM_TEXT
    assert any("미리 보기에서 고친 값" in line for line in item.read_log)
    # 미리 보기 계획에도 고친 값이 들어가고 출처가 보인다
    plan = card_erp.plan_item(item, 0, [])
    place = next(e for e in plan.entries if e.label == "장소")
    assert place.value == "한빛관 201호" and "미리 보기에서 고침" in place.source
    # 고친 값이 있으면 금액 · 회의 내용을 AI 로 다시 읽지 않는다
    from claim_downloader.claims import card_ai
    assert "금액" not in card_ai.needs(item)


def test_edit_dialog_keeps_only_what_changed(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from claim_downloader.ui.card_edit import CardEditDialog

    item = card.CardItem(folder=str(tmp_path / "261111_(17)_가나"), name="261111_(17)_가나", code="03", used=dt.date(2026, 11, 11),
                         amount=30000, amount_from="회의록", req_div="17", title="가나",
                         meeting=card.Minutes(start="17:00", end="18:00", place="한빛관", attendees=[("사업단", "홍길동")]))
    dialog = CardEditDialog(None, item)
    assert dialog.meeting_box.isVisibleTo(dialog)
    dialog.amount.setText("150,000")
    dialog._save()
    assert dialog.values == {"amount": 150000}                     # 바꾸지 않은 칸은 남기지 않는다
    dialog = CardEditDialog(None, item)
    dialog.start.setText("17시")
    dialog.used.setText("2026-99-99")
    dialog._save()
    assert dialog.error.isVisibleTo(dialog) and "사용일" in dialog.error.text() and not dialog.result()
    dialog.used.setText("")
    dialog.people.setPlainText("홍길동 · 사업단\n가나 · 컴퓨터공학과 · 202400002")
    dialog._save()
    assert dialog.values["start"] == "17시" and dialog.values["attendees"][1] == ["가나", "컴퓨터공학과", "202400002"]
    assert "used" not in dialog.values
    # 회의비가 아니면 회의록 칸은 감춘다
    dialog.div.setCurrentIndex(list(dict.fromkeys(card.REQ_DIV_NAMES)).index("90"))
    assert not dialog.meeting_box.isVisibleTo(dialog)


def test_report_dialog_edits_the_chosen_row(monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from claim_downloader.ui.report_dialog import ReportDialog, ReportRow

    rows = [ReportRow("넣을 것", "info", ["11-11", "30,000"], html="<p>옛 값</p>", key=0),
            ReportRow("넣을 것", "info", ["11-12", "10,000"], html="<p>둘째</p>", key=1)]
    asked = []

    def edit(r):
        asked.append(r)
        return ReportRow("넣을 것", "info", ["11-11", "150,000"], html="<p>고친 값</p>", key=0)
    dialog = ReportDialog(None, title="미리 보기", heading="x", columns=[("상태", 80), ("사용일", 60), ("금액", None)], rows=rows,
                          side_detail=True, on_edit=edit, edit_text="이 결제 건 고치기")
    dialog.table.selectRow(0)
    dialog.edit_button.click()
    assert asked == [0] and dialog.table.item(0, 2).text() == "150,000" and "고친 값" in dialog.detail.toHtml()
    dialog.table.cellDoubleClicked.emit(1, 0)
    assert asked == [0, 1]


def test_claim_page_edit_rereads_that_payment_and_updates_the_preview_row(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from claim_downloader.claims import card_ai, kinds
    from claim_downloader.ui import card_edit
    from claim_downloader.ui.pages import claim as claim_page
    from claim_downloader.ui.worker import SessionWorker

    claim, folder = make_item_folder(tmp_path)
    touch(claim / "261020_(17)_라마바" / "영수증.jpg")
    monkeypatch.setattr(card_ai, "read", lambda path, files, model=None: (_ for _ in ()).throw(card_ai.ReadError("로그인", kind="login")))
    page = claim_page.ClaimPage(worker=SessionWorker())
    page._choose_kind(kinds.CARD)
    assert page.add_folder(str(claim), kinds.CARD)
    page.table.selectRow(0)
    for _ in range(200):
        app.processEvents()
        if not page._ai_reading:
            break
        time.sleep(0.02)
    job = page._cards[0]
    sheet = job.sheets[0]
    index = next(i for i, it in enumerate(sheet.items) if it.folder == str(folder))
    seen = {}

    def fake_edit(parent, item):
        seen["item"] = item
        card_edits.save(item.folder, {"amount": 150000})
        return True
    monkeypatch.setattr(card_edit, "edit_item", fake_edit)
    captured = {}

    def fake_show(*_a, **k):
        captured.update(k)
        return False
    monkeypatch.setattr(claim_page, "show_report", fake_show)
    page._preview_card(0)
    editor, rows = captured["on_edit"], captured["rows"]
    r = next(n for n, row in enumerate(rows) if row.key == index)
    fresh = editor(r)
    assert fresh is not None and "150,000" in fresh.cells and rows[r] is fresh
    assert sheet.items[index].amount == 150000 and seen["item"].folder == str(folder)
    assert "결제 건 고침" in page.log_view.toPlainText()
    # 이미 ERP 에 넣은 결제 건은 고치지 않는다
    sheet.items[index].status = "saved"
    monkeypatch.setattr(claim_page.QMessageBox, "information", lambda *a, **k: None)
    assert page._edit_card_item(0, job, sheet, index) is None
    page.shutdown()
