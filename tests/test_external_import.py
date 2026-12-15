"""외부참석자 명단을 앱에서 더하기(minutes/externals.py · ui/external_pick.py) — 담당자 2026-12-15 '외부참석자 지정' 창이 빈 그림 ·
"명단이 보이게 설정": 구글 시트 '외부참석자' 탭이 비었고 시트 스크립트도 옛 판이라 앱이 명단을 읽지 못했다.
엑셀(이름 · 소속)을 불러오거나 지정 창에 적은 사람은 이 PC 의 명단에 바로 들어가 창에 보이고, 시트에는 externals_add 로 더한다.

이름 · 소속은 모두 가짜다. 구글은 부르지 않는다(가짜 opener · node 로 돌리는 스크립트).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from claim_downloader import parking_sheet
from claim_downloader.minutes import externals

openpyxl = pytest.importorskip("openpyxl")


def _book(path: Path, sheets: dict[str, list[list]]) -> Path:
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append(row)
    wb.save(path)
    return path


# 담당자가 보낸 「회의비 외부참석자 명단.xlsx」 모양 — 연번 · 이름 · 소속 · 참석 횟수, 회의별 시트가 하나 더(그 시트에도 이름 · 소속 칸)
MEETINGS = [["회의일", "회의명", "참석자 이름", "소속"], ["2026-03-02", "운영회의", "내부일", "강원대학교"], ["2026-03-02", "운영회의", "가나다", "(주)가상랩"]]
LIST = [["연번", "이름", "소속", "참석 횟수"], [1, "가나다", "(주)가상랩", 3], [2, "라마바", "가상대학교", 1], [3, "사아자", "", 2],
        [4, "차카타", "컴퓨터공학과", 1], [5, " 가나다 ", "(주)가상랩", 1], [None, None, None, None], ["합계", None, None, 8]]


def test_read_file_finds_the_list_sheet_by_headers(tmp_path):
    path = _book(tmp_path / "명단.xlsx", {"회의별": MEETINGS, "외부참석자 명단": LIST})
    read = externals.read_file(path)
    assert read.sheet == "외부참석자 명단" and not read.note
    assert [(p.name, p.org) for p in read.people] == [("가나다", "(주)가상랩"), ("라마바", "가상대학교")]
    assert read.skipped == 2                          # 소속이 빈 사람 · 학교 안(학과) — 외부참석자가 아니다


def test_read_file_paste_ready_layout_and_title_rows(tmp_path):
    rows = [["외부참석자 명단(2026)"], [], ["소속", "성명"], ["가상연구소", "파하가"], ["주식회사 가상", "다라마"]]
    read = externals.read_file(_book(tmp_path / "붙여넣기.xlsx", {"Sheet1": rows}))
    assert [(p.name, p.org) for p in read.people] == [("파하가", "가상연구소"), ("다라마", "주식회사 가상")]


def test_read_file_csv_in_cp949_and_bad_files(tmp_path):
    csv = tmp_path / "명단.csv"
    csv.write_bytes("이름,소속\n가나다,가상랩\n".encode("cp949"))
    assert [(p.name, p.org) for p in externals.read_file(csv).people] == [("가나다", "가상랩")]
    nohead = _book(tmp_path / "머리글없음.xlsx", {"Sheet1": [["가나다", "가상랩"]]})
    assert "머리글" in externals.read_file(nohead).note and not externals.read_file(nohead).people
    broken = tmp_path / "깨짐.xlsx"
    broken.write_bytes(b"not a zip")
    assert externals.read_file(broken).note.startswith("파일을 읽지 못했습니다")


def test_added_people_stay_until_the_sheet_has_them(isolated_home):
    externals.remember([["가나다", "가상랩"]])
    assert externals.add([externals.Person("가나다", "가상랩"), externals.Person("라마바", "가상대학교"),
                          externals.Person("라마바", "가상대학교")]) == 1
    pool = externals.load()
    assert [p.name for p in pool.people] == ["가나다", "라마바"] and [p.name for p in pool.added] == ["라마바"]
    pool = externals.remember([["가나다", "가상랩"]])          # 시트에 아직 없다 — 이 PC 의 명단에는 남는다
    assert [p.name for p in pool.people] == ["가나다", "라마바"] and len(pool.added) == 1
    pool = externals.remember([["가나다", "가상랩"], ["라마바", "가상대학교"]])    # 시트에 적혔다
    assert [p.name for p in pool.people] == ["가나다", "라마바"] and pool.added == []


def test_add_externals_call_and_old_script(isolated_home):
    config = parking_sheet.Config(url="https://script.google.com/macros/s/x/exec", token="tok")
    seen: list = []

    class _Answer:
        def __init__(self, data):
            self._body = json.dumps(data, ensure_ascii=False).encode("utf-8")

        def read(self):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def opener(answer):
        def call(request, timeout=0):
            seen.append(json.loads(request.data.decode("utf-8")))
            return _Answer(answer)
        return call

    put = parking_sheet.add_externals([["라마바", "가상대학교"]], config,
                                      opener=opener({"ok": True, "added": 1, "rows": [["라마바", "가상대학교"]], "gid": "77"}))
    assert put.ok and put.note == "1" and put.rows == [["라마바", "가상대학교"]] and put.gid == "77"
    assert seen[0]["action"] == "externals_add" and seen[0]["rows"] == [["라마바", "가상대학교"]]
    old = parking_sheet.add_externals([["라마바", "가상대학교"]], config, opener=opener({"ok": False, "error": "모르는 요청: externals_add"}))
    assert not old.ok and old.note == parking_sheet.OLD_EXTERNALS
    assert not parking_sheet.add_externals([["라마바", "가상대학교"]], parking_sheet.Config()).ok


def test_worker_writes_added_people_first_and_keeps_them_when_the_script_is_old(isolated_home, monkeypatch):
    pytest.importorskip("PySide6")
    from claim_downloader.ui import minutes_worker

    monkeypatch.setattr(parking_sheet, "load_config", lambda: parking_sheet.Config(url="u", token="t", sheet_url="https://docs/x"))
    externals.add([externals.Person("가나다", "가상랩"), externals.Person("라마바", "가상대학교")])
    # 옛 스크립트 — 적지도 읽지도 못한다. 이 PC 의 명단으로 창에 보인다
    monkeypatch.setattr(parking_sheet, "add_externals", lambda rows, config: parking_sheet.People(note=parking_sheet.OLD_EXTERNALS))
    monkeypatch.setattr(parking_sheet, "read_externals", lambda config: parking_sheet.People(note=parking_sheet.OLD_EXTERNALS))
    pool, info = minutes_worker.read_pool()
    assert info.count == 2 and info.pending == 2 and info.note == parking_sheet.OLD_EXTERNALS
    # 새 스크립트 — 먼저 적고, 적은 뒤의 명단을 그대로 쓴다(다시 읽지 않음)
    written: list = []
    monkeypatch.setattr(parking_sheet, "add_externals",
                        lambda rows, config: written.append(rows) or parking_sheet.People(ok=True, rows=rows, gid="77", note=str(len(rows))))
    monkeypatch.setattr(parking_sheet, "read_externals", lambda config: pytest.fail("적은 뒤에는 다시 읽지 않는다"))
    pool, info = minutes_worker.read_pool()
    assert written == [[["가나다", "가상랩"], ["라마바", "가상대학교"]]]
    assert info.count == 2 and info.pending == 0 and not info.note and externals.load().added == []
    log = (Path(os.environ["CLAIM_DOWNLOADER_HOME"]) / "_실행로그.txt").read_text(encoding="utf-8")
    assert "앱에서 더한 2명을 구글 시트에 적음" in log and "가나다" not in log and "가상랩" not in log


def test_script_appends_only_new_people_in_node(tmp_path):
    from test_parking_sheet import _run_style          # 같은 가짜 시트(tests/ 가 sys.path 에 있다)

    out = _run_style(tmp_path, r"""
const res = {};
res.ping = post({action: 'ping'});
const sh = sheets['외부참석자'];
sh.rows.length = 0;
sh.maxRows = 20;
sh.rows.push(['소속', '이름'], ['가상랩', '가나다']);          // 담당자가 '소속 | 이름' 차례로 적어 둔 시트
res.add = post({action: 'externals_add', rows: [['가나 다', '가상랩'], ['라마바', '가상대학교'], ['', '빈 이름'], ['라마바', '가상대학교']]});
res.rows = JSON.parse(JSON.stringify(sh.rows));
res.again = post({action: 'externals_add', rows: [['라마바', '가상대학교']]});
console.log(JSON.stringify(res));
""")
    assert out["add"]["ok"] and out["add"]["added"] == 1 and out["add"]["gid"] == "77"
    assert out["add"]["rows"] == [["가나다", "가상랩"], ["라마바", "가상대학교"]]
    assert out["rows"][-1] == ["가상대학교", "라마바"]             # 머리글의 칸 차례대로 적는다
    assert out["again"]["added"] == 0


# ── 화면 ─────────────────────────────────────────────────────────────────────
def _qt_app():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_pick_dialog_imports_an_excel_into_the_empty_list(isolated_home, tmp_path):
    _qt_app()
    from claim_downloader.ui.external_pick import ExternalPickDialog

    dialog = ExternalPickDialog(["1110_(17)_ 운영 회의비"], [])
    assert dialog.list.count() == 0 and not dialog.empty.isHidden() and dialog.import_button.isEnabled()
    path = _book(tmp_path / "명단.xlsx", {"외부참석자 명단": LIST})
    assert dialog.import_file(str(path)) == 2
    assert dialog.list.count() == 2 and dialog.empty.isHidden() and dialog.changed
    assert "새로 2명" in dialog.import_note.text() and "뺀 2명" in dialog.import_note.text()
    dialog.search.setText("라마")
    assert [dialog.list.item(i).isHidden() for i in range(2)] == [True, False]
    assert dialog.import_file(str(path)) == 0 and "이미 있던 2명" in dialog.import_note.text()
    assert [p.name for p in externals.load().people] == ["가나다", "라마바"]


def test_typed_person_is_remembered_for_the_next_meeting(isolated_home):
    _qt_app()
    from claim_downloader.ui.external_pick import ExternalPickDialog

    dialog = ExternalPickDialog(["운영회의"], [])
    dialog.name_edit.setText("파하가")
    dialog.org_edit.setText("가상연구소")
    dialog.ok_button.click()
    assert dialog.outcome == "pick" and dialog.changed
    assert [(p.name, p.org) for p in externals.load().people] == [("파하가", "가상연구소")]
    again = ExternalPickDialog(["다음 회의"], externals.load().people)
    assert again.list.count() == 1 and again.empty.isHidden()
    again.list.item(0).setSelected(True)
    again.ok_button.click()
    assert again.outcome == "pick" and not again.changed          # 이미 명단에 있는 사람 — 다시 더하지 않는다


def test_minutes_page_imports_and_shows_the_count(isolated_home, tmp_path, monkeypatch):
    app = _qt_app()
    from claim_downloader.ui.pages import minutes as page_mod

    shown: list = []
    monkeypatch.setattr(page_mod.QMessageBox, "information", staticmethod(lambda parent, title, text: shown.append(text)))
    page = page_mod.MinutesPage()
    try:
        end = time.time() + 3
        while time.time() < end and page.ext_pill.text() == "확인 중":
            app.processEvents()
            time.sleep(0.02)
        assert page.ext_import.isEnabled()
        refreshed: list = []
        monkeypatch.setattr(page.worker, "refresh_pool", lambda: refreshed.append(True))
        page._import_pool(str(_book(tmp_path / "명단.xlsx", {"외부참석자 명단": LIST})))
        assert refreshed == [True] and shown and "새로 2명" in shown[-1]    # 시트에 적고 다시 읽는다(뒤 스레드)
        page._show_pool(page._cached_pool())
        assert page.ext_pill.text() == "시트 연결 안 됨" and "이 PC 의 명단 2명" in page.ext_note.text()
        monkeypatch.setattr(parking_sheet, "load_config", lambda: parking_sheet.Config(url="u", token="t", sheet_url="https://docs/x"))
        page._show_pool(page._cached_pool())
        assert page.ext_pill.text() == "명단 2명" and "시트에 아직 적지 못한 2명" in page.ext_note.text()
        page._import_pool(str(_book(tmp_path / "명단.xlsx", {"외부참석자 명단": LIST})))
        assert refreshed == [True] and "이미 있던 2명" in shown[-1]         # 새 사람이 없으면 다시 읽지 않는다
    finally:
        page.shutdown()
        page.deleteLater()
    app.processEvents()
