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
    asked: list[tuple[str, list[str]]] = []

    def ask(message: str) -> bool:
        asked.append((message, list(frame.clicks)))
        return "어느 청구내역 줄의 것인지" in message       # 어느 줄 것인지 모르는 파일 — 그 파일 없이 이어 간다

    report = reattach.run(object(), frame, plan, logs.append, ask=ask, wait=lambda s: None, dry_run=False,
                          req_cnt="223", state="보완요청")
    # 지우기 전에 한 번 묻는다 — 그때는 줄을 읽기만 했다(○ 뿐), 파일 이름은 노란 띠에만
    assert len(asked) == 1 and "모르는사람_신청서.pdf" in asked[0][0] and all(c.startswith("○") for c in asked[0][1])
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


# ── 미리 보기와 실제가 같게(담당자 2026-12-11 "미리보기랑 실제 첨부된 파일이 다릅니다") ──────────────────
TRIP = "출장비 지급(26.11.17-21. 시험 출장)"
TRAVELERS = [(f"출장기간 : 2026-11-17 ~ 2026-11-21/ 출장지 : 가나/ 목적 : 다라", nm, no, "100,000")
             for nm, no in (("김동현", "952101"), ("김민숙", "952130"), ("방석훈", "952140"), ("방주희", "952150"))]
TRIP_FILES = ("김동현 국내 출장신청서.pdf", "김동현 출장증빙_26.11.18-20_2.pdf",
              "김민숙 국내 출장신청서(방주희 외,11_17~21).pdf", "김민숙 출장증빙_26.11.17-21.pdf",
              "방석훈 국내 출장신청서(방주희 외,11_17~21).pdf", "방석훈 출장증빙_26.11.17-21.pdf",
              "방주희 국내 출장신청서(방주희 외,11_17~21).pdf", "방주희 출장증빙_26.11.17-21.pdf")


def test_two_names_in_a_file_name_go_to_the_name_at_the_front(tmp_path):
    """'김민숙 국내 출장신청서(방주희 외,…).pdf' 는 김민숙 것 — 전에는 두 사람에 걸려 어느 줄에도 붙지 않았고 옛 첨부만 지워졌다."""
    people = [roster.Person(nm, no) for _t, nm, no, _a in TRAVELERS]
    files = [str(tmp_path / f) for f in TRIP_FILES]
    assigned, unmatched = scholarship.assign_person_files(files, str(tmp_path), people)
    assert unmatched == []
    assert {k: [os.path.basename(f) for f in v] for k, v in assigned.items()} == {
        0: list(TRIP_FILES[0:2]), 1: list(TRIP_FILES[2:4]), 2: list(TRIP_FILES[4:6]), 3: list(TRIP_FILES[6:8])}
    # 차례 번호가 앞에 붙어도 · 하위 폴더 이름이 맨 앞이어도 · '이은' 과 '이은지' 는 긴 이름
    more = [roster.Person("이은", "202400004"), roster.Person("이은지", "202400005")]
    cases = {"01_김민숙 신청서(방주희 외).pdf": 1, "김민숙/출장신청서(방주희 외).pdf": 1, "(2) 이은지_신청서(이은 대리).pdf": 5}
    for name, owner in cases.items():
        got, left = scholarship.assign_person_files([str(tmp_path / name)], str(tmp_path), people + more)
        assert list(got) == [owner] and left == [], name
    # 맨 앞에 이름이 없거나 · 칸마다 맨 앞의 이름이 다르면 정하지 않는다(사람이 정한다)
    for name in ("출장신청서(김민숙, 방주희).pdf", "김민숙/방주희 출장신청서.pdf"):
        got, left = scholarship.assign_person_files([str(tmp_path / name)], str(tmp_path), people)
        assert got == {} and len(left) == 1, name


def test_preview_groups_follow_the_same_rule_as_the_real_split(tmp_path):
    """③ 의 미리 보기 묶음과 ERP 에서 실제로 나누는 것이 같다 — 이름이 둘이면 맨 앞, 맨 앞이 서류 낱말이면 경로 안의 이름."""
    folder = _folder(tmp_path, person=TRIP_FILES + ("근무일지_김동현.pdf", "02_방석훈 사진.pdf"))
    fs = reattach.load_folder(str(folder), target="223")
    groups = {label: sorted(os.path.basename(f) for f in files) for label, files in fs.groups()}
    assert set(groups) == {"김동현", "김민숙", "방석훈", "방주희"}
    assert groups["김민숙"] == sorted(TRIP_FILES[2:4]) and "근무일지_김동현.pdf" in groups["김동현"]
    assert "02_방석훈 사진.pdf" in groups["방석훈"]
    people = [roster.Person(nm, no) for _t, nm, no, _a in TRAVELERS]
    assigned, unmatched = scholarship.assign_person_files(fs.person, fs.person_base, people)
    assert unmatched == []
    assert {people[k].name: sorted(os.path.basename(f) for f in v) for k, v in assigned.items()} == groups


# 담당자 2026-12-14 그림 — (나)형 TA 개별증빙 51개가 '지원신청]' · '지원금' 두 묶음으로만 보였다. 이름 · 학번 · 과목은 바꾼 본뜸
TA_FILES = ("2026-133 [지원신청] 근로장학금 지출자료(자료구조)_(가나다_202630307).pdf",
            "2026-134 [지원신청] 근로장학금 지출자료(운영체제)_(라마바_202416354).pdf",
            "2026-135 [지원신청] 근로장학금 지출자료(데이터보안개론)_(사아자_202012245).pdf",
            "2026-136 [지원신청] 근로장학금 지출자료(첨단ICT 기술이해)_(사아자_202012245).pdf",
            "2026-137 [지원신청] 근로장학금 지출자료(데이터활용개론)_(카타파하예브 거너더_202516324).pdf",
            "2026-138 [지원금] 신청서_(가나다_202630307).pdf")


def test_preview_groups_read_name_number_pairs_not_bracket_heads(tmp_path):
    """명단 없이 파일 이름만으로 — '[지원신청]' 같은 대괄호 머리말 · 서류 낱말은 이름이 아니고 '(이름_학번)' 짝이 사람. 외국인 이름은 띄어 써도 하나,
    번호만 있는 파일은 번호로, 날짜 꼴 숫자 · 이름 없는 파일은 맨 끝 '누구 것인지 모름'."""
    extra = ("202400003_통장사본.pdf", "신청서 202400009.pdf", "20261120_명단.pdf", "홍길동_근무일지.pdf", "근무일지_홍길동.pdf")
    folder = _folder(tmp_path, name="11월", person=TA_FILES + extra)
    fs = reattach.load_folder(str(folder), target="223")
    groups = {label: sorted(os.path.basename(f) for f in files) for label, files in fs.groups()}
    assert set(groups) == {"가나다", "라마바", "사아자", "카타파하예브 거너더", "202400003", "202400009", "홍길동", reattach.UNKNOWN_GROUP}
    assert groups["가나다"] == sorted([TA_FILES[0], TA_FILES[5]]) and groups["사아자"] == sorted(TA_FILES[2:4])
    assert groups[reattach.UNKNOWN_GROUP] == ["20261120_명단.pdf"] and fs.groups()[-1][0] == reattach.UNKNOWN_GROUP
    assert not any("지원" in label for label in groups)


TA_PEOPLE = [("가나다", 202630307, "자료구조"), ("라마바", 202416354, "운영체제"), ("사아자", 202012245, "데이터보안개론"),
             ("사아자", 202012245, "첨단ICT 기술이해"), ("카타파하에브 거너더", 202516324, "데이터활용개론")]


def _ta_roster(folder, wb_people=TA_PEOPLE):
    """(나)형 TA 명단 엑셀 — 연번 · 이름 · 학번 · 강좌명 · 은행 · 계좌 · 산출내역(가짜 값)."""
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["B2"] = "2026년도 11월 (나)형 근로장학금 지급내역"
    for col, text in zip("BCDEFG", ("연번", "이   름", "학   번", "강좌명", "은행", "계   좌")):
        ws[f"{col}3"] = text
    ws["H3"], ws["H4"], ws["I4"], ws["J4"] = "산출내역", "단가(A)", "시간(B)", "금액(C=A*B)"
    for i, (name, no, course) in enumerate(wb_people):
        for col, value in zip("BCDEFGHIJ", (i + 1, name, no, course, "국민", "111-11-1111", 20000, "15", 300000)):
            ws[f"{col}{5 + i}"] = value
    ws[f"B{5 + len(wb_people)}"], ws[f"J{5 + len(wb_people)}"] = "합   계", 300000 * len(wb_people)
    wb.save(folder / "2026학년도 (나)형 근로장학금 지급내역.xlsx")


def test_preview_groups_use_the_roster_and_match_the_real_split(tmp_path):
    """폴더에 명단 엑셀이 있으면 그 이름 · 학번으로 묶는다 — 파일의 외국인 이름 표기가 달라도 학번으로, 한 학생의 두 과목은 교과목마다
    (담당자 2026-12-14 "ERP 에서 교과목별로도 따로 입력"). ERP 에서 같은 사람들(소득자 이름 · 학번 · 과목)을 읽었을 때의 실제 나눔과 묶음이 같다."""
    folder = _folder(tmp_path, name="11월", person=TA_FILES)
    wb_people = TA_PEOPLE
    _ta_roster(folder)
    fs = reattach.load_folder(str(folder))
    assert fs.target.startswith("02_2026년도 11월 (나)형 근로장학금") and len(fs.known) == 5 and not fs.notes()
    groups = {label: sorted(os.path.basename(f) for f in files) for label, files in fs.groups()}
    assert groups == {"가나다": sorted([TA_FILES[0], TA_FILES[5]]), "라마바": [TA_FILES[1]], "사아자 · 데이터보안개론": [TA_FILES[2]],
                      "사아자 · 첨단ICT 기술이해": [TA_FILES[3]], "카타파하에브 거너더": [TA_FILES[4]]}
    assert [label for label, _f in fs.groups()].index("사아자 · 데이터보안개론") + 1 == \
        [label for label, _f in fs.groups()].index("사아자 · 첨단ICT 기술이해")          # 한 학생의 교과목 묶음은 붙여서
    people = [roster.Person(name, str(no), course=course) for name, no, course in wb_people]
    assigned, unmatched = scholarship.assign_person_files(fs.person, fs.person_base, people)
    assert unmatched == [] and [os.path.basename(f) for f in assigned[2]] == [TA_FILES[2]] and [os.path.basename(f) for f in assigned[3]] == [TA_FILES[3]]


# 같은 TA 꼴인데 교과목 이름이 명단 · ERP 적요와 다른 파일('첨단ICT 기술이해' ↔ 'ICT 기술이해')과 교과목 없는 개인 서류
TA_ODD = "2026-139 [지원신청] 근로장학금 지출자료(ICT 기술이해)_(사아자_202012245).pdf"
TA_OWN = "사아자_통장사본.pdf"
HEAD11 = "02_2026년도 11월 (나)형 근로장학금"
TA_ERP = [(f"{HEAD11}(가나다_자료구조)", "가나다", "202630307", "300,000"),
          (f"{HEAD11}(사아자_데이터보안개론)", "사아자", "202012245", "300,000"),
          (f"{HEAD11}(사아자_첨단ICT 기술이해)", "사아자", "202012245", "300,000"),
          (f"{HEAD11}(라마바_운영체제)", "라마바", "202416354", "300,000")]


def test_ta_course_file_with_an_unknown_course_is_not_put_on_every_course_row(tmp_path):
    """담당자 2026-12-14: "ta 근로장학금은 한사람이 여러개의 교과목을 맡는 경우도 있습니다 … erp에서 교과목별로도 따로 입력하기 때문에
    구분해서 증빙 업로드". 교과목 줄이 여럿인 학생의 교과목 증빙인데 교과목 이름이 다르면(폴더 파일 이름의 교과목 자리에 다른 글자) 아무 줄에도
    붙이지 않고 까닭을 남긴다 — 전에는 그 학생의 모든 교과목 줄에 붙었다. 교과목 없는 개인 서류는 전처럼 모든 교과목 줄에."""
    people = [roster.Person(name, str(no), course=course) for name, no, course in TA_PEOPLE]
    files = [str(tmp_path / f) for f in (*TA_FILES[:4], TA_ODD, TA_OWN)]
    why: dict = {}
    assigned, unmatched = scholarship.assign_person_files(files, str(tmp_path), people, why=why)
    assert unmatched == [files[4]] and "사아자" in why[files[4]] and "데이터보안개론 · 첨단ICT 기술이해" in why[files[4]]
    assert assigned[2] == [files[2], files[5]] and assigned[3] == [files[3], files[5]]
    # 다른 학생의 교과목 이름이 든 파일도 그 학생의 교과목 증빙이 아니다
    other = str(tmp_path / "사아자_운영체제 근무일지.pdf")
    _a, left = scholarship.assign_person_files([other], str(tmp_path), people)
    assert left == [other]
    # 꼴이 한 파일뿐이면(교과목 자리가 정해지지 않으면) 개인 서류로 본다 — 전과 같다
    alone = [str(tmp_path / "사아자_데이터보안개론 근무일지.pdf"), str(tmp_path / "사아자_추가 근무일지.pdf")]
    got, left = scholarship.assign_person_files(alone, str(tmp_path), people)
    assert left == [] and got[3] == [alone[1]]


def test_preview_and_real_run_split_ta_files_per_course(tmp_path, monkeypatch):
    """미리 보기는 명단의 강좌명으로 교과목마다 묶고, 교과목을 모르는 증빙은 따로(확인할 것). 실제로는 ERP 청구내역 줄마다 적요의 교과목으로 —
    교과목을 모르는 파일은 지우기 전에 까닭과 함께 묻고, 이어 가면 그 파일 없이 교과목마다 제 증빙 + 개인 서류."""
    folder = _folder(tmp_path, name="11월", person=(*TA_FILES[:4], TA_ODD, TA_OWN))
    _ta_roster(folder)
    fs = reattach.load_folder(str(folder), target="223")
    groups = {label: sorted(os.path.basename(f) for f in files) for label, files in fs.groups()}
    assert groups["사아자 · 데이터보안개론"] == [TA_FILES[2]] and groups["사아자 · 첨단ICT 기술이해"] == [TA_FILES[3]]
    assert groups["사아자 · 모든 교과목 줄"] == [TA_OWN] and groups["사아자 · 어느 교과목인지 모름"] == [TA_ODD]
    assert len(fs.notes()) == 1 and "교과목" in fs.notes()[0]
    plan = reattach.plan_for_folder(fs)
    assert not plan.problems and plan.notes == fs.notes() and plan.known_courses == [c for _n, _no, c in TA_PEOPLE]
    assert any(r.note and r.label == "사아자 · 어느 교과목인지 모름" for r in plan.rows)
    frame = PeopleSheet(people=TA_ERP)
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    logs: list[str] = []
    asked: list[str] = []
    report = reattach.run(object(), frame, plan, logs.append, ask=lambda m: asked.append(m) or True, wait=lambda s: None,
                          dry_run=False)
    assert len(asked) == 1 and TA_ODD in asked[0] and "데이터보안개론 · 첨단ICT 기술이해" in asked[0]
    assert report.saved == 4
    assert sorted(frame.files[1]) == sorted(["공문.pdf", TA_FILES[2], TA_OWN])
    assert sorted(frame.files[2]) == sorted(["공문.pdf", TA_FILES[3], TA_OWN])
    assert sorted(frame.files[0]) == sorted(["공문.pdf", TA_FILES[0]]) and sorted(frame.files[3]) == sorted(["공문.pdf", TA_FILES[1]])
    assert not any(TA_ODD in f for files in frame.files.values() for f in files)
    assert any("교과목" in note for note in report.notes)
    assert not any("2026-139" in line or "통장사본" in line for line in logs)    # 파일 이름(사람 이름이 든)은 노란 띠 · 결과 창에만


def test_scholarship_job_does_not_put_an_unknown_course_file_on_every_row(tmp_path):
    """장학금 넣기(명단 청구)도 같은 규칙 — 교과목을 모르는 증빙은 '확인할 것' 에 까닭과 함께, 어느 줄에도 붙이지 않는다."""
    folder = _folder(tmp_path, name="11월", person=(*TA_FILES[:4], TA_ODD, TA_OWN))
    _ta_roster(folder)
    job = scholarship.load_job(str(folder))
    assert [os.path.basename(f) for f in job.unmatched] == [TA_ODD] and job.unmatched_why
    assert any("교과목" in str(p) and "강좌명" in checks_todo(p) for p in job.problems())
    assert [os.path.basename(f) for f in job.files_for(2)] == ["공문.pdf", TA_FILES[2], TA_OWN]


def checks_todo(note) -> str:
    return getattr(note, "todo", "") or ""


def test_folder_run_puts_the_front_name_file_on_that_row_without_asking(tmp_path, monkeypatch):
    folder = _folder(tmp_path, name=TRIP, person=TRIP_FILES, common=(f"{TRIP}.pdf",))
    plan = reattach.plan_for_folder(reattach.load_folder(str(folder), target="223"))
    frame = PeopleSheet(people=TRAVELERS)
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    asked: list[str] = []
    report = reattach.run(object(), frame, plan, lambda m: None, ask=lambda m: asked.append(m) or False, wait=lambda s: None,
                          dry_run=False)
    assert asked == [] and report.saved == 4 and not report.notes
    assert sorted(frame.files[1]) == sorted([f"{TRIP}.pdf", *TRIP_FILES[2:4]])


def test_folder_run_asks_before_deleting_when_a_file_fits_no_row(tmp_path, monkeypatch):
    """어느 줄의 것인지 모르는 개별증빙이 있으면 지우기 전에 묻는다 — [멈추기] 면 ERP 에서 아무것도 바꾸지 않는다."""
    folder = _folder(tmp_path, person=("홍길동_자료구조 근무일지.pdf", "출장신청서(홍길동, 김철수).pdf"))
    plan = reattach.plan_for_folder(reattach.load_folder(str(folder), target="223"))
    frame = PeopleSheet(people=[PEOPLE[0], PEOPLE[2]])
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    logs: list[str] = []
    asked: list[str] = []
    report = reattach.run(object(), frame, plan, logs.append, ask=lambda m: asked.append(m) or False, wait=lambda s: None,
                          dry_run=False)
    assert len(asked) == 1 and "출장신청서(홍길동, 김철수).pdf" in asked[0] and "아무것도 바꾸지 않았습니다" in asked[0]
    assert report.stopped and report.saved == 0 and "아무것도 바꾸지 않았습니다" in report.blocked
    assert "삭제" not in frame.clicks and not frame.saved and frame.files[0] == ["옛.pdf"] and frame.files[1] == ["옛.pdf"]
    assert all(r.status == "waiting" for r in report.results)
    assert not any("홍길동" in line or "김철수" in line for line in logs)     # 파일 이름(사람 이름)은 노란 띠에만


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
        # ERP 청구서 칸이 좁은 스크롤 칸 안에 가려지지 않는다 — 칸 · 안내 · 묶음 표 머리글과 줄까지 보이는 높이(담당자 2026-12-14)
        panel = page.reattach_panel
        least = panel.target_field.sizeHint().height() + panel.table.horizontalHeader().sizeHint().height() + panel.table.verticalHeader().defaultSectionSize()
        assert page.reattach_scroll.minimumHeight() >= least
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
        # 실패한 줄 · 이미 올린 줄(2026-12-14) — 결과 창 머리 · 상태 줄에 수, 다시 누르면 실패한 줄만이라는 안내.
        # [올린 줄도 다시 올리기] 는 계획에 실리고, 한 번 하고 나면 저절로 꺼진다
        assert not page.reattach_panel.redo_all()
        page.reattach_panel.set_redo(True)
        page._fill()
        assert started[-1][0].redo is True and not page.reattach_panel.redo_box.isEnabled()
        mixed = reattach.ReattachReport(dry_run=False, plan=started[-1][0], req_cnt="223")
        mixed.results = [reattach.RowResult(0, "홍길동", status="done", note="이미 올림(12-14 15:00) — 폴더 파일이 그대로라 건너뜀"),
                         reattach.RowResult(1, "김철수", status="failed", note="[저장]: Database 오류 (3번 해 봄)"),
                         reattach.RowResult(2, "이은지", status="saved")]
        page._on_reattach_done(mixed)
        assert "이미 올림 1" in shown[-1]["heading"] and "실패 1" in shown[-1]["heading"] and "멈춤" not in shown[-1]["heading"]
        assert reattach.RERUN_NOTE in shown[-1]["notes"] and page._status == ["problem"]
        assert page.state_pill.text() == "일부 실패" and "실패한 줄만" in page._guide
        assert [r.status for r in shown[-1]["rows"]][:2] == ["이미 올림", "실패"]
        assert not page.reattach_panel.redo_all() and page.reattach_panel.redo_box.isEnabled()
        # 모두 이미 올린 줄이면 '한 줄도 안 됨' 이 아니다
        page._fill()
        all_done = reattach.ReattachReport(dry_run=False, plan=started[-1][0])
        all_done.results = [reattach.RowResult(0, "홍길동", status="done")]
        page._on_reattach_done(all_done)
        assert page.state_pill.text() == "첨부 다시 올림" and "이미 올린 1줄" in page._guide and page._status == ["saved"]
        # [다시 읽기] 는 적은 청구서를 그대로 둔다
        (folder / "개별증빙" / "이은지_신청서.pdf").write_bytes(b"%PDF")
        page._reload_reattach()
        assert page._folder_sets[0].target == "223" and len(page._folder_sets[0].person) == 4
        # 종류를 바꾸면 그 종류의 칸으로
        page.row_kind.setCurrentIndex(page.row_kind.findData(kinds.SCHOLARSHIP))
        assert page._kinds == [kinds.SCHOLARSHIP] and page._folder_sets == [None]
        assert page.form_stack.currentWidget() is page.scholarship_scroll
        assert page.reattach_scroll.minimumHeight() == 0                   # 다른 종류에서는 높이를 풀어 둔다
    finally:
        _close(page)
        app.processEvents()
