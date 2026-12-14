"""회의록 외부참석자(minutes/externals.py) — 담당자 2026-12-14 "회의록 생성할 때 이제 외부참석자가 필수" · "최소1명이상" ·
"외부인력 풀을 가지고 회의록 마다 외부참석자 1명을 넣어주세요" · "구글시트에 외부참석자 시트를 만들어서 정리" · "이름, 소속만 알면 됩니다".

이름 · 소속은 모두 가짜다. 구글은 부르지 않는다(가짜 opener · node 로 돌리는 스크립트).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import pytest

from claim_downloader import orgs, parking_sheet
from claim_downloader.minutes import externals, process
from claim_downloader.minutes.schema import _attendee_rows

POOL_ROWS = [["가나다", "가상랩"], ["라마바", "가상랩"], ["사아자", "가상대학교"]]


def _data(*attendees, count=0):
    return {"filenameBase": "2026-12-14 월 운영회의", "agenda": "운영", "date": "2026. 12. 14. (월) 10:00 ~ 11:00", "place": "회의실",
            "expensePlace": "식당", "amount": "50,000원", "attendeeCount": count,
            "attendees": [{"org": org, "name": name} for org, name in attendees],
            "content": ["운영에 대해 논의하였음.", "향후 일정에 대해서도 논의하였음."], "supplement": "보완사항 없음"}


def _pool(rows=POOL_ROWS) -> externals.Pool:
    return externals.Pool(externals.people_of(rows))


def test_people_of_skips_blank_header_and_same_person():
    people = externals.people_of([["이름", "소속"], ["가나다", "가상랩"], ["", "빈 이름"], [" 가나다 ", "가상랩"], {"name": "라마바", "org": "가상대학교"},
                                  ["사아자"]])
    assert [(p.name, p.org) for p in people] == [("가나다", "가상랩"), ("라마바", "가상대학교"), ("사아자", "")]


def test_each_minutes_gets_one_external_in_turn_from_the_pool(isolated_home):
    picker = externals.Picker(_pool())
    notes, added = [], []
    for _ in range(4):
        data = _data(("강원대학교", "내부1"), ("컴퓨터공학과", "내부2"))
        notes.append(picker.apply(data))
        outside = [a for a in data["attendees"] if not orgs.is_internal_org(a["org"])]
        assert len(outside) == 1                                   # 회의록마다 꼭 한 명
        added.append(outside[0]["name"])
    assert added == ["가나다", "라마바", "사아자", "가나다"]          # 명단 위에서부터 차례로, 끝나면 처음으로
    assert notes[0] == "가나다(가상랩) — 명단에서"
    # 차례는 사용자 폴더에 남는다 — 다음 [작업 시작] 은 그다음 사람부터
    assert externals.load().last.startswith("가나다")
    saved = externals.remember(POOL_ROWS)              # 시트에서 다시 읽어도 차례는 그대로
    data = _data(("강원대학교", "내부1"))
    externals.Picker(saved).apply(data)
    assert data["attendees"][-1]["name"] == "라마바"


def test_external_from_the_meeting_papers_is_enough(isolated_home):
    picker = externals.Picker(_pool())
    data = _data(("강원대학교", "내부1"), ("한림대학교", "외부1"))
    note = picker.apply(data)
    assert [a["name"] for a in data["attendees"]] == ["내부1", "외부1"]
    assert note == "외부1(한림대학교) — 회의 자료에서" and picker.pool.last == ""


def test_pool_person_signed_without_org_gets_the_pool_org(isolated_home):
    """서명부에 이름만 있으면 AI 는 소속을 '강원대학교' 로 둔다 — 명단의 사람이면 명단의 소속으로 고치고 더 넣지 않는다."""
    picker = externals.Picker(_pool())
    data = _data(("강원대학교", "내부1"), ("강원대학교", "라마바"), ("", "사아자"))
    note = picker.apply(data)
    assert data["attendees"] == [{"org": "강원대학교", "name": "내부1"}, {"org": "가상랩", "name": "라마바"},
                                 {"org": "가상대학교", "name": "사아자"}]
    assert note.endswith("회의 자료에서") and picker.pool.last == ""
    # 학과가 적힌 같은 이름은 다른 사람(학생)일 수 있어 고치지 않는다
    data = _data(("정보보호학과", "가나다"))
    externals.Picker(_pool(), keep=False).apply(data)
    assert data["attendees"][0] == {"org": "정보보호학과", "name": "가나다"} and len(data["attendees"]) == 2


def test_person_already_listed_is_skipped_and_empty_pool_is_reported(isolated_home):
    picker = externals.Picker(_pool([["가나다", "가상랩"], ["라마바", "가상랩"]]), keep=False)
    data = _data(("컴퓨터공학과", "가나다"))           # 같은 이름이 학교 사람으로 이미 있다 — 그다음 사람
    picker.apply(data)
    assert data["attendees"][-1] == {"org": "가상랩", "name": "라마바"}
    data = _data(("강원대학교", "내부1"))
    note = externals.Picker(externals.Pool(), keep=False).apply(data)
    assert note.startswith("⚠ 없음 — 명단이 비어") and len(data["attendees"]) == 1


def test_count_from_the_official_letter_gets_a_note_when_rows_grow(isolated_home):
    picker = externals.Picker(_pool(), keep=False)
    data = _data(("강원대학교", "내부1"), ("강원대학교", "내부2"), count=2)
    note = picker.apply(data)
    assert "공문 참석 인원 2명보다 한 줄 많음" in note
    assert _attendee_rows(data) == [("강원대학교", "내부1"), ("강원대학교", "내부2"), ("가상랩", "가나다")]
    # 빈칸이 남는 회의록이면 그 빈칸에 들어간다(줄 수는 공문대로)
    data = _data(("강원대학교", "내부1"), count=3)
    note = externals.Picker(_pool(), keep=False).apply(data)
    assert "한 줄 많음" not in note and _attendee_rows(data) == [("강원대학교", "내부1"), ("가상랩", "가나다"), ("강원대학교", "")]


class _Backend:
    key, label = "fake", "시험용"

    def available(self):
        return True, ""

    def generate(self, meeting_dir, rules):
        return _data(("강원대학교", "내부1"))


def test_run_puts_the_external_into_the_hwpx(isolated_home, tmp_path):
    dirs = []
    for i in range(2):
        d = tmp_path / f"회의{i}"
        d.mkdir()
        (d / "자료.txt").write_text("회의 자료", encoding="utf-8")
        dirs.append(d)
    picker = externals.Picker(_pool(), keep=False)
    results = [payload for _i, event, payload in process.run(dirs, _Backend(), rules="", externals=picker) if event == "done"]
    assert all(r.ok for r in results) and [r.external.split(" ")[0] for r in results] == ["가나다(가상랩)", "라마바(가상랩)"]
    import zipfile
    with zipfile.ZipFile(results[0].info) as z:
        body = z.read("Contents/section0.xml").decode("utf-8")
    assert "가상랩" in body and "가나다" in body
    # externals 없이 부르면 전처럼(다른 테스트 · 옛 길)
    plain = [p for _i, e, p in process.run(dirs[:1], _Backend(), rules="") if e == "done"]
    assert plain[0].ok and plain[0].external == ""


# ── 구글 시트 '외부참석자' 탭 ───────────────────────────────────────────────
class _Answer:
    def __init__(self, data):
        self._body = json.dumps(data, ensure_ascii=False).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _opener(answer: dict, seen: list):
    def call(request, timeout=0):
        seen.append(json.loads(request.data.decode("utf-8")))
        return _Answer(answer)
    return call


def test_read_externals_from_the_sheet_and_old_script(isolated_home):
    config = parking_sheet.Config(url="https://script.google.com/macros/s/x/exec", token="tok")
    seen: list = []
    people = parking_sheet.read_externals(config, opener=_opener({"ok": True, "rows": POOL_ROWS, "gid": "77", "url": "https://docs/x", "name": "시트"}, seen))
    assert people.ok and people.rows == POOL_ROWS and people.gid == "77" and seen[0]["action"] == "externals_get"
    old = parking_sheet.read_externals(config, opener=_opener({"ok": False, "error": "모르는 요청: externals_get"}, []))
    assert not old.ok and old.note == parking_sheet.OLD_EXTERNALS
    assert not parking_sheet.read_externals(parking_sheet.Config()).ok


def test_worker_reads_the_pool_and_falls_back_to_the_copy(isolated_home, monkeypatch):
    pytest.importorskip("PySide6")
    from claim_downloader.ui import minutes_worker

    monkeypatch.setattr(parking_sheet, "load_config", lambda: parking_sheet.Config(url="u", token="t", sheet_url="https://docs/x"))
    monkeypatch.setattr(parking_sheet, "read_externals", lambda config: parking_sheet.People(ok=True, rows=POOL_ROWS, gid="77"))
    pool, info = minutes_worker.read_pool()
    assert len(pool.people) == 3 and info.count == 3 and info.gid == "77" and info.connected and not info.note
    monkeypatch.setattr(parking_sheet, "read_externals", lambda config: parking_sheet.People(note="구글 시트에 닿지 못했습니다"))
    pool, info = minutes_worker.read_pool()
    assert len(pool.people) == 3 and info.note == "구글 시트에 닿지 못했습니다"      # 지난번 사본
    log = (Path(os.environ["CLAIM_DOWNLOADER_HOME"]) / "_실행로그.txt").read_text(encoding="utf-8")
    assert "가나다" not in log and "지난번 사본 3명" in log                           # 기록에는 이름을 남기지 않는다


def test_script_makes_and_reads_the_external_tab_in_node(tmp_path):
    from test_parking_sheet import _run_style          # 같은 가짜 시트(tests/ 가 sys.path 에 있다)

    out = _run_style(tmp_path, r"""
const res = {};
res.ping = post({action: 'ping'});
const sh = sheets['외부참석자'];
res.head = JSON.parse(JSON.stringify(sh.rows));
res.styled = [sh.tab, sh.frozenRows, sh.widths[2]];
// 담당자가 '소속 | 이름' 차례로 적고 빈 줄을 두어도
sh.rows.length = 0;
sh.maxRows = 10;                     // 담당자가 적은 줄만큼 시트가 크다(가짜 시트는 처음 3줄)
sh.rows.push(['소속', '이름'], ['가상랩', '가나다'], ['', ''], ['가상대학교', '사아자']);
res.get = post({action: 'externals_get'});
console.log(JSON.stringify(res));
""")
    assert out["ping"]["ok"] and out["ping"]["externals"] is True and not out["ping"]["styleError"]
    assert out["head"] == [["이름", "소속"]] and out["styled"][0] and out["styled"][1] == 1 and out["styled"][2] == 260
    assert out["get"]["ok"] and out["get"]["rows"] == [["가나다", "가상랩"], ["사아자", "가상대학교"]] and out["get"]["gid"] == "77"


# ── 화면 — ② 의 '외부참석자' 줄 · 표의 '외부참석자' 칸 ─────────────────────────────
def _qt_app():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


def test_minutes_page_shows_the_pool_and_the_external_per_meeting(isolated_home, tmp_path, monkeypatch):
    app = _qt_app()
    from claim_downloader.ui.minutes_worker import PoolInfo
    from claim_downloader.ui.pages import minutes as page_mod

    page = page_mod.MinutesPage()
    try:
        end = time.time() + 3
        while time.time() < end and page.ext_pill.text() == "확인 중":
            app.processEvents()
            time.sleep(0.02)
        assert page.ext_pill.text() == "시트 연결 안 됨" and page.ext_open.text() == "설정 열기"
        opened = []
        page.need_sheet.connect(lambda: opened.append(True))
        page.ext_open.click()
        assert opened == [True]
        page._show_pool(PoolInfo(3, "2026-12-14 16:20", "77", "https://docs.google.com/spreadsheets/d/x/edit", "", True))
        assert page.ext_pill.text() == "명단 3명" and "12-14 16:20 읽음" in page.ext_note.text() and page.ext_open.text() == "명단 열기"
        urls = []
        monkeypatch.setattr(page_mod.QDesktopServices, "openUrl", lambda url: urls.append(url.toString()))
        page.ext_open.click()
        assert urls == ["https://docs.google.com/spreadsheets/d/x/edit#gid=77"]
        folder = tmp_path / "회의"
        folder.mkdir()
        (folder / "자료.txt").write_text("자료", encoding="utf-8")
        assert page.add_meeting_dir(str(folder))
        page._run_rows = [0]
        made = folder / "2026-12-14 월 운영회의.hwpx"
        made.write_bytes(b"x")
        page._on_done(0, process.MeetingResult(True, str(made), "보완사항 없음", external="가나다(가상랩) — 명단에서"))
        assert page.table.item(0, page_mod.COL_EXT).text() == "가나다(가상랩) — 명단에서"
        assert page.table.item(0, page_mod.COL_NOTE).text() == "보완사항 없음"
        assert page_mod.COLUMNS[page_mod.COL_EXT][0] == "외부참석자"
    finally:
        page.shutdown()
        page.deleteLater()


def test_external_tab_does_not_read_as_internal():
    for org in ("가상랩", "가상대학교", "주식회사 가상", "서울대 컴퓨터공학과"):
        assert not orgs.is_internal_org(org), org
    for org in ("", "강원대학교", "컴퓨터공학과", "데이터보안·활용혁신융합대학사업단"):
        assert orgs.is_internal_org(org), org


def test_pool_copy_is_kept_out_of_the_repo():
    root = Path(__file__).resolve().parents[1]
    assert "_외부참석자.json" in (root / ".gitignore").read_text(encoding="utf-8")
    assert "_외부참석자.json" in (root / "tools" / "make_bundle.py").read_text(encoding="utf-8")
    assert "_외부참석자.json" in (root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")


def test_log_lines_carry_no_names(isolated_home):
    picker = externals.Picker(_pool(), keep=False)
    picker.apply(_data(("강원대학교", "내부1")))
    picker.apply(_data(("한림대학교", "외부1")))
    log = (Path(os.environ["CLAIM_DOWNLOADER_HOME"]) / "_실행로그.txt").read_text(encoding="utf-8")
    assert "명단(3명)의 1번째 사람" in log and "회의 자료에 1명" in log
    assert not any(name in log for name in ("가나다", "가상랩", "외부1", "한림대학교"))
