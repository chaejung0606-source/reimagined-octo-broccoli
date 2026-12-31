"""출장기간 — 끝 날짜를 다음 해로 넘기는 것은 해를 넘긴 짧은 출장일 때만(담당자 2026-12-22 그림: 출장기간이 2026-12-15 ~ 2027-12-11).

신청서 글의 끝 날짜에 해가 없고 시작보다 앞이면 앱이 늘 다음 해로 넘겨 362일짜리 출장이 됐다. 이제 넘긴 기간이 PERIOD_MAX_DAYS 안일 때만
('12. 30. ~ 1. 2.') 다음 해로 보고, 아니면 앞뒤를 바꿔 넣고 확인할 것에 알린다. ② 기간 옆에는 며칠인지 보이고, 너무 길면 주황 글로 알린다."""

from datetime import date, timedelta
from pathlib import Path

import pytest

from claim_downloader.travel import application, model


def test_backward_end_is_not_pushed_to_next_year():
    assert application.parse_period("2026. 12. 15.(화) ~ 12. 11.(금)") == (date(2026, 12, 15), date(2026, 12, 11))
    assert application.parse_period("12. 15. ~ 12. 11.", 2026) == (date(2026, 12, 15), date(2026, 12, 11))
    # 해를 넘긴 짧은 출장은 그대로 다음 해
    assert application.parse_period("2026. 12. 30. ~ 1. 2.") == (date(2026, 12, 30), date(2027, 1, 2))
    assert application.parse_period("12. 30. ~ 1. 2.", 2026) == (date(2026, 12, 30), date(2027, 1, 2))
    assert application.parse_period("2026.11.30 ~ 12.2") == (date(2026, 11, 30), date(2026, 12, 2))


def test_application_swaps_a_backward_period_and_says_so():
    app = application._parse_lines(["출장자: 홍길동", "출장기간: 2026. 12. 15.(화) ~ 12. 11.(금)", "출장지: 원주"])
    assert (app.start, app.end) == (date(2026, 12, 11), date(2026, 12, 15))
    assert any("앞뒤를 바꿔" in n and "2026-12-11 ~ 2026-12-15" in n for n in app.notes)


def test_application_flags_a_long_written_period():
    app = application._parse_lines(["출장자: 홍길동", "출장기간: 2026. 12. 15. ~ 2027. 12. 11.", "출장지: 원주"])
    assert app.start == date(2026, 12, 15)
    assert any("362일" in n and "고치세요" in n for n in app.notes)


def test_row_trip_with_backward_dates_is_swapped():
    trips = application._row_trips(["2026. 12. 15.(화) ~ 12. 11.(금) 원주"], [])
    assert trips and (trips[0].start, trips[0].end) == (date(2026, 12, 11), date(2026, 12, 15))


def test_review_flags_a_very_long_trip():
    trip = model.Trip(name="홍길동", start=date(2026, 12, 15), end=date(2027, 12, 11))
    assert any("362일" in line and "② 출장기간" in line for line in model.review(trip))
    short = model.Trip(name="홍길동", start=date(2026, 12, 15), end=date(2026, 12, 17))
    assert not any("날짜(해)" in line for line in model.review(short))


# ── 화면 ─────────────────────────────────────────────────────────────
@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        pytest.skip(str(exc))
    return QApplication.instance() or QApplication([])


def _image(path: Path) -> Path:
    from PySide6.QtGui import QColor, QImage
    image = QImage(200, 260, QImage.Format_RGB32)
    image.fill(QColor("#cccccc"))
    image.save(str(path))
    return path


class _Worker:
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


def test_days_beside_the_period_and_unknown_period_is_today(qapp, tmp_path, isolated_home):
    from PySide6.QtCore import QDate

    from claim_downloader.ui.pages import travel as travel_page
    page = travel_page.TravelPage(worker=_Worker())
    page.start_edit.setDate(QDate(2026, 12, 15))
    page.end_edit.setDate(QDate(2026, 12, 17))
    assert page.days_label.text() == "3일(2박)" and not page.days_label.styleSheet()
    page.end_edit.setDate(QDate(2027, 12, 11))
    assert "362일" in page.days_label.text() and "확인" in page.days_label.text() and page.days_label.styleSheet()
    # 신청서가 없는 폴더 — 앞 폴더의 기간(칸에 남은 2026-12-15 ~ 2027-12-11)이 아니라 오늘
    folder = tmp_path / "출장비 지급(원주)"
    folder.mkdir()
    _image(folder / "홍길동_체류증빙.png")
    page.load_folder(str(folder))
    today = date.today()
    assert page.start_edit.date().toPython() == today and page.end_edit.date().toPython() == today
    assert page.days_label.text() == "1일"
    assert (page.end_edit.date().toPython() - page.start_edit.date().toPython()) < timedelta(days=1)
