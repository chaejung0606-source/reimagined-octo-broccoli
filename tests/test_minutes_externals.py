"""회의록 외부참석자(minutes/externals.py) — 담당자 2026-12-14 "회의록 생성할 때 이제 외부참석자가 필수" · "최소1명이상" ·
"외부인력 풀을 가지고 회의록 마다 외부참석자 1명을 넣어주세요" · "구글시트에 외부참석자 시트를 만들어서 정리" · "이름, 소속만 알면 됩니다".
앱은 명단에서 스스로 넣지 않는다 — [작업 시작] 전에 담당자가 회의 폴더마다 정한 사람만 넣고 이어 만든다(같은 날 바꿈, externals.py 머리 ·
"회의록을 만들기 전에 폴더별로 외부참석자를 먼저 지정하고 … 연속으로 회의록 제작").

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


GA = externals.Person("가나다", "가상랩")
RA = externals.Person("라마바", "가상랩")


def _picker(meeting, *people, pool=None):
    return externals.Picker(pool if pool is not None else _pool(), chosen={meeting: list(people)})


def test_chosen_people_go_into_their_own_meeting_only(isolated_home, tmp_path):
    one, two = tmp_path / "회의1", tmp_path / "회의2"
    picker = externals.Picker(_pool(), chosen={str(one): [RA], str(two): [GA, externals.Person("차카타", "가상연구소")]})
    data = _data(("강원대학교", "내부1"), ("컴퓨터공학과", "내부2"))
    assert picker.apply(data, one) == "라마바(가상랩) — 지정"
    assert data["attendees"][-1] == {"org": "가상랩", "name": "라마바"} and len(data["attendees"]) == 3
    data = _data(("강원대학교", "내부1"))
    assert picker.apply(data, str(two) + "/") == "가나다(가상랩), 차카타(가상연구소) — 지정"      # 여럿도 · 폴더 글이 조금 달라도
    assert [a["name"] for a in data["attendees"]] == ["내부1", "가나다", "차카타"]


def test_the_app_never_adds_someone_on_its_own(isolated_home, tmp_path):
    """앱은 누가 실제로 왔는지 모른다 — 정하지 않았으면 넣지 않고 ⚠ 로 남긴다(2026-12-14 차례로 넣기를 걷어냄)."""
    data = _data(("강원대학교", "내부1"))
    note = externals.Picker(_pool()).apply(data, tmp_path / "회의")
    assert note == "⚠ 없음 — 회의 자료에 없고 지정하지 않았습니다" and len(data["attendees"]) == 1
    data = _data(("강원대학교", "내부1"))
    assert _picker(tmp_path / "회의").apply(data, tmp_path / "회의").startswith("⚠ 없음")      # '지정 안 함 — 회의 자료대로'
    assert len(data["attendees"]) == 1
    for inside in (externals.Person("가나다", "강원대학교"), externals.Person("가나다", ""), externals.Person("", "가상랩")):
        data = _data(("강원대학교", "내부1"))
        assert _picker(tmp_path / "회의", inside).apply(data, tmp_path / "회의").startswith("⚠ 없음")
        assert len(data["attendees"]) == 1
    assert not hasattr(externals.Pool(), "last")                       # 차례(지난번에 넣은 사람)는 더 남기지 않는다


def test_external_from_the_meeting_papers_is_enough(isolated_home, tmp_path):
    data = _data(("강원대학교", "내부1"), ("한림대학교", "외부1"))
    note = externals.Picker(_pool()).apply(data, tmp_path / "회의")
    assert [a["name"] for a in data["attendees"]] == ["내부1", "외부1"]
    assert note == "외부1(한림대학교) — 회의 자료에서"
    # 정해 두었으면 자료의 외부참석자와 함께 넣는다(담당자가 그 사람도 왔다고 정함)
    data = _data(("강원대학교", "내부1"), ("한림대학교", "외부1"))
    assert _picker(tmp_path / "회의", GA).apply(data, tmp_path / "회의") == "가나다(가상랩) — 지정"
    assert [a["name"] for a in data["attendees"]] == ["내부1", "외부1", "가나다"]


def test_pool_person_signed_without_org_gets_the_pool_org(isolated_home):
    """서명부에 이름만 있으면 AI 는 소속을 '강원대학교' 로 둔다 — 명단의 사람이면 명단의 소속으로 고친다."""
    data = _data(("강원대학교", "내부1"), ("강원대학교", "라마바"), ("", "사아자"))
    note = externals.Picker(_pool()).apply(data)
    assert data["attendees"] == [{"org": "강원대학교", "name": "내부1"}, {"org": "가상랩", "name": "라마바"},
                                 {"org": "가상대학교", "name": "사아자"}]
    assert note.endswith("회의 자료에서")
    # 학과가 적힌 같은 이름은 다른 사람(학생)일 수 있어 고치지 않는다
    data = _data(("정보보호학과", "가나다"))
    externals.Picker(_pool()).apply(data)
    assert data["attendees"] == [{"org": "정보보호학과", "name": "가나다"}]


def test_chosen_person_already_listed_gets_the_org_instead_of_a_new_row(isolated_home, tmp_path):
    """명단에 없는 손님이 서명부에 이름만(학교 소속으로) 있으면 — 정해 둔 소속으로 그 줄을 고친다(두 줄이 되지 않게)."""
    data = _data(("강원대학교", "내부1"), ("강원대학교", "차카타"))
    note = _picker(tmp_path / "회의", externals.Person("차카타", "가상연구소")).apply(data, tmp_path / "회의")
    assert data["attendees"] == [{"org": "강원대학교", "name": "내부1"}, {"org": "가상연구소", "name": "차카타"}]
    assert note == "차카타(가상연구소) — 지정"


def test_count_from_the_official_letter_gets_a_note_when_rows_grow(isolated_home, tmp_path):
    meeting = tmp_path / "회의"
    data = _data(("강원대학교", "내부1"), ("강원대학교", "내부2"), count=2)
    note = _picker(meeting, GA).apply(data, meeting)
    assert "공문 참석 인원 2명보다 한 줄 많음" in note
    assert _attendee_rows(data) == [("강원대학교", "내부1"), ("강원대학교", "내부2"), ("가상랩", "가나다")]
    data = _data(("강원대학교", "내부1"), count=1)
    assert "공문 참석 인원 1명보다 2줄 많음" in _picker(meeting, GA, RA).apply(data, meeting)
    # 빈칸이 남는 회의록이면 그 빈칸에 들어간다(줄 수는 공문대로)
    data = _data(("강원대학교", "내부1"), count=3)
    note = _picker(meeting, GA).apply(data, meeting)
    assert "많음" not in note and _attendee_rows(data) == [("강원대학교", "내부1"), ("가상랩", "가나다"), ("강원대학교", "")]


class _Backend:
    key, label = "fake", "시험용"

    def available(self):
        return True, ""

    def generate(self, meeting_dir, rules):
        return _data(("강원대학교", "내부1"))


def test_run_makes_every_folder_in_a_row_with_its_own_external(isolated_home, tmp_path):
    dirs = []
    for i in range(3):
        d = tmp_path / f"회의{i}"
        d.mkdir()
        (d / "자료.txt").write_text("회의 자료", encoding="utf-8")
        dirs.append(d)
    picker = externals.Picker(_pool(), chosen={str(dirs[0]): [GA], str(dirs[1]): [RA], str(dirs[2]): []})
    results = [payload for _i, event, payload in process.run(dirs, _Backend(), rules="", externals=picker) if event == "done"]
    assert all(r.ok for r in results)
    assert [r.external for r in results] == ["가나다(가상랩) — 지정", "라마바(가상랩) — 지정",
                                             "⚠ 없음 — 회의 자료에 없고 지정하지 않았습니다"]
    import zipfile
    with zipfile.ZipFile(results[0].info) as z:
        body = z.read("Contents/section0.xml").decode("utf-8")
    assert "가상랩" in body and "가나다" in body and "라마바" not in body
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
        page._on_done(0, process.MeetingResult(True, str(made), "보완사항 없음", external="가나다(가상랩) — 지정"))
        assert page.table.item(0, page_mod.COL_EXT).text() == "가나다(가상랩) — 지정"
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


def test_log_lines_carry_no_names(isolated_home, tmp_path):
    meeting = tmp_path / "회의"
    _picker(meeting, GA, externals.Person("차카타", "가상연구소")).apply(_data(("강원대학교", "내부1")), meeting)
    externals.Picker(_pool()).apply(_data(("강원대학교", "내부1")), meeting)
    externals.Picker(_pool()).apply(_data(("한림대학교", "외부1")))
    log = (Path(os.environ["CLAIM_DOWNLOADER_HOME"]) / "_실행로그.txt").read_text(encoding="utf-8")
    assert "정해 둔 2명을 넣음(새 줄 2)" in log and "정해 두지도 않아 외부참석자 없이 만듦" in log and "회의 자료에 1명" in log
    assert not any(name in log for name in ("가나다", "가상랩", "차카타", "가상연구소", "외부1", "한림대학교"))


# ── 지정 창 ─────────────────────────────────────────────────────────────────
def test_pick_dialog_finds_chooses_several_and_refuses_inside_people(isolated_home):
    _qt_app()
    from claim_downloader.ui.external_pick import ExternalPickDialog

    people = _pool().people
    dialog = ExternalPickDialog(["2026-12-14 운영회의"], people)
    assert dialog.list.count() == 3 and not dialog.ok_button.isEnabled()
    assert not dialog.ok_button.autoDefault() and not dialog.ok_button.isDefault()   # 찾기 칸의 Enter 로 정해지지 않게
    dialog.search.setText("가상 대학")
    shown = [dialog.list.item(i).text() for i in range(dialog.list.count()) if not dialog.list.item(i).isHidden()]
    assert shown == ["사아자  ·  가상대학교"]
    dialog.search.setText("")
    dialog.list.item(0).setSelected(True)
    dialog.list.item(1).setSelected(True)
    assert dialog.candidates() == [GA, RA] and dialog.ok_button.isEnabled()
    dialog.name_edit.setText("차카타")                                # 명단 밖 사람은 소속이 있어야
    assert not dialog.ok_button.isEnabled() and "외부참석자가 아닙니다" in dialog.warning.text()
    dialog.org_edit.setText("컴퓨터공학과")
    assert not dialog.ok_button.isEnabled()
    dialog.org_edit.setText("가상연구소")
    assert dialog.ok_button.isEnabled() and dialog.warning.text() == "" and "차카타(가상연구소)" in dialog.chosen_text.text()
    dialog.ok_button.click()
    assert dialog.outcome == "pick" and dialog.people == [GA, RA, externals.Person("차카타", "가상연구소")]
    # 두 번 누르기 = 그 사람 하나 · 지정 안 함 · 취소
    dialog = ExternalPickDialog(["회의"], people)
    dialog._double(dialog.list.item(2))
    assert dialog.outcome == "pick" and dialog.people == [externals.Person("사아자", "가상대학교")]
    dialog = ExternalPickDialog(["회의"], people)
    dialog.none_button.click()
    assert dialog.outcome == "none" and dialog.people == []
    dialog = ExternalPickDialog(["회의"], people)
    dialog.cancel_button.click()
    assert dialog.outcome == "cancel"
    # 다시 열면 정해 둔 사람이 골라져 있다(명단 밖 사람은 칸에)
    dialog = ExternalPickDialog(["회의"], people, [RA, externals.Person("차카타", "가상연구소")])
    assert dialog.candidates() == [RA, externals.Person("차카타", "가상연구소")]
    assert ExternalPickDialog(["회의1", "회의2"], []).list.count() == 0


def test_start_asks_each_undecided_folder_first_then_runs_them_in_a_row(isolated_home, tmp_path, monkeypatch):
    """[작업 시작] — 정하지 않은 폴더마다 지정 창을 차례로 띄우고, 다 정하면 한 번에 보낸다(담당자 2026-12-14)."""
    app = _qt_app()
    from claim_downloader.ui.pages import minutes as page_mod

    externals.remember(POOL_ROWS)
    answers = iter([("pick", [GA]), ("none", [])])
    shown = []

    class FakeDialog:
        def __init__(self, folders, people, current=None, step="", parent=None):
            shown.append((list(folders), len(people), step, list(current or [])))
            self.outcome, self.people = next(answers)

        def exec(self):
            return 1

    monkeypatch.setattr(page_mod, "ExternalPickDialog", FakeDialog)
    monkeypatch.setattr(page_mod.QMessageBox, "question", staticmethod(lambda *a, **k: page_mod.QMessageBox.Yes))
    page = page_mod.MinutesPage()
    try:
        sent = []
        monkeypatch.setattr(page.worker, "run", lambda dirs, key, chosen=None: sent.append((dirs, key, chosen)))
        folders = []
        for i in range(3):
            d = tmp_path / f"회의{i}"
            d.mkdir()
            (d / "자료.txt").write_text("자료", encoding="utf-8")
            folders.append(str(d))
            assert page.add_meeting_dir(str(d))
        assert page.table.item(0, page_mod.COL_EXT).text().startswith("정하지 않음")
        page._chosen[folders[2]] = [RA]                                   # 하나는 미리 정해 둠(표에서 [외부참석자 지정])
        page._show_choice(2)
        assert page.table.item(2, page_mod.COL_EXT).text() == "지정: 라마바(가상랩)"
        page._available = True
        page._start()
        assert [s[0] for s in shown] == [["회의0"], ["회의1"]] and [s[2] for s in shown] == ["1/2", "2/2"] and shown[0][1] == 3
        assert len(sent) == 1 and sent[0][0] == folders
        assert sent[0][2] == {folders[0]: [GA], folders[1]: [], folders[2]: [RA]}
        assert page.table.item(1, page_mod.COL_EXT).text() == "지정 안 함 — 회의 자료대로"
    finally:
        page._running = False
        page.shutdown()
        page.deleteLater()
    app.processEvents()


def test_cancelling_the_pick_does_not_start(isolated_home, tmp_path, monkeypatch):
    _qt_app()
    from claim_downloader.ui.pages import minutes as page_mod

    class Cancel:
        def __init__(self, *a, **k):
            self.outcome, self.people = "cancel", []

        def exec(self):
            return 0

    monkeypatch.setattr(page_mod, "ExternalPickDialog", Cancel)
    page = page_mod.MinutesPage()
    try:
        sent = []
        monkeypatch.setattr(page.worker, "run", lambda *a, **k: sent.append(a))
        d = tmp_path / "회의"
        d.mkdir()
        (d / "자료.txt").write_text("자료", encoding="utf-8")
        page.add_meeting_dir(str(d))
        page._available = True
        page._start()
        assert sent == [] and not page._running and str(d) not in page._chosen
    finally:
        page.shutdown()
        page.deleteLater()
