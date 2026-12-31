"""글자가 없는 출장신청서(그림 · 스캔본) — 담당자 2026-12-21 ~ 22 '국내 출장신청서 (2건).pdf' 를 한 칸도 못 읽어(기록 '찾은 칸: 없음' 뿐)
출장기간이 오늘 날짜로 들어갔다. 이제 ① 못 읽은 까닭(쪽 수 · 그림 · 오류)을 기록에 남기고 ② pypdf 가 한 쪽에서 실패해도 다른 쪽은 읽고,
QtPdf 로 한 번 더 읽고 ③ 그래도 글자가 없으면 AI(Claude Code)로 읽어 ② 를 채우고 ④ 기간을 끝내 모르면 폴더 이름의 날짜로 넣는다."""

from datetime import date
from pathlib import Path

import pytest

from claim_downloader.travel import ai_read, application


@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        pytest.skip(str(exc))
    return QApplication.instance() or QApplication([])


def _scan_pdf(path: Path, pages: int = 2) -> Path:
    """글자 없이 그림만 든 PDF — 스캔한 신청서를 흉내 낸다."""
    from PySide6.QtGui import QColor, QImage, QPainter, QPdfWriter
    writer = QPdfWriter(str(path))
    painter = QPainter(writer)
    image = QImage(400, 560, QImage.Format_RGB32)
    image.fill(QColor("#dddddd"))
    for i in range(pages):
        if i:
            writer.newPage()
        painter.drawImage(0, 0, image)
    painter.end()
    return path


def _image(path: Path) -> Path:
    from PySide6.QtGui import QColor, QImage
    image = QImage(200, 260, QImage.Format_RGB32)
    image.fill(QColor("#cccccc"))
    image.save(str(path))
    return path


AI_DATA = {"trips": [{"travelers": ["홍길동", "결재"], "start": "2026-12-16", "end": "2026-12-15",
                      "places": ["가나다센터 (원주)"], "purpose": "업무 협의", "origin": ""}]}


# ── 읽기 · 까닭 ───────────────────────────────────────────────────────────
def test_image_only_pdf_says_why(qapp, tmp_path):
    pdf = _scan_pdf(tmp_path / "국내 출장신청서 (2건).pdf")
    text, why = application.read_pdf(pdf)
    assert text == ""
    assert "글자가 없는 PDF" in why and "쪽 2" in why and "그림" in why


def test_broken_pdf_names_the_error(tmp_path):
    pdf = tmp_path / "국내 출장신청서.pdf"
    pdf.write_bytes(b"not a pdf at all")
    text, why = application.read_pdf(pdf)
    assert text == "" and "열지 못함" in why


def test_one_bad_page_does_not_lose_the_others(monkeypatch, tmp_path):
    import pypdf

    class Page(dict):
        def __init__(self, text):
            super().__init__()
            self.text = text

        def extract_text(self):
            if self.text is None:
                raise KeyError("/Font")
            return self.text

    class Reader:
        def __init__(self, *a, **k):
            self.pages = [Page(None), Page("출장자: 홍길동\n출장기간: 2026. 12. 15. ~ 12. 16.\n출장지: 원주")]

    monkeypatch.setattr(pypdf, "PdfReader", Reader)
    texts, why, count, _images = application._pypdf_pages(tmp_path / "a.pdf", 6)
    assert count == 2 and "홍길동" in texts[1] and "1쪽 KeyError" in why
    text, why = application.read_pdf(tmp_path / "a.pdf")
    assert "홍길동" in text and why == ""


def test_scanned_application_wants_ai_and_uses_its_cached_result(qapp, tmp_path, isolated_home):
    pdf = _scan_pdf(tmp_path / "국내 출장신청서 (2건).pdf")
    app = application.read(pdf)
    assert app.wants_ai and "그림" in app.unread and not app.trips
    ai_read.remember_application(pdf, ai_read.clean_application(AI_DATA))
    app = application.read(pdf)
    assert app.by_ai and not app.wants_ai
    assert app.travelers == ["홍길동"]                                 # 결재 칸 낱말은 이름이 아님
    assert (app.start, app.end) == (date(2026, 12, 15), date(2026, 12, 16))   # 앞뒤가 바뀐 것은 바로잡음
    assert app.places and "가나다센터" in app.places[0]
    assert {"출장자", "출장기간", "출장지", "목적"} <= set(app.found)
    assert any("AI(Claude Code)로 읽었습니다" in n for n in app.notes)
    merged = application.select(application.merge([app]), tmp_path)
    assert merged.by_ai and "AI 로 읽음" in application.log_line(merged, [pdf])
    # 파일을 고치면(서명이 바뀌면) 캐시를 쓰지 않는다
    _scan_pdf(pdf, pages=3)
    assert application.read(pdf).wants_ai


def test_ai_application_with_two_trips_goes_through_select(tmp_path):
    data = ai_read.clean_application({"trips": [
        {"travelers": ["홍길동"], "start": "2026-12-10", "end": "2026-12-10", "places": ["원주"]},
        {"travelers": ["김철수"], "start": "2026-12-15", "end": "2026-12-16", "places": ["서울"]}]})
    folder = tmp_path / "출장비 지급(26.12.15-16. 서울)"
    app = application.from_ai(folder / "국내 출장신청서 (2건).pdf", data)
    assert len(app.trips) == 2
    chosen = application.select(application.merge([app]), folder)
    assert chosen.start == date(2026, 12, 15) and chosen.travelers == ["김철수"]


def test_clean_application_keeps_shape_only():
    out = ai_read.clean_application({"trips": [{"travelers": "홍길동", "start": "12/15", "places": "원주", "purpose": 3}, "x"]})
    assert out["trips"][0]["places"] == ["원주"] and out["trips"][0]["purpose"] == "3"
    assert ai_read.clean_application("x") == {"trips": []}
    text = ai_read.application_found_text(ai_read.clean_application(AI_DATA))
    assert "홍길동" not in text and "출장 1건" in text and "출장자 2명" in text


# ── 폴더 이름의 날짜 ─────────────────────────────────────────────────────
def test_folder_period():
    today = date(2026, 12, 22)
    assert application.folder_period(Path("x/출장비 지급(26.12.15-16. 원주)"), today)[:2] == (date(2026, 12, 15), date(2026, 12, 16))
    assert application.folder_period(Path("x/1215 원주"), today)[:2] == (date(2026, 12, 15), date(2026, 12, 15))
    assert application.folder_period(Path("출장비 지급(26.12.11. 판교)/증빙"), today)[:2] == (date(2026, 12, 11), date(2026, 12, 11))
    assert application.folder_period(Path("x/출장비 지급(원주)"), today) is None
    # 해가 없는 날짜가 넉 달 넘게 뒤면 지난해
    assert application.folder_period(Path("x/1215 원주"), date(2027, 1, 5))[0] == date(2026, 12, 15)


# ── 화면 ─────────────────────────────────────────────────────────────
class _Browser:
    def __init__(self):
        from PySide6.QtCore import QObject, Signal

        class _Sig(QObject):
            routes_found = Signal(object)
        self._sig = _Sig()
        self.routes_found = self._sig.routes_found

    def find_routes(self, *a, **k):
        pass

    def open_site(self, site):
        pass


class _AiWorker:
    def __init__(self):
        self.apps, self.files = [], []

    def run(self, files):
        self.files.append(files)

    def run_application(self, paths):
        self.apps.append(paths)


def _page(monkeypatch, available=True):
    from claim_downloader.ui.pages import travel as travel_page
    page = travel_page.TravelPage(worker=_Browser())
    worker = _AiWorker()
    monkeypatch.setattr(page, "_ensure_ai_worker", lambda: worker)
    monkeypatch.setattr(ai_read, "available", lambda: available)
    return page, worker


def test_page_reads_a_scanned_application_with_ai(qapp, tmp_path, isolated_home, monkeypatch):
    folder = tmp_path / "출장비 지급(판교)"
    folder.mkdir()
    pdf = _scan_pdf(folder / "국내 출장신청서 (2건).pdf")
    _image(folder / "홍길동_체류증빙.png")
    page, worker = _page(monkeypatch)
    page.load_folder(str(folder))
    qapp.processEvents()
    assert worker.apps == [[str(pdf)]] and page._app_ai_state == "reading"
    text = page.review_label.text()
    assert "AI(Claude Code)가 신청서를 직접 보고 읽는 중" in text and "직접 적어 주세요" not in text and "글자를 읽지 못했습니다" in text
    assert "오늘 날짜로 넣었습니다" not in text                       # 다 읽으면 신청서의 기간으로 바뀐다
    # 다 읽음 — ② 를 고치지 않았으면 묻지 않고 신청서 값으로 다시 채운다
    data = ai_read.clean_application(AI_DATA)
    ai_read.remember_application(pdf, data)
    page._on_app_ai_done(str(pdf), data)
    page._on_app_ai_finished("")
    qapp.processEvents()
    assert page.start_edit.date().toPython() == date(2026, 12, 15) and page.end_edit.date().toPython() == date(2026, 12, 16)
    assert "홍길동" in page.name_edit.text() and "가나다센터" in page.dest_edit.text()
    assert "AI(Claude Code)로 읽었습니다" in page.review_label.text()
    assert len(worker.apps) == 1                                        # 다시 읽을 때는 캐시 — 다시 맡기지 않는다


def test_page_asks_before_overwriting_edits(qapp, tmp_path, isolated_home, monkeypatch):
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QMessageBox

    folder = tmp_path / "출장비 지급(판교)"
    folder.mkdir()
    pdf = _scan_pdf(folder / "국내 출장신청서.pdf")
    page, worker = _page(monkeypatch)
    page.load_folder(str(folder))
    qapp.processEvents()
    assert page._app_ai_state == "reading"
    page.start_edit.setDate(QDate(2026, 12, 1))                        # 사람이 그동안 고침
    asked = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: asked.append(a) or QMessageBox.No)
    data = ai_read.clean_application(AI_DATA)
    ai_read.remember_application(pdf, data)
    page._on_app_ai_done(str(pdf), data)
    page._on_app_ai_finished("")
    assert asked and page._app_ai_state == "declined"
    assert page.start_edit.date().toPython() == date(2026, 12, 1)
    assert "[처음부터 다시 읽기]" in page.review_label.text()


def test_page_without_claude_uses_the_folder_date(qapp, tmp_path, isolated_home, monkeypatch):
    folder = tmp_path / "출장비 지급(26.12.15-16. 원주)"
    folder.mkdir()
    _scan_pdf(folder / "국내 출장신청서.pdf")
    page, worker = _page(monkeypatch, available=False)
    page.load_folder(str(folder))
    qapp.processEvents()
    assert not worker.apps and page._app_ai_state == "none"
    assert (page.start_edit.date().toPython(), page.end_edit.date().toPython()) == (date(2026, 12, 15), date(2026, 12, 16))
    text = page.review_label.text()
    assert "폴더 이름" in text and "Claude Code 가 없어" in text


def test_login_lost_reads_again_after_login(qapp, tmp_path, isolated_home, monkeypatch):
    from claim_downloader import ai
    from claim_downloader.ui import ai_status

    folder = tmp_path / "출장비 지급(판교)"
    folder.mkdir()
    _scan_pdf(folder / "국내 출장신청서.pdf")
    page, worker = _page(monkeypatch)
    monkeypatch.setattr(ai_status.instance(), "mark", lambda *a, **k: None)
    page.load_folder(str(folder))
    qapp.processEvents()
    page._on_app_ai_finished("login")
    assert page._app_ai_state == "login" and "로그인" in page.review_label.text()

    class _State:
        state = ai.OK
    monkeypatch.setattr(ai_status.instance(), "for_use", lambda *a, **k: _State())
    page._on_ai_status()
    assert len(worker.apps) == 2 and page._app_ai_state == "reading"
