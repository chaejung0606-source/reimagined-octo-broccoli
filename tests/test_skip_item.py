"""노란 띠의 [이 건 넘기기] — 담당자 2026-12-16 "일반청구 기능에서 여러건의 청구를 입력하다 그냥 다음 건 먼저 입력할 수 있게 넘기는 기능 추가해주세요".
카드청구는 결제 건, 명단 청구(장학금 · 혁신인재지원금)는 사람 단위로 넘긴다. 사람 이름은 가짜."""
from __future__ import annotations

import datetime as dt
import threading

import pytest

from claim_downloader.claims import card, card_erp, scholarship as sch, skip

D = dt.date


def test_offer_shows_the_choice_only_when_safe():
    seen: list[str] = []
    ask = skip.offering(lambda m: seen.append(m) or True, lambda: True)
    assert ask("결제 건을 고른 뒤 [계속].") and skip.SKIP_CHOICE in seen[-1]
    skip.offering(lambda m: seen.append(m) or True, lambda: False)("첨부를 마친 뒤 [계속].")
    assert skip.SKIP_CHOICE not in seen[-1]

    def broken():
        raise RuntimeError("창이 닫힘")
    skip.offering(lambda m: seen.append(m) or True, broken)("저장 전 검사")
    assert skip.SKIP_CHOICE not in seen[-1]                       # 화면을 못 읽으면 넘기지 않는다
    assert not issubclass(skip.SkipItem, Exception)               # 단계 안의 `except Exception` 에 삼켜지지 않게


def test_worker_raises_skip_only_for_a_message_that_offered_it():
    pytest.importorskip("PySide6")
    from claim_downloader.ui.worker import SessionWorker

    class Fake:
        def __init__(self, press_skip: bool):
            self._stop, self._resume = threading.Event(), threading.Event()
            self._resume_ok, self._resume_skip, self._waiting_relogin = False, False, False
            self.press_skip = press_skip
            self.scholarship_ask = type("S", (), {"emit": staticmethod(lambda _m: None)})()

        def _wait_resume(self):
            if self.press_skip:
                SessionWorker.answer_skip(self)
            else:
                SessionWorker.answer_relogin(self, True)

    with pytest.raises(skip.SkipItem):
        SessionWorker._ask_person(Fake(True), "결제 건을 고르세요." + skip.SKIP_NOTE)
    assert SessionWorker._ask_person(Fake(True), "넘기기를 보이지 않은 물음") is True     # 단추가 없던 물음 — [계속] 으로
    assert SessionWorker._ask_person(Fake(False), "결제 건을 고르세요." + skip.SKIP_NOTE) is True


class _Frame:
    """첨부문서 목록 · 붙은 증빙 · 국적만 흉내."""
    def __init__(self, files: int = 0, link: str = "", nation: str = "KR"):
        self.files, self.link, self.nation = files, link, nation

    def evaluate(self, js, arg=None):
        if js == card_erp.LINK_TEXT_JS:
            return self.link
        if "const out = {};" in js:                         # read_state
            out = {}
            for key in arg:
                if key == "fileList":
                    out[key] = {"tag": "select", "value": "", "options": [f"파일{i}" for i in range(self.files)]}
                else:
                    out[key] = {"tag": "input", "value": self.nation if key == "NATION_CD" else ""}
            return out
        return None


def _sheet() -> card.CardSheet:
    sheet = card.CardSheet("03", D(2026, 11, 9), D(2026, 12, 8))
    sheet.items = [card.CardItem(folder=f"f{i}", name=f"12{i:02d}_(90)_건{i}", code="03", title=f"건{i}", used=D(2026, 12, i + 1),
                                 amount=10000 * (i + 1), req_div="90") for i in range(3)]
    return sheet


def _patch_card(monkeypatch, frame, item_run):
    monkeypatch.setattr(card_erp, "sheet_owner", lambda *_a: (True, "새 카드청구 화면"))
    monkeypatch.setattr(card_erp, "search", lambda *_a: (True, ""))
    monkeypatch.setattr(card_erp, "read_payments", lambda *_a: [])
    monkeypatch.setattr(card, "assign", lambda items, _p: [(None, "목록 없음")] * len(items))
    monkeypatch.setattr(card_erp, "_run_item", item_run)
    monkeypatch.setattr(card_erp, "save_draft", lambda *a, **k: None)


def test_card_skip_moves_on_to_the_next_payment_and_leaves_it_for_later(monkeypatch):
    frame = _Frame()
    asked: list[str] = []

    def item_run(page, frm, job, sheet, item, index, planned, summary, log, ask, wait, live, result, members, watch):
        if index == 0:
            ask(f"{item.name}: 결제 건을 앱이 고르지 못했습니다 — 라디오를 고른 뒤 [계속].")
            raise AssertionError("넘겼으면 여기까지 오지 않는다")
        return True, ""

    def person(message: str) -> bool:
        asked.append(message)
        if skip.SKIP_CHOICE in message:
            raise skip.SkipItem()                           # 사람이 [이 건 넘기기]
        return True

    _patch_card(monkeypatch, frame, item_run)
    sheet = _sheet()
    job = type("Job", (), {"start": sheet.start, "end": sheet.end, "items": sheet.items, "sheets": [sheet]})()
    logs: list[str] = []
    report = card_erp._run(None, frame, job, sheet, "03_[교육연구프로그램개발운영비] 카드 결제 건", logs.append, person, lambda _s: None,
                           [], lambda: False, None, [], None)
    assert [r.status for r in report.results] == ["skipped", "saved", "saved"] and not report.stopped
    assert report.results[0].note == skip.SKIPPED_NOTE and sheet.items[0].status == "skipped"
    assert skip.SKIP_CHOICE in asked[0] and any("넘기고 다음 결제 건부터" in line for line in logs)


def test_card_skip_refused_when_the_line_already_has_files(monkeypatch):
    frame = _Frame(files=0)
    asked: list[str] = []

    def item_run(page, frm, job, sheet, item, index, planned, summary, log, ask, wait, live, result, members, watch):
        ask(f"{item.name}: 결제 건을 고르세요.")            # 이때는 깨끗하다 — 넘기기를 보인다
        return True, ""

    def person(message: str) -> bool:
        asked.append(message)
        if skip.SKIP_CHOICE in message:
            frame.files = 2                                 # 띠가 떠 있는 동안 사람이 첨부를 올린 뒤 [이 건 넘기기]
            raise skip.SkipItem()
        return True

    _patch_card(monkeypatch, frame, item_run)
    sheet = _sheet()
    job = type("Job", (), {"start": sheet.start, "end": sheet.end, "items": sheet.items, "sheets": [sheet]})()
    report = card_erp._run(None, frame, job, sheet, "03_x", print, person, lambda _s: None, [], lambda: False, None, [], None)
    assert [r.status for r in report.results] == ["stopped"] and report.stopped
    assert "첨부(또는 증빙)가 이미 들어가" in report.results[0].note and sheet.items[0].status == "stopped"
    # 첨부가 이미 있는 화면에서는 처음부터 넘기기를 보이지 않는다
    seen: list[str] = []
    card_erp._run(None, _Frame(files=1), job, _sheet(), "03_x", print, lambda m: seen.append(m) or True, lambda _s: None, [],
                  lambda: False, None, [], None)
    assert seen and all(skip.SKIP_CHOICE not in m for m in seen)


def test_scholarship_skip_moves_on_to_the_next_person(monkeypatch):
    frame = _Frame()
    people = [type("P", (), {"name": n})() for n in ("가나다", "라마바", "사아자")]

    class Job:
        spec = type("Spec", (), {"name": "장학금"})()
        main_summary = "02_x"

        def __init__(self):
            self.people = people

        def chosen(self):
            return [0, 1, 2]

        def summary_lines(self):
            return []

    def person_run(page, frm, job, index, log, ask, wait, live, result, auto_pick, first=False):
        if index == 1:
            ask("소득자를 찾지 못했습니다 — ERP 에서 고른 뒤 [계속].")
        return True, ""

    asked: list[str] = []

    def person(message: str) -> bool:
        asked.append(message)
        if skip.SKIP_CHOICE in message:
            raise skip.SkipItem()
        return True

    monkeypatch.setattr(sch, "_ensure_own_sheet", lambda page, frame, job, ask, wait, log, open_sheet=None: (True, frame, "새 청구서"))
    monkeypatch.setattr(sch, "_run_person", person_run)
    monkeypatch.setattr(sch, "new_result", lambda job, index: sch.PersonResult(index=index, name=people[index].name))
    checked: list[bool] = []
    monkeypatch.setattr(sch, "check_sheet", lambda frame, job, log, wait=None, partial=False: checked.append(partial))
    report = sch.run(None, frame, Job(), print, person, lambda _s: None, dry_run=False)
    assert [r.status for r in report.results] == ["saved", "skipped", "saved"] and not report.stopped
    assert report.skipped == 1 and "넘김 1명" in report.lines()[0] and skip.SKIP_CHOICE in asked[0]
    assert checked == [True]                                # 넘긴 사람은 '빠진 사람' 으로 알리지 않는다
    # 국적을 바꾼(외국인) 사람은 넘기지 않는다 — 다음 사람이 내국인이면 앱이 국적을 되돌리지 않는다
    assert not sch._clean_person(_Frame(nation="UZ")) and sch._clean_person(_Frame())


def test_claim_page_shows_the_skip_button_only_when_offered(monkeypatch):
    pytest.importorskip("PySide6")
    from test_log_button import _close, _qt_app
    app = _qt_app()
    from claim_downloader.ui.pages import claim as claim_page
    from claim_downloader.ui.worker import SessionWorker

    worker = SessionWorker()
    page = claim_page.ClaimPage(worker=worker)
    pressed: list[str] = []
    monkeypatch.setattr(worker, "answer_skip", lambda: pressed.append("skip"))
    monkeypatch.setattr(worker, "answer_relogin", lambda ok: pressed.append(str(ok)))
    try:
        page._on_sch_ask("결제 건을 앱이 고르지 못했습니다." + skip.SKIP_NOTE)
        assert page.ask_banner.isVisibleTo(page) and page.skip_button.isVisibleTo(page)
        page.skip_button.click()
        assert pressed == ["skip"] and not page.ask_banner.isVisibleTo(page) and not page.skip_button.isVisibleTo(page)
        page._on_sch_ask("첨부를 마치지 못했습니다 — 마저 올린 뒤 [계속].")
        assert page.ask_banner.isVisibleTo(page) and not page.skip_button.isVisibleTo(page)
        page.continue_button.click()
        assert pressed == ["skip", "True"]
    finally:
        _close(page)
        app.processEvents()
