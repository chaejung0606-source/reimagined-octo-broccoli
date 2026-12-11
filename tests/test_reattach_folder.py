"""첨부만 다시 올리기 카드 — 공통증빙 · 개별증빙 폴더로(claims/reattach.py FOLDER · ui/pages/reattach_panel.py) — 담당자 요청 2026-12-11.

"일반청구에서 이미 등록된 청구서의 첨부문서만 바꾸는 기능을 장학금, 카드 등 처럼 따로 카드를" · "공통증빙, 개별증빙으로 폴더에 서류 정리" ·
"개별증빙은 이름, 사번or학번 등으로 구별". 명단 엑셀 없이, 청구내역 줄을 열어 읽은 소득자(이름 · 학번/사번)로 개별증빙을 나눈다.
실제 ERP 없이 돈다 — 작성 화면은 test_reattach 의 가짜 프레임을 넓힌 것(줄마다 소득자 · 번호가 다르다).
"""
from __future__ import annotations

import os

import pytest

from claim_downloader import navigate
from claim_downloader.claims import attach, form, kinds, reattach, roster, scholarship
from test_reattach import FakeSheet, _patch_list, _upload_fake
from test_scholarship import make_ga  # noqa: F401 — 가짜 명단

HEAD = "02_2026년도 9월 (나)형 근로장학금"
# (적요, 소득자, 학번, 청구액) — 한 학생의 교과목 둘 · 동명이인 둘 · '이은' 과 '이은지' · 개별증빙이 없는 사람
PEOPLE = [
    (f"{HEAD}(홍길동_자료구조)", "홍길동", "202400001", "300,000"),
    (f"{HEAD}(홍길동_자료구조실습)", "홍길동", "202400001", "200,000"),
    (f"{HEAD}(김철수_운영체제)", "김철수", "202400002", "300,000"),
    (f"{HEAD}(김철수_네트워크)", "김철수", "202400003", "300,000"),
    (f"{HEAD}(이은_알고리즘)", "이은", "202400004", "300,000"),
    (f"{HEAD}(이은지_데이터베이스)", "이은지", "202400005", "300,000"),
]


class PeopleSheet(FakeSheet):
    """줄마다 소득자 이름 · 학번(#RCV_CD) · 예금주가 다른 작성 화면 — 청구내역 표의 적요는 길면 잘려 보인다."""

    def __init__(self, people=PEOPLE, **kw):
        rows = [f"{i + 1} 장학금 {t if len(t) < 30 else t[:28] + ' ...'} {name} {amt}" for i, (t, name, _no, amt) in enumerate(people)]
        super().__init__(rows=rows, files=[["옛.pdf"] for _ in people], **kw)
        self.people = list(people)
        self.amounts = [p[3] for p in people]

    def load(self, n):
        self.current = n
        ptcl, name, no, amt = self.people[n]
        self.v.update(REQ_PTCL=ptcl, REQ_AMT=amt, RCV_NM=name, RCV_CD=no, OWNR=name)
        self.list = list(self.files.get(n, []))

    def evaluate(self, js, arg=None):
        if js is form.CLICK_SAVE_JS and self.saves:
            out = super().evaluate(js, arg)
            self.v.update(RCV_CD="", OWNR="")
            return out
        return super().evaluate(js, arg)


def _folder(base, name="9월 보완", person=(), common=("공문.pdf",)):
    folder = base / name
    (folder / "공통증빙").mkdir(parents=True)
    (folder / "개별증빙").mkdir()
    for f in common:
        (folder / "공통증빙" / f).write_bytes(b"%PDF")
    for f in person:
        path = folder / "개별증빙" / f
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"%PDF")
    return folder


PERSON_FILES = ("홍길동_자료구조 근무일지.pdf", "홍길동_자료구조실습 근무일지.pdf", "홍길동_재학증명서.pdf",
                "김철수(202400002)_신청서.pdf", "202400003_통장사본.pdf", "이은지_신청서.pdf", "모르는사람_신청서.pdf")


# ── 폴더 · 청구서 ───────────────────────────────────────────────────────
def test_split_target_reads_number_or_summary():
    assert reattach.split_target("223") == ("223", "")
    assert reattach.split_target(" 결의번호 223 ") == ("223", "")
    assert reattach.split_target("223번") == ("223", "")
    assert reattach.split_target("09_정수기 임차료(9월)") == ("", "09_정수기 임차료(9월)")
    assert reattach.split_target("") == ("", "")


def test_load_folder_reads_common_person_and_guesses_the_sheet(tmp_path):
    folder = _folder(tmp_path, name=f"{HEAD}", person=("홍길동/근무일지.pdf", "홍길동/재학증명서.pdf", "김철수_신청서.pdf"))
    (folder / "공통증빙" / "기타").mkdir()
    (folder / "공통증빙" / "기타" / "지난달.pdf").write_bytes(b"%PDF")       # '기타' 폴더는 붙이지 않는다
    fs = reattach.load_folder(str(folder))
    assert [os.path.basename(f) for f in fs.common] == ["공문.pdf"] and len(fs.person) == 3
    assert fs.target == HEAD and fs.guessed == "폴더 이름" and not fs.problems
    assert [(label, len(files)) for label, files in fs.groups()] == [("김철수", 1), ("홍길동", 2)]
    plan = reattach.plan_for_folder(fs, "202408470003")
    assert plan.mode == reattach.FOLDER and plan.summary == HEAD and not plan.seq and not plan.problems
    assert [r.label for r in plan.rows] == ["김철수", "홍길동"] and plan.rows[1].names == ["공문.pdf", "근무일지.pdf", "재학증명서.pdf"]
    assert "공통증빙 1개" in " ".join(plan.summary_lines()) and "개별증빙 3개" in " ".join(plan.summary_lines())
    # 적은 결의번호가 먼저
    fs.target = "223"
    plan = reattach.plan_for_folder(fs)
    assert plan.seq == "223" and plan.target_text() == "결의번호 223"


def test_load_folder_guesses_from_the_roster_title_or_asks(tmp_path):
    folder = _folder(tmp_path, name="9월", person=("가나다.pdf",))
    make_ga(folder / "2026학년도 (가)형 근로장학금 지급내역.xlsx")
    fs = reattach.load_folder(str(folder))
    assert fs.target.startswith("02_2026년도 7월 (가)형 근로장학금") and "명단 엑셀" in fs.guessed
    # 명단도 대표적요 꼴 이름도 없으면 사람이 적는다 — 그 전에는 넣기를 막는다
    bare = _folder(tmp_path, name="정수기 보완", person=())
    fs = reattach.load_folder(str(bare))
    assert fs.target == "" and any("결의번호" in p for p in reattach.plan_for_folder(fs).problems)
    empty = tmp_path / "빈 폴더"
    empty.mkdir()
    assert any("공통" in p and "개별" in p for p in reattach.load_folder(str(empty), target="223").problems)
    # 개별증빙이 없으면 모든 줄에 공통증빙만
    plan = reattach.plan_for_folder(reattach.load_folder(str(bare), target="223"))
    assert [r.label for r in plan.rows] == ["청구내역의 모든 줄"] and "공통증빙만" in " ".join(plan.summary_lines())


def test_plan_for_dispatches_the_reattach_kind(tmp_path):
    folder = _folder(tmp_path, person=("가나다.pdf",))
    plan = reattach.plan_for(kinds.REATTACH, str(folder), project_no="1", folder_set=reattach.load_folder(str(folder), target="5"))
    assert plan.mode == reattach.FOLDER and plan.seq == "5" and plan.project_no == "1"


def test_distinct_parts_finds_the_course_of_each_row():
    assert reattach.distinct_parts([f"{HEAD}(홍길동_자료구조)", f"{HEAD}(홍길동_자료구조실습)"]) == ["자료구조", "자료구조실습"]
    assert reattach.distinct_parts([f"{HEAD}(홍길동_자료구조)", f"{HEAD}(홍길동_컴퓨터구조)"]) == ["자료구조", "컴퓨터구조"]
    assert reattach.distinct_parts(["03_진행요원비_가나다"]) == [""]
    assert reattach.distinct_parts(["x_가", "x_가"]) == ["", ""]


def test_number_only_person_files_go_to_that_person():
    """이름 없이 학번 · 사번만 적힌 개별증빙도 그 사람 — 6자리 아래 숫자(날짜 조각 · 금액)는 번호로 보지 않는다."""
    people = [roster.Person(name="가나다", student_no="202400001"), roster.Person(name="라마바", student_no="123456")]
    assigned, unmatched = scholarship.assign_person_files(
        ["/b/202400001_통장.pdf", "/b/123456 재직증명서.pdf", "/b/2024000011.pdf", "/b/0901_명단.pdf"], "/b", people)
    assert assigned == {0: ["/b/202400001_통장.pdf"], 1: ["/b/123456 재직증명서.pdf"]}
    assert unmatched == ["/b/2024000011.pdf", "/b/0901_명단.pdf"]


# ── 실행 ─────────────────────────────────────────────────────────────
def test_folder_run_reads_rows_and_splits_person_files(tmp_path, monkeypatch):
    """줄을 차례로 열어 소득자를 읽은 뒤(아무것도 바꾸지 않음) — 교과목이 적힌 파일은 그 교과목 줄에만, 교과목이 없는 개인 서류는 그 학생의 모든 줄,
    동명이인은 파일의 학번, 번호만 적힌 파일도, '이은' 줄에 '이은지' 서류가 붙지 않고, 개별증빙이 없는 줄도 첨부를 지우고 공통증빙만 다시 올린다
    (담당자 2026-12-11 "첨부된게 있으면 삭제 후 새로 첨부")."""
    folder = _folder(tmp_path, person=PERSON_FILES)
    plan = reattach.plan_for_folder(reattach.load_folder(str(folder), target="223"), "202408470003")
    frame = PeopleSheet()
    uploads: list[list[str]] = []
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, uploads))
    logs: list[str] = []
    report = reattach.run(object(), frame, plan, logs.append, ask=lambda m: False, wait=lambda s: None, dry_run=False,
                          req_cnt="223", state="보완요청")
    assert [r.label for r in report.results] == ["홍길동 (자료구조)", "홍길동 (자료구조실습)", "김철수 · 3번째 줄", "김철수 · 4번째 줄",
                                                  "이은", "이은지"]
    files = [[os.path.basename(f) for f in r.files] for r in report.results]
    assert files[0] == ["공문.pdf", "홍길동_자료구조 근무일지.pdf", "홍길동_재학증명서.pdf"]
    assert files[1] == ["공문.pdf", "홍길동_자료구조실습 근무일지.pdf", "홍길동_재학증명서.pdf"]
    assert files[2] == ["공문.pdf", "김철수(202400002)_신청서.pdf"]          # 동명이인 — 파일의 학번으로
    assert files[3] == ["공문.pdf", "202400003_통장사본.pdf"]              # 번호만 적힌 파일
    assert files[5] == ["공문.pdf", "이은지_신청서.pdf"] and files[4] == ["공문.pdf"]   # '이은' 줄에 '이은지' 서류가 붙지 않는다 — 공통증빙만
    assert report.results[4].status == "saved" and "공통증빙만" in report.results[4].note
    assert [r.sheet_row for r in report.results if r.status == "saved"] == [0, 1, 2, 3, 4, 5]
    assert report.saved == 6 and not report.stopped and not report.blocked
    # 읽는 동안에는 ○ 만 — 그다음 줄마다 ○ · 삭제 · 저장. 개별증빙이 없는 줄(4)도 옛 첨부를 지우고 공통증빙만
    reading, acting = frame.clicks[:6], frame.clicks[6:]
    assert reading == [f"○{n}" for n in range(6)]
    assert acting.count("삭제") == 6 and acting.count("저장:저장") == 6 and "○4" in acting
    assert frame.files[4] == ["공문.pdf"] and sorted(frame.files[5]) == ["공문.pdf", "이은지_신청서.pdf"]
    assert all("옛.pdf" not in f for f in frame.files.values())
    assert any("모르는사람_신청서.pdf" in note for note in report.notes)
    assert any("1개는 첨부를 지우고 공통증빙만" in note for note in report.notes) and not any("그대로" in note for note in report.notes)
    assert any(line.startswith("확인: 어느 줄의 것인지 모르는 개별증빙") for line in report.lines())
    # 읽기 단계의 기록에는 이름 · 학번을 남기지 않는다
    read_log = next(line for line in logs if "차례로 열어" in line)
    assert "홍길동" not in read_log and "2024" not in read_log and "읽은 줄 6" in read_log
    # 어느 줄 것인지 모르는 파일의 이름(사람 이름이 들어 있다)은 결과 창에만 — 실행 기록에는 수만
    assert any("모르는 개별증빙 1개" in line for line in logs) and not any("모르는사람" in line for line in logs)
    # [로그 보내기] 가 동명이인 줄의 이름표('── 김철수 · 3번째 줄 (')도 가린다
    from claim_downloader import share_log
    masked = share_log.mask_text("\n".join(logs))
    assert "김철수" not in masked and "홍길동" not in masked and "이은지" not in masked


def test_folder_run_without_person_files_puts_common_on_every_row(tmp_path, monkeypatch):
    folder = _folder(tmp_path, person=(), common=("공문.pdf", "명단.pdf"))
    plan = reattach.plan_for_folder(reattach.load_folder(str(folder), target="223"))
    frame = PeopleSheet(people=PEOPLE[:2])
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, plan, lambda m: None, wait=lambda s: None, dry_run=False)
    assert report.saved == 2 and all(sorted(f) == ["공문.pdf", "명단.pdf"] for f in frame.files.values())


def test_folder_run_leaves_a_row_with_nothing_to_attach(tmp_path, monkeypatch):
    """공통증빙이 없고 그 줄의 개별증빙도 없으면 지우기만 하게 되므로 그 줄은 그대로 — 개별증빙이 있는 줄만 바꾼다."""
    folder = _folder(tmp_path, person=("홍길동_재학증명서.pdf",), common=())
    plan = reattach.plan_for_folder(reattach.load_folder(str(folder), target="223"))
    frame = PeopleSheet(people=[PEOPLE[0], PEOPLE[2]])
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, plan, lambda m: None, wait=lambda s: None, dry_run=False)
    assert [r.status for r in report.results] == ["saved", "skipped"] and "그대로" in report.results[1].note
    assert frame.files[0] == ["홍길동_재학증명서.pdf"] and frame.files[1] == ["옛.pdf"]
    assert any("1개는 첨부를 지우지 않고 그대로" in note for note in report.notes)


def test_folder_run_leaves_a_row_it_could_not_read(tmp_path, monkeypatch):
    """줄을 열지 못하면(입력 칸이 안 채워짐) 누구의 줄인지 모르므로 그 줄은 그대로 — 읽기 단계에서 사람에게 묻지 않는다."""
    folder = _folder(tmp_path, person=("홍길동_자료구조 근무일지.pdf",))
    plan = reattach.plan_for_folder(reattach.load_folder(str(folder), target="223"))
    frame = PeopleSheet(people=PEOPLE[:2], opens=False)
    asked: list[str] = []
    report = reattach.run(object(), frame, plan, lambda m: None, ask=lambda m: asked.append(m) or False, wait=lambda s: None, dry_run=False)
    assert asked == [] and report.saved == 0 and all(r.status == "skipped" for r in report.results)
    assert all("열지 못해" in r.note for r in report.results) and "삭제" not in frame.clicks and not frame.saved


def test_folder_run_stops_while_reading(tmp_path, monkeypatch):
    folder = _folder(tmp_path, person=("홍길동_재학증명서.pdf",))
    plan = reattach.plan_for_folder(reattach.load_folder(str(folder), target="223"))
    frame = PeopleSheet(people=PEOPLE[:2])
    calls = iter([False, True, True, True])
    report = reattach.run(object(), frame, plan, lambda m: None, wait=lambda s: None, dry_run=False, should_stop=lambda: next(calls))
    assert report.stopped and "아무것도 바꾸지 않았습니다" in report.blocked and not frame.saved and "삭제" not in frame.clicks


def test_open_saved_sheet_by_number_and_lists_open_sheets_when_missing(monkeypatch):
    rows = [{"seq": "223", "cont": HEAD, "state": "보완요청", "amt": "1"},
            {"seq": "224", "cont": "09_정수기 임차료(9월)", "state": "임시저장", "amt": "1"},
            {"seq": "225", "cont": "07_다른 것", "state": "승인", "amt": "1"}]
    calls, form_frame = _patch_list(monkeypatch, rows, seq="223")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "", lambda m: None, lambda s: None, seq="223")
    assert frame is form_frame and row["seq"] == "223" and why == "" and calls == ["줄:223", "상세조회"]
    # 승인된 번호는 열지 않는다
    calls, _f = _patch_list(monkeypatch, rows, seq="225")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "", lambda m: None, lambda s: None, seq="225")
    assert frame is None and "결의번호 225 청구서가 있지만" in why and calls == []
    # 없는 번호 · 없는 대표적요 — 이 과제의 임시저장 · 보완요청 청구서를 까닭에 적는다(무엇을 적어야 하는지)
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "", lambda m: None, lambda s: None, seq="999")
    assert frame is None and "결의번호 999 청구서가 없습니다" in why and "결의번호 223" in why and "결의번호 224" in why and "225" not in why
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "없는 적요", lambda m: None, lambda s: None)
    assert "청구서가 없습니다" in why and "09_정수기 임차료(9월)" in why


def test_session_passes_the_number(monkeypatch, tmp_path):
    from claim_downloader import session as session_mod
    from claim_downloader import settings as settings_mod
    from claim_downloader.claims import form as form_mod
    s = session_mod.ErpSession(lambda m: None, lambda m: True, should_stop=lambda: False, process=lambda *a: None,
                               load_settings=lambda: settings_mod.Settings(project_no="202408470003"))
    s.page = type("P", (), {"context": object()})()
    monkeypatch.setattr(type(s), "browser_open", property(lambda self: True))
    monkeypatch.setattr(form_mod, "wait_for_form", lambda ctx, tries=12, log=None, **kw: (None, None))
    monkeypatch.setattr(s, "_typed_sheet", lambda f: [])
    seen = {}

    def fake_open(ctx, project, summary, log, wait, states=(), seq=""):
        seen.update(project=project, summary=summary, seq=seq)
        return None, None, {}, "과제 1 의 결의서내역(0건)에 결의번호 223 청구서가 없습니다"
    monkeypatch.setattr(navigate, "open_saved_sheet", fake_open)
    folder = _folder(tmp_path, person=("가나다.pdf",))
    plan = reattach.plan_for_folder(reattach.load_folder(str(folder), target="223"), "202408470003")
    report = s.reattach_files(plan, dry_run=False, ask=lambda m: True, on_row=lambda *a: None)
    assert seen == {"project": "202408470003", "summary": "", "seq": "223"} and "청구서가 없습니다" in report.blocked


# ── 화면 ─────────────────────────────────────────────────────────────
def test_kinds_offer_the_reattach_card():
    assert [k.name for k in kinds.KINDS][-1] == "첨부만 다시 올리기"
    assert kinds.resolve(kinds.REATTACH) == kinds.REATTACH and not kinds.uses_roster(kinds.REATTACH)


def test_claim_page_reattach_card(tmp_path, monkeypatch):
    """① 의 넷째 카드 '첨부만 다시 올리기' 로 폴더를 넣으면 오른쪽 칸이 ERP 청구서 칸 + 공통 · 개별증빙 목록이 되고, 청구서를 적어야 큰 단추가 켜진다.
    '미리 보기만' 이면 브라우저 없이 묶음 표, 풀면 브라우저를 열어야 한다. 옛 '할 일' 칸은 없다."""
    from test_log_button import _close, _qt_app, _wait  # noqa: F401
    app = _qt_app()
    from claim_downloader.ui.pages import claim as claim_page
    from claim_downloader.ui.worker import SessionWorker

    folder = _folder(tmp_path, name="보완요청 9월", person=("홍길동_근무일지.pdf", "홍길동_재학증명서.pdf", "김철수_신청서.pdf"))
    worker = SessionWorker()
    page = claim_page.ClaimPage(worker=worker)
    shown: list[dict] = []
    started: list[tuple] = []
    monkeypatch.setattr(claim_page, "show_report", lambda parent, **kw: shown.append(kw) or True)
    monkeypatch.setattr(worker, "reattach_files", lambda plan, dry_run=True: started.append((plan, dry_run)))
    try:
        assert set(page.kind_cards) == {kinds.SCHOLARSHIP, kinds.INNOVATION, kinds.CARD, kinds.REATTACH}
        assert not hasattr(page, "row_action")
        page._choose_kind(kinds.REATTACH)
        assert page.add_folder(str(folder))
        assert page._kinds == [kinds.REATTACH] and page._folder_sets[0] is not None
        page.table.selectRow(0)
        app.processEvents()
        assert page.form_stack.currentWidget() is page.reattach_scroll
        assert page.reattach_panel.table.rowCount() == 3                  # 공통증빙 · 김철수 · 홍길동
        assert page.reattach_panel.target.text() == "" and page.reattach_panel.problems.isVisibleTo(page)
        assert page._status == ["problem"] and not page.fill_button.isEnabled()
        assert page.fill_button.text().startswith("미리 보기 (첨부 · 공통 1 · 개별 3개)")
        assert page.step_put.title.text().startswith("첨부만 다시 올리세요")
        # 결의번호를 적으면 켜진다 — 표의 적요 칸에도
        page.reattach_panel.target.setText("223")
        page.reattach_panel.target.textEdited.emit("223")
        assert page._status == ["read"] and page.fill_button.isEnabled() and "결의번호 223" in page.reattach_panel.target_note.text()
        assert page.table.item(0, claim_page.COL_SUMMARY).text() == "결의번호 223"
        page._fill()
        assert started and started[0][1] is True and started[0][0].mode == reattach.FOLDER and started[0][0].seq == "223"
        # 미리 보기 결과 창 — 묶음마다 한 줄
        report = reattach.run(None, None, started[0][0], lambda m: None, dry_run=True)
        page._erp_row = 0
        page._on_reattach_done(report)
        assert shown and [r.cells[1] for r in shown[-1]["rows"]] == ["김철수", "홍길동"] and "이름 · 학번 · 사번" in shown[-1]["heading"]
        # 실제로 하려면 브라우저가 열려 있어야 한다
        page.dry_run.setChecked(False)
        assert page.fill_button.text().startswith("첨부만 다시 올리기 (") and not page.fill_button.isEnabled()
        page._on_browser_opened()
        page._sync_buttons()
        assert page.fill_button.isEnabled()
        page._fill()
        assert len(started) == 2 and started[1][1] is False and page._erp_running and page.reattach_panel.target.isReadOnly()
        # 결과 — 확인할 것(어느 줄 것인지 모르는 개별증빙)이 결과 창에
        done = reattach.ReattachReport(dry_run=False, plan=started[1][0], notes=["어느 줄의 것인지 모르는 개별증빙 1개는 붙이지 않았습니다"])
        done.results = [reattach.RowResult(0, "홍길동", status="saved")]
        page._on_reattach_done(done)
        assert not page._erp_running and not page.reattach_panel.target.isReadOnly()
        assert any("모르는 개별증빙" in str(n) for n in shown[-1]["notes"]) and page._status == ["saved"]
        # [다시 읽기] 는 적은 청구서를 그대로 둔다
        (folder / "개별증빙" / "이은지_신청서.pdf").write_bytes(b"%PDF")
        page._reload_reattach()
        assert page._folder_sets[0].target == "223" and len(page._folder_sets[0].person) == 4
        # 종류를 바꾸면 그 종류의 칸으로
        page.row_kind.setCurrentIndex(page.row_kind.findData(kinds.SCHOLARSHIP))
        assert page._kinds == [kinds.SCHOLARSHIP] and page._folder_sets == [None]
        assert page.form_stack.currentWidget() is page.scholarship_scroll
    finally:
        _close(page)
        app.processEvents()
