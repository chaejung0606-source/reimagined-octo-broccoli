"""카드청구 넣기 준비물 — 회의록 표(참석자 · 시각 · 내용) · 참여연구원 명단 · 참석자 나누기 · 계획 · 이 청구서인지 · 기록.

담당자 규칙(2026-10-20): 회의록의 소속이 비었거나 · 강원대학교 · 학과명이면 참여인력이나 내부참석자, 그 밖의 소속은 외부참석자.
회의비 · 물품 줄 적요 앞 `NN_` 은 건별 공문의 비목. 실명 · 직번은 없다 — 모양만 같은 가짜 값이다.
ERP 화면을 실제로 누르는 흐름은 모의 카드청구 화면 + Chromium 으로 확인했다(CLAUDE.md 19절).
"""
from __future__ import annotations

import datetime as dt
import os

import openpyxl
import pytest

from claim_downloader.claims import attendees, card, card_erp, idnums, participants, payee
from claim_downloader.claims.form import STATE_JS
from claim_downloader.minutes.docx import build_docx
from claim_downloader.minutes.hwpx import build_hwpx

from test_card import RECEIPT, make_goods, minutes_data, reader, touch

D = dt.date

PDF_TEXT = """참여연구원 현황표
과제번호 202400000000 사업명 가짜사업
연구책임자 성명 김책임 소속 가나다학과
당해사업비 1,000,000 당해연구기간 2026-03-01 ~ 2027-02-28
성명 소속 역할 직급 학위과정 소득구분 지급비목 지급구분
참여시작일 참여종료일 개월 계상률 월지급액 총지급액 지급방법
김책임 가나다학과 책임연구원 교수 박사과정졸업
(100001) 0.00 0.00 % 0 0
이연구 산학협력단_근로
장학생 공동연구원 연구원 석사과정졸업 근로소득 인건비 현금
(900001) 2026-08-01 2027-02-28 7.00 100.00 % 1,000 7,000 계좌입금
박학생
데이터보안·활용혁
신융합대학사업단 보조연구원 연구원 대학(교)졸업
1/4
(202600001) 2026-04-01 2027-02-28 11.00 100.00 % 1,000 11,000 계좌입금
최긴번 가나다학 보조연구원 대학원생(석사) 석사과정재학
(2024000000001)
0.00 0.00 % 0 0
합계(미지급,현물 제외) 18,000
2/4"""


# ── 참여연구원 명단 ────────────────────────────────────────────────
def test_participant_pdf_two_lines_per_person_even_across_pages():
    """한 사람이 두 줄(윗줄 이름 · 소속 …, 아랫줄 (직번) …). 소속이 꺾이거나 쪽이 바뀌어도, 직번이 6 · 9 · 13자리여도."""
    got = participants.read_pdf_text(PDF_TEXT)
    assert [(m.name, m.emp_no) for m in got] == [("김책임", "100001"), ("이연구", "900001"), ("박학생", "202600001"),
                                                 ("최긴번", "2024000000001")]
    assert got[0].dept == "가나다학과" and got[1].dept == "산학협력단_근로"


def test_participant_xlsx_name_then_emp_no_row(tmp_path):
    """ERP 출력 엑셀(Prn_PrjPartInfo.xlsx, 14절): A열 윗줄 이름 · B열 소속, 아랫줄 A열 '(직번)'."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A9"], ws["B9"] = "성명\n(직번)", "소속"
    ws["A11"], ws["B11"], ws["E11"] = "김책임", "가나다학과", "책임연구원"
    ws["A12"], ws["B12"] = "(100001)", None
    ws["A13"], ws["B13"] = "이연구", "산학협력단_근로장학생"
    ws["A14"], ws["B14"] = "(900001)", "2026-08-01"
    path = tmp_path / "Prn_PrjPartInfo.xlsx"
    wb.save(path)
    got = participants.read(str(path))
    assert [(m.name, m.emp_no, m.dept) for m in got] == [("김책임", "100001", "가나다학과"), ("이연구", "900001", "산학협력단_근로장학생")]
    assert participants.find_file("", str(tmp_path)) == str(path)              # 설정이 비면 폴더에서 찾는다
    assert participants.find_file(str(path)) == str(path)


def test_attendee_rule_name_then_number_then_external():
    """담당자 2026-12-18 차례 — 이름과 학번 · 사번만 본다: ① 이름이 참여인력 명단에 있으면 참여인력 ② 회의록 명단에 학번 · 사번이 있으면 내부참석자
    ③ 둘 다 아니면 외부참석자(소속 · 이름). 소속으로 가르지 않는다(학교 밖 소속의 같은 이름은 참여인력으로 넣고 확인할 것만). is_internal_org 는 그대로."""
    for org in ("", "강원대학교", "강원대 AI융합학과", "컴퓨터공학과", "정보보호학", "데이터보안·활용혁신융합대학사업단", "산학협력단", "공과대학",
                "데이터보안활용사업단", "데이터 보안 · 활용 사업단", "데이터보안활용혁신융합대학사업단(COSS)", "COSS 사업단", "coss", "혁신융합대학",
                "컴퓨터공학과(석사)", "Kangwon National University"):
        assert participants.is_internal_org(org), org
    for org in ("한림대학교", "(주)가나다", "가나다 주식회사", "한국가나다재단", "춘천시청", "한국전자통신연구원", "한림대학교 데이터보안연구소"):
        assert not participants.is_internal_org(org), org
    members = [participants.Member("김책임", "100001"), participants.Member("이연구", "900001"), participants.Member("이연구", "900002")]
    got = participants.classify([("강원대학교", "김책임"), ("", "홍길동"), ("한림대학교", "김책임"), ("가나다학과", "이연구"),
                                 ("가나다학과", "박학생"), ("가나다학과", "최학생"), ("한림대학교", "정외부")], members,
                                {"박학생": "202400001", "최학생": "202400002", "이연구": "900002"}, {}, side=["최학생"])
    assert [(a.kind, a.emp_no, a.org) for a in got] == [
        ("part", "100001", "강원대학교"), ("external", "", participants.NO_ORG), ("part", "100001", "한림대학교"),
        ("part", "900002", "가나다학과"), ("internal", "202400001", "가나다학과"), ("external", "", "가나다학과"), ("external", "", "한림대학교")]
    assert not got[0].hint and "소속이 없어" in got[1].hint and "동명이인" in got[2].hint
    # 다른 서류(서명부 · 신청 엑셀)에서 찾은 번호로는 등록하지 않는다 — 알리기만
    assert "다른 서류" in got[5].hint and "202400002" in got[5].hint
    assert participants.classify([("", "이연구")], members)[0].note.startswith("참여인력 명단에 같은 이름이 2명")
    # 회의록이 없는 회의비(결과보고 · 서명부 명단) — 번호 없는 학교 사람은 이름으로 찾는다(학교 밖 소속은 그대로 외부)
    stand = participants.classify([("", "홍길동"), ("가나다학과", "최학생"), ("한림대학교", "정외부")], members, stand_in=True)
    assert [(a.kind, a.by_name) for a in stand] == [("internal", True), ("internal", True), ("external", False)]


def test_participant_list_review_file(tmp_path, isolated_home):
    """담당자 2026-12-18 "참여인력 명단 제가 다시 검토할 수 있게 파일을 주세요" — 앱이 쓰는 명단(ERP 목록 + 명단 파일)을 엑셀로."""
    from openpyxl import load_workbook
    assert participants.review_rows() == []
    participants.remember_list("202408470003", [{"k_EMP_NM": "가 나", "k_EMP_NO": "012345", "k_BLNG_DEPT_NM": "사업단"}])
    out = tmp_path / participants.review_name()
    assert participants.export_review(str(out), project_names={"202408470003": "2026년도 사업비"}) == 1
    sheet = load_workbook(out).active
    assert [c.value for c in sheet[1]] == list(participants.REVIEW_HEAD)
    row = [c.value for c in sheet[2]]
    assert row[:5] == ["202408470003", "2026년도 사업비", "가나", "012345", "사업단"] and row[5] == participants.PART_LIST_LABEL


# ── 회의록 표 ────────────────────────────────────────────────────────
def test_minutes_table_reads_merged_orgs_times_and_content(tmp_path):
    """소속 칸은 같은 소속끼리 세로로 합쳐져(hwpx rowSpan · docx vMerge) 글자 순서로는 못 가린다 — 칸 주소로 읽는다."""
    data = minutes_data(attendees=[{"org": "강원대학교", "name": "가"}, {"org": "강원대학교", "name": "나"}, {"org": "한림대학교", "name": "다"}],
                        attendeeCount=5, date="2026. 9. 15. (화) 9:30 ~ 11:00",
                        content=["첫째 문단을 논의하였음.", "둘째 문단을 정하였음."])
    for build, name in ((build_hwpx, "m.hwpx"), (build_docx, "m.docx")):
        path = tmp_path / name
        build(data, str(path))
        got = card.read_minutes(str(path))
        assert got.attendees == [("강원대학교", "가"), ("강원대학교", "나"), ("한림대학교", "다")], name   # 빈 칸 둘은 뺀다
        assert (got.start, got.end) == ("09:30", "11:00"), name
        assert got.agenda == "사업단 운영회의" and got.place == "사업단 회의실" and got.used == D(2026, 9, 15)
        assert got.content == ["첫째 문단을 논의하였음.", "둘째 문단을 정하였음."], name


# ── 계획 · 적요 ──────────────────────────────────────────────────────
def _meeting_item(tmp_path, notice_text="제목 운영회의 회의비\n예산과목: 기타운영경비\n장소: 사업단 회의실(춘천)", **over):
    period = tmp_path / "26-09(09.09. ~ 10.08.)"
    folder = period / "기타운영경비 0915 사업단 운영회의"
    touch(folder / "0915 영수증.pdf")
    touch(folder / "회의비 지출 공문.pdf")
    touch(folder / "사진.jpg")
    build_hwpx(minutes_data(**over), str(folder / "2026-09-15 화 운영회의.hwpx"))
    job = card.load_job(str(period), read_text=reader({"0915 영수증.pdf": RECEIPT, "회의비 지출 공문.pdf": notice_text}))
    return job, job.items[0]


def test_meeting_line_prefix_comes_from_the_notice(tmp_path):
    """담당자(2026-10-20): 회의비 줄 적요는 ERP 가 회의록에서 채운 글 앞에 '건별로 공문을 확인하고 공문에 있는 비목' 을 붙인다."""
    job, item = _meeting_item(tmp_path)
    assert item.req_div == "17" and item.notice_code == "09" and item.line_code == "09"
    assert item.prefixed("회의일자:2026-09-15/ 회의장소:사업단 회의실") == "09_회의일자:2026-09-15/ 회의장소:사업단 회의실"
    assert item.prefixed("09_회의일자:…") == "09_회의일자:…" and item.prefixed("") == ""
    job, item = _meeting_item(tmp_path / "b", notice_text="제목 운영회의\n예산과목: 기업지원·협력활동비")
    assert item.code == "09" and item.line_code == "07" and any("공문의 비목(07)" in n for n in item.notes)


def test_plan_shows_who_the_app_types_and_who_the_person_adds(tmp_path):
    job, item = _meeting_item(tmp_path, attendees=[{"org": "강원대학교", "name": "가"}, {"org": "가나다학과", "name": "나"},
                                                    {"org": "한림대학교", "name": "다"}],
                              content=["운영 현황과 일정을 함께 논의하였음.", "다음 회의 날짜를 정하였음."])
    plan = card_erp.plan_item(item, 0, [participants.Member("가", "100001")])
    text = "\n".join(plan.lines)
    assert "회의록등록: 11:00~12:00 · 장소 사업단 회의실" in text
    # 담당자 2026-12-18 — 회의록 명단에 학번 · 사번이 없는 '나'(학과 소속)는 내부참석자가 아니라 외부참석자
    assert "참여인력: 가(100001) · 강원대학교 — 먼저 넣음" in text and not any(line.startswith("  내부참석자:") for line in text.splitlines())
    assert "외부참석자: 나 · 가나다학과, 다 · 한림대학교 — 앱이 성명 · 소속을 넣음(참여인력 · 내부참석자 다음에)" in text and "09_" in text
    item.meeting.numbers["나"] = "202400001"                  # 회의록 명단에 학번이 있으면 내부참석자 — 그 번호로만 찾는다
    text = "\n".join(card_erp.plan_item(item, 0, [participants.Member("가", "100001")]).lines)
    assert "내부참석자: 나(202400001) · 가나다학과 — 학번 · 사번으로만 찾고 못 찾거나 이름이 다르면 외부참석자(소속 = 학번)로, 검토필요" in text
    assert card_erp.attachments(item)[0].endswith("회의비 지출 공문.pdf")          # 공문이 맨 앞, PDF · 그림만
    assert {os.path.basename(p) for p in card_erp.attachments(item)} == {"회의비 지출 공문.pdf", "0915 영수증.pdf", "사진.jpg"}
    _v, _p, missing = card_erp.meeting_plan(item, [])
    assert not missing
    job, short = _meeting_item(tmp_path / "s", content=["짧음."], attendees=[])
    _v, _p, missing = card_erp.meeting_plan(short, [])
    assert "회의내용이 20자보다 짧음" in missing and "참석자 이름" in missing


def test_plan_for_other_and_goods(tmp_path):
    period = tmp_path / "26-09"
    touch(period / "기타운영경비 0920 소프트웨어 구독 33,000원" / "결제.pdf")
    (period / "기타운영경비 0925 사무용품").mkdir(parents=True)
    make_goods(period / "기타운영경비 0925 사무용품" / "구매의뢰.xlsx")
    job = card.load_job(str(period), read_text=reader({}))
    other, goods = job.items
    assert "청구내역: 09_소프트웨어 구독" in card_erp.plan_item(other, 0).lines
    assert any("사람이 넣음" in line for line in card_erp.plan_item(goods, 1).lines)
    assert card_erp.main_summary(job.sheets[0], test_mode=True).startswith("[시험] 09_[그밖의사업운영경비] 카드 결제 건")


def test_plan_for_a_claim_kind_number(tmp_path):
    """폴더 이름의 청구종류 번호(담당자 2026-11-11) — (17) · (85) · (90) 밖의 번호는 앱이 청구구분만 고르고 증빙 창은 사람이."""
    period = tmp_path / "26-09"
    touch(period / "기타운영경비 16 0920 점심 12,000원" / "결제.pdf")
    item = card.load_job(str(period), read_text=reader({})).items[0]
    assert (item.req_div, item.req_div_name) == ("16", "(16) 식대")
    lines = card_erp.plan_item(item, 0).lines
    assert any("(16) 식대: 앱이 청구구분을 고르고" in line for line in lines)
    assert any("증빙이 없으면 09_점심" in line for line in lines)


class EvidenceFrame:
    """증빙 단추 · 붙은 증빙 링크만 흉내 — 사람이 [계속] 을 누르면 증빙이 붙는다."""
    def __init__(self, buttons: bool):
        self.buttons, self.link = buttons, ""

    def evaluate(self, js, arg=None):
        if js == card_erp.EVIDENCE_BUTTONS_JS:
            return self.buttons
        if js == card_erp.LINK_TEXT_JS:
            return self.link
        raise AssertionError(js)


def test_other_claim_kinds_ask_a_person_only_when_evidence_buttons_show():
    item = card.CardItem(folder="x", name="기타운영경비 16 0920 점심", code="09", req_div="16", title="점심")
    asked: list[str] = []
    quiet = EvidenceFrame(buttons=False)
    assert card_erp._evidence_by_person(quiet, item, lambda m: asked.append(m) or True, lambda s: None) == (True, "", False)
    assert asked == []                                                          # 증빙 단추가 없으면 (90) 처럼
    frame = EvidenceFrame(buttons=True)

    def person(message):
        asked.append(message)
        frame.link = "식대:점심"                                                # 사람이 증빙 창을 작성했다
        return True

    ok, _why, needs = card_erp._evidence_by_person(frame, item, person, lambda s: None)
    assert (ok, needs, len(asked)) == (True, True, 1)                          # 한 번 묻고, 증빙이 붙어 이어 간다
    assert "(16) 식대" in asked[0] and "[신규등록]" in asked[0]
    stopped = EvidenceFrame(buttons=True)
    ok, why, needs = card_erp._evidence_by_person(stopped, item, lambda m: False, lambda s: None)
    assert (ok, needs) == (False, True) and "멈춤" in why


# ── 이 청구서인지 · 기록 ───────────────────────────────────────────────
class FakeFrame:
    def __init__(self, **values):
        self.values = values

    def evaluate(self, js, arg=None):
        assert js == STATE_JS
        return {k: {"tag": "input", "value": self.values.get(k, "")} for k in arg}


def test_sheet_owner_new_same_number_or_same_summary():
    sheet = card.CardSheet("09", D(2026, 9, 9), D(2026, 10, 8))
    summary = sheet.main_summary
    assert card_erp.sheet_owner(FakeFrame(), sheet, summary)[0]                                    # 새 카드청구서
    ok, why = card_erp.sheet_owner(FakeFrame(REQ_CNT="335", APPR_DIV_CD="40"), sheet, summary)
    assert not ok and "335" in why                                                                  # 남의 청구서
    sheet.req_cnt = "335"
    assert card_erp.sheet_owner(FakeFrame(REQ_CNT="335", APPR_DIV_CD="40"), sheet, summary)[0]     # 이 청구서(결의번호)
    sheet.req_cnt = ""
    assert card_erp.sheet_owner(FakeFrame(REQ_CNT="336", APPR_DIV_CD="40", APPL_CONT=summary), sheet, summary)[0]


def test_record_and_restore_saved_items(tmp_path):
    period = tmp_path / "26-09"
    touch(period / "기타운영경비 0920 소프트웨어 구독 33,000원" / "결제.pdf")
    touch(period / "기타운영경비 0921 도메인 연장 22,000원" / "결제.pdf")
    job = card.load_job(str(period), read_text=reader({}))
    sheet = job.sheets[0]
    report = card_erp.CardReport(dry_run=False, summary=sheet.main_summary, req_cnt="335",
                                 results=[card_erp.ItemResult(0, sheet.items[0].name, "saved")])
    sheet.items[0].status = "saved"
    card_erp.record_sheet(job, sheet, report)
    again = card.load_job(str(period), read_text=reader({}))
    card_erp.restore(again)
    assert again.sheets[0].req_cnt == "335"
    assert [i.status for i in again.sheets[0].items] == ["saved", ""]


def test_dry_run_plans_every_item_without_a_browser(tmp_path):
    job, item = _meeting_item(tmp_path)
    report = card_erp.run(None, None, job, job.sheets[0], lambda _m: None, ask=lambda _m: False, dry_run=True)
    assert report.dry_run and [r.status for r in report.results] == ["planned"] and not report.blocked
    assert report.lines()[0] == "미리 보기 (ERP 에 넣지 않음)"


# ── 회의록등록 창의 참석자 표 (실측 2026-11-11 11:34 의 모양 — 이름 · 번호는 가짜) ──────────────────────────
MINUTES_WINDOW = """<html><body>
<input id="CFRC_ST_DTM" class="text" value=""><input id="CFRC_END_DTM" class="text" value="">
<input id="IN_COUNT" value="0" readonly><input id="EMP_COUNT" value="1" readonly><input id="OUT_COUNT" value="1">
<table id="rtaskTb"><thead><tr><th></th><th>사번/학번*</th><th>성명*</th><th>소속*</th><th>참여기간</th></tr></thead><tbody>
  <tr style="display:none"><td><input type="checkbox" name="supOrgChk"></td><td><input name="CFRC_IN_EMP_NO" readonly></td>
      <td><input name="CFRC_IN_EMP_NM" readonly></td><td><input name="DEPT_NM"></td></tr></tbody></table>
<table id="rtaskTb1"><thead><tr><th></th><th>사번/학번*</th><th>성명*</th><th>소속*</th></tr></thead><tbody>
  <tr style="display:none"><td><input type="checkbox" name="supOrgChk1"></td><td><input name="CFRC_IN_EMP_NO" readonly></td>
      <td><input name="CFRC_OUT_EMP_NM"><input type="button" name="btnEmpInfo"></td><td><input name="DEPT_NM"></td></tr>
  <tr class="generated"><td><input type="checkbox" name="supOrgChk1"></td><td><input name="CFRC_IN_EMP_NO" value="100002" readonly></td>
      <td><input name="CFRC_OUT_EMP_NM" value="나"><input type="button" name="btnEmpInfo"></td><td><input name="DEPT_NM" value="가나다학과"></td></tr>
</tbody></table>
<input type="button" id="btnRowAdd2" value="행 추가" onclick="add()">
<table id="rtaskTb2"><thead><tr><th></th><th>성명*</th><th>소속*</th></tr></thead><tbody>
  <tr id="tpl" style="display:none"><td><input type="checkbox" name="supOrgChk2"></td><td><input name="CFRC_OUT_EMP_NM" class="text dynamic-input"></td>
      <td><input name="DEPT_NM" class="text dynamic-input"></td></tr>
  <tr class="generated"><td><input type="checkbox" name="supOrgChk2"></td><td><input name="CFRC_OUT_EMP_NM" class="text dynamic-input"></td>
      <td><input name="DEPT_NM" class="text dynamic-input"></td></tr>
</tbody></table>
<script>
window.adds = 0;
function add() { window.adds++; const tr = document.getElementById('tpl').cloneNode(true); tr.removeAttribute('id'); tr.style.display = '';
  tr.className = 'generated'; document.querySelector('#rtaskTb2 tbody').appendChild(tr);
  const c = document.getElementById('OUT_COUNT'); c.value = String(parseInt(c.value || '0') + 1); }
</script></body></html>"""


def test_missing_inside_people_are_named_whichever_table_they_are_in():
    inside = [participants.Attendee("가", kind="part", emp_no="100001"), participants.Attendee("나", org="가나다학과", kind="internal")]
    on = [{"kind": "internal", "name": "나", "no": "100002"}]
    left = card_erp._missing_inside(inside, on)
    assert [p.name for p in left] == ["가"]
    assert card_erp._missing_inside(inside, on + [{"kind": "internal", "name": "가 ", "no": ""}]) == []   # 내부참석자 표에 넣어도 든 것


def test_minutes_window_names_and_the_empty_external_row_in_a_browser():
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            page = browser.new_page()
            page.set_content(MINUTES_WINDOW)
            assert page.evaluate(card_erp.INSIDE_NAMES_JS) == [{"kind": "internal", "name": "나", "no": "100002"}]   # 숨은 본뜸 줄은 빼고
            assert page.evaluate(card_erp.EXTERNAL_EMPTY_JS) == 1
            people = [participants.Attendee("다", org="한림대학교", kind="external"), participants.Attendee("라", org="가나 주식회사", kind="external")]
            added = card_erp._add_externals(page, people, lambda _m: None, lambda s: page.wait_for_timeout(int(s * 1000)))
            assert added == 2 and page.evaluate("window.adds") == 1        # 처음부터 있던 빈 줄을 먼저 채우고 [행 추가] 는 한 번만
            assert card_erp._external_names(page) == ["다", "라"]
            assert page.evaluate(card_erp.EXTERNAL_EMPTY_JS) == 0
            assert card_erp._add_externals(page, people[:1], lambda _m: None, lambda s: None) == 1 and page.evaluate("window.adds") == 1
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


# ── 사람 찾기 창 두 개 (실측 2026-11-11 14:03 ~ 14:06 의 모양 — 이름 · 번호는 가짜) ─────────────────────────────
def test_choose_part_needs_one_row_and_the_same_emp_no():
    rows = [{"k_EMP_NO": "100001", "k_EMP_NM": "가"}, {"k_EMP_NO": "100002", "k_EMP_NM": "나"}, {"k_EMP_NO": "100003", "k_EMP_NM": "나"}]
    assert attendees.choose_part(rows, participants.Attendee("가", kind="part", emp_no="100001"))[0] == 0
    # 이름이 하나면 직번이 달라도 그 줄(근거에 '다름' — 이름으로 고른 것이라 신청 전 확인)
    assert attendees.choose_part(rows, participants.Attendee("가", kind="part", emp_no="999999")) == (0, "참여인력 목록에서 이름으로(명단의 직번과 목록의 사번이 다름)")
    assert attendees.choose_part(rows, participants.Attendee("나", kind="part", emp_no="100003"))[0] == 2
    assert attendees.choose_part(rows, participants.Attendee("나", kind="part", emp_no="999999"))[0] is None
    assert attendees.choose_part(rows, participants.Attendee("나", kind="part"))[1] == "같은 이름이 2줄"
    assert attendees.choose_part(rows, participants.Attendee("다", kind="part"))[1] == attendees.NOT_LISTED


def test_choose_person_uses_org_then_active_status_and_never_a_lone_inactive_row():
    def row(no, name, sts, dept, up=""):
        return {"k_EMP_NO": no, "k_EMP_NM": name, "k_WORK_STS_NM": sts, "k_DEPT_NM": dept, "k_UP_DEPT_NM": up}

    rows = [row("19910001", "라", "제적", "가나다학과_1991"), row("200001", "라", "재직(직원)", "산학협력단_근로계약자", "산학협력단"),
            row("202400001", "라", "재학(학생)", "마바사학과", "공과대학")]
    index, why, by_name = attendees.choose_person(rows, participants.Attendee("라", org="마바사학과", kind="internal"))
    assert index == 2 and not by_name                                         # 소속이 맞는 사람 하나
    assert attendees.choose_person(rows, participants.Attendee("라", org="강원대학교", kind="internal"))[0] is None   # 재직 · 재학 둘
    assert attendees.choose_person(rows[:1], participants.Attendee("라", kind="internal"))[0] is None                # 제적 하나뿐 — 안 고른다
    index, why, by_name = attendees.choose_person(rows[:2], participants.Attendee("라", kind="internal"))
    assert index == 1 and by_name                                                                                   # 이름으로만 — 확인할 것
    assert attendees.choose_person(rows, participants.Attendee("라", org="자차카학과", kind="internal"))[0] is None
    assert attendees.choose_person(rows, participants.Attendee("라", kind="part", emp_no="200001"))[0] == 1          # 직번으로 찾은 것


PART_WINDOW = """<html><body>
<input id="EMP_NM"><input type="button" id="btn_search" value="검색" onclick="search()">
<div class="jgrid-viewport" style="height:300px;overflow:auto"><div id="grid"></div></div>
<a id="btnItem" href="javascript:" onclick="ok()">확인</a> <a href="javascript:" style="display:none">선택없음</a>
<input type="hidden" id="RTN_FUNC" value="uf_rcomm_0071_02Params"><input type="hidden" id="CHK_GB" value="2">
<script>
const all = [['100001', '가', '가나다학과'], ['100002', '나', '가나다학과'], ['100004', '바', '산학협력단']];
let shown = all;
function draw() { document.getElementById('grid').innerHTML = shown.map((p, i) =>
  '<div class="jgrid-row" r="' + i + '"><input type="checkbox" class="checkmg"><span class="k_EMP_NO" title="' + p[0] + '">' + p[0] +
  '</span> <span class="k_EMP_NM">' + p[1] + '</span> <span class="k_BLNG_DEPT_NM">' + p[2] + '</span></div>').join(''); }
function search() { const q = document.getElementById('EMP_NM').value.trim(); shown = all.filter(p => !q || p[1] === q); setTimeout(draw, 100); }
function ok() { const picked = Array.from(document.querySelectorAll('.jgrid-row')).filter(r => r.querySelector('input').checked)
    .map(r => shown[+r.getAttribute('r')]);
  if (!picked.length) { alert('선택된 내역이 없습니다.'); return; } window.opener.addPart(picked); window.close(); }
draw();
</script></body></html>"""

MULTI_WINDOW = """<html><body>
<input id="SEARCH_NM" value=""><input type="button" id="btn_search" value="검색" onclick="search()">
<div class="jgrid-viewport" style="height:300px;overflow:auto"><div id="grid"></div></div>
<table id="basket"><tr><th>성명*</th><th>소속*</th></tr></table>
<a href="#none" onclick="ok()">확인</a> <a href="#none" style="display:none">선택없음</a> <a href="#none" style="display:none">외부인 등록</a>
<input type="hidden" id="RTN_FUNC" value="uf_rcomm_0008_04Params_multi"><input type="hidden" id="RTN_TYPE" value="M">
<script>
const all = [['19910001', '라', '제적', '가나다학과_1991'], ['200001', '라', '재직(직원)', '산학협력단_근로계약자'],
             ['202400001', '라', '재학(학생)', '마바사학과'], ['100009', '마', '재직(직원)', '가나다학과'], ['300001', '사', '졸업', '아자학과']];
let shown = [];
function draw() { document.getElementById('grid').innerHTML = shown.map((p, i) =>
  '<div class="jgrid-row" r="' + i + '"><input type="checkbox" class="checkmg" onclick="pick(' + i + ', this)"><span class="k_EMP_NO">' + p[0] +
  '</span> <span class="k_EMP_NM">' + p[1] + '</span> <span class="k_WORK_STS_NM">' + p[2] + '</span> <span class="k_DEPT_NM">' + p[3] + '</span></div>').join(''); }
function search() { const q = document.getElementById('SEARCH_NM').value.trim(); shown = all.filter(p => p[1] === q || p[0] === q); setTimeout(draw, 100); }
function pick(i, box) { if (!box.checked) return; const p = shown[i];
  setTimeout(() => { const tr = document.createElement('tr');   // 고른 사람 표에는 조금 뒤에 쌓인다(실측)
    tr.innerHTML = '<td>' + p[1] + '<input type="hidden" name="CFRC_IN_EMP_NO" value="' + p[0] + '"></td><td>' + p[3] + '</td>';
    document.getElementById('basket').appendChild(tr); }, 300); }
function ok() { const picked = Array.from(document.querySelectorAll('input[name=CFRC_IN_EMP_NO]')).map(e => all.find(p => p[0] === e.value));
  window.opener.addInternal(picked); window.close(); }
draw();
</script></body></html>"""

FINDER_BUTTONS = (
    "<input type='button' id='btnRowAdd' value='행 추가' onclick=\"window.open('http://erp.test/part', 'part', 'width=700,height=500')\">\n"
    "<input type='button' id='btnRowAdd1' value='행 추가' onclick=\"window.open('http://erp.test/multi', 'multi', 'width=700,height=500')\">\n")
ADD_ROWS_JS = """
function addPart(list) { for (const p of list) { const tr = document.createElement('tr'); tr.className = 'generated';
  tr.innerHTML = '<td><input type="checkbox" name="supOrgChk"></td><td><input name="CFRC_IN_EMP_NO" value="' + p[0] + '" readonly></td>' +
    '<td><input name="CFRC_IN_EMP_NM" value="' + p[1] + '" readonly></td><td><input name="DEPT_NM" value="' + p[2] + '"></td>';
  document.querySelector('#rtaskTb tbody').appendChild(tr); } }
function addInternal(list) { for (const p of list) { const tr = document.createElement('tr'); tr.className = 'generated';
  tr.innerHTML = '<td><input type="checkbox" name="supOrgChk1"></td><td><input name="CFRC_IN_EMP_NO" value="' + p[0] + '" readonly></td>' +
    '<td><input name="CFRC_OUT_EMP_NM" value="' + p[1] + '"><input type="button" name="btnEmpInfo"></td><td><input name="DEPT_NM" value="' + p[3] + '"></td>';
  document.querySelector('#rtaskTb1 tbody').appendChild(tr); } }
</script></body></html>"""
MINUTES_WITH_FINDERS = (MINUTES_WINDOW.replace('<input type="button" id="btnRowAdd2"', FINDER_BUTTONS + '<input type="button" id="btnRowAdd2"', 1)
                        .replace("</script></body></html>", ADD_ROWS_JS))


def test_attendees_are_picked_in_the_two_finder_windows_only_when_certain():
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    pages = {"http://erp.test/minutes": MINUTES_WITH_FINDERS, "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": MULTI_WINDOW}
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8",
                                                                            body=pages[route.request.url]))
            context.on("dialog", lambda d: d.dismiss())
            minutes = context.new_page()
            minutes.goto("http://erp.test/minutes")
            people = [participants.Attendee("가", "가나다학과", "part", "100001"),       # 참여인력 목록에서 직번 · 이름
                      participants.Attendee("라", "마바사학과", "internal", by_name=True),  # (회의록 없는 회의비) 같은 이름 셋 중 소속이 맞는 하나
                      participants.Attendee("마", "", "part", "100009"),                 # 참여인력 목록에 없음 → 인적정보에서 직번으로
                      participants.Attendee("사", "", "internal", by_name=True),          # 졸업 하나뿐 — 안 고른다
                      participants.Attendee("자", "", "part", note="참여인력 명단에 같은 이름이 2명"),
                      participants.Attendee("차", "", "internal", "202499999"),          # 그 학번의 사람이 없음 — 건너뜀(이름으로 다시 찾지 않음)
                      participants.Attendee("카", "", "internal", "300001"),             # 그 학번은 있는데 이름이 다름 — 건너뜀
                      participants.Attendee("라", "", "internal")]                       # 번호 없는 내부참석자 — 찾지 않음(회의록이 있는 회의비)
            wait = lambda s: minutes.wait_for_timeout(int(s * 1000))  # noqa: E731
            lines: list[str] = []
            names = lambda: [x["name"] for x in card_erp._inside_names(minutes)]  # noqa: E731
            report = attendees.add(minutes, people, lines.append, wait, names)
            assert report.added == ["가", "라", "마"]
            assert set(report.left) == {"사", "자", "차", "카", "라"} and "재직 · 재학이 아님" in report.left["사"]
            assert report.left["차"] == attendees.NO_NOT_FOUND and report.left["카"] == attendees.NAME_DIFFERS
            assert not any("이름" in line and "번째 사람" in line and "찾기(이름" in line for line in lines if "6번째" in line or "7번째" in line)
            assert lines and not any(n in line for line in lines for n in ("100001", "100009", "202400001", "300001", "마바사학과"))   # 기록에 사번 · 소속 없음
            assert all("번째 사람" in line for line in lines if "✓" in line or "✗" in line)                               # 사람은 차례로만
            assert any("마: 참여인력 목록에 없어 내부참석자로" in r for r in report.review)
            on = card_erp._inside_names(minutes)
            assert [(x["kind"], x["name"], x["no"]) for x in on] == [("part", "가", "100001"), ("internal", "나", "100002"),
                                                                        ("internal", "라", "202400001"), ("internal", "마", "100009")]
            assert len(context.pages) == 1                             # 못 고른 사람의 창도 닫았다
            left = card_erp._missing_inside(people[:4], on)
            assert [x.name for x in left] == ["사"]
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


def test_internal_people_on_the_erp_participant_list_become_participants():
    """담당자 2026-11-12 "지금 참여인력을 내부참석자로 입력했습니다" · "아직도 참여인력을 못찾습니다" — 참여연구원 명단 파일이 없으면 학교 사람이 모두 내부참석자였다.
    ERP 참여인력선택 목록에 있는 사람은 참여인력으로: 번호가 있으면 번호 · 이름, 없으면 이름(같은 이름이 하나면 소속이 달라도 — 목록의 소속은 사업단일 수 있다).
    참여기간으로 다시 거르지 않는다(창이 회의일자로 거른 목록). 이름 · 번호는 가짜."""
    rows = [{"k_EMP_NO": "100001", "k_EMP_NM": "가", "k_BLNG_DEPT_NM": "가나다학과"},
            {"k_EMP_NO": "100002", "k_EMP_NM": "나", "k_BLNG_DEPT_NM": "자유전공학부(자연계열)"},
            {"k_EMP_NO": "100003", "k_EMP_NM": "다", "k_BLNG_DEPT_NM": "데이터보안활용혁신융합대학사업단", "k_PART_TRM_DT": "2025-03-01 ~ 2026-02-28"},
            {"k_EMP_NO": "100004", "k_EMP_NM": "라", "k_BLNG_DEPT_NM": "가나다학과"},
            {"k_EMP_NO": "100005", "k_EMP_NM": "라", "k_BLNG_DEPT_NM": "마바사학과"}]
    people = [participants.Attendee("가", "가나다학과", "internal"),                       # 이름 · 소속
              participants.Attendee("나", "자유전공학부", "internal"),                       # 소속이 '…(자연계열)' 이어도
              participants.Attendee("다", "가나다학과", "internal"),                         # 목록의 소속이 사업단 — 이름이 하나라 참여인력(확인할 것)
              participants.Attendee("라", "", "internal"),                                  # 같은 이름 둘 · 소속 없음 → 그대로
              participants.Attendee("가", "가나다학과", "internal", "202600009"),           # 번호가 달라도 이름이 하나 → 참여인력(확인할 것)
              participants.Attendee("바", "아자학과", "internal", "202600001"),             # 목록에 없음
              participants.Attendee("라", "마바사학과", "internal", "100005"),               # 번호 · 이름
              participants.Attendee("하", "", "external"),                                  # 외부참석자 · 목록에 없음 → 그대로
              participants.Attendee("다", "한림대학교", "external"),                         # 외부참석자도 이름이 목록에 있으면 참여인력(2026-12-18, 확인할 것)
              participants.Attendee("라", "", "internal", "202600002"),                     # 같은 이름 둘 · 번호가 둘 다 아님 → 그대로
              participants.Attendee("가", "가나다학과", "internal", note="명단에 같은 이름 2명"),  # 명단 동명이인이어도 ERP 목록에서 하나면
              participants.Attendee("사", "", "external")]                                   # 이미 창의 표에 든 사람 — 건드리지 않음
    got, moved, notes = attendees.regroup(rows + [{"k_EMP_NO": "100006", "k_EMP_NM": "사"}], people, skip=["사 "])
    assert moved == 7
    assert [(p.kind, p.emp_no) for p in got] == [("part", "100001"), ("part", "100002"), ("part", "100003"), ("internal", ""),
                                                  ("part", "100001"), ("internal", "202600001"), ("part", "100005"), ("external", ""),
                                                  ("part", "100003"), ("internal", "202600002"), ("part", "100001"), ("external", "")]
    assert "소속이 회의록과 다름" in got[8].hint
    assert got[0].no_from == "ERP 참여인력 목록(이름 · 소속)" and got[6].no_from == "ERP 참여인력 목록(번호 · 이름)"
    assert "소속이 회의록과 다름" in got[2].hint and not got[0].hint
    assert "사번과 다르지만" in got[4].hint and not got[10].note
    assert notes[3] == "4번째 사람: 내부참석자로 — 같은 이름 2줄" and "번호와 목록의 사번이 다름" in notes[4]
    assert "목록 6줄에 같은 이름이 없음" in notes[5] and notes[7].startswith("8번째 사람: 외부참석자로")
    assert "같은 이름 2줄 · 번호가 같은 줄 없음" in notes[9]
    assert len(notes) == 11                                                            # 표에 든 사람은 기록도 없음
    assert not any(n in "".join(notes) for n in ("100001", "100005", "한림", "가나다", "마바사"))      # 기록에 사번 · 소속 없음(이름도 — 'N번째 사람')
    assert all(n.split(":")[0].endswith("번째 사람") for n in notes)


def test_participant_list_is_read_once_and_the_window_closed_then_they_go_in_as_participants():
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    pages = {"http://erp.test/minutes": MINUTES_WITH_FINDERS, "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": MULTI_WINDOW}
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8",
                                                                            body=pages[route.request.url]))
            context.on("dialog", lambda d: d.dismiss())
            minutes = context.new_page()
            minutes.goto("http://erp.test/minutes")
            wait = lambda s: minutes.wait_for_timeout(int(s * 1000))  # noqa: E731
            lines: list[str] = []
            before = card_erp._inside_names(minutes)
            rows = attendees.part_rows(minutes, lines.append, wait)
            assert [r["k_EMP_NO"] for r in rows] == ["100001", "100002", "100004"]
            assert len(context.pages) == 1                                       # [확인] 없이 창만 닫았다
            assert any("참여인력선택 목록 3줄 · 이름 읽힌 줄 3 · 열 " in line and "k_EMP_NM" in line for line in lines)
            assert card_erp._inside_names(minutes) == before                       # 아무도 들어가지 않았다
            people, moved, _notes = attendees.regroup(rows, [participants.Attendee("바", "산학협력단", "internal"),
                                                             participants.Attendee("라", "마바사학과", "internal", "202400001")])
            assert moved == 1
            names = lambda: [x["name"] for x in card_erp._inside_names(minutes)]  # noqa: E731
            report = attendees.add(minutes, people, lines.append, wait, names)
            assert report.added == ["바", "라"]
            on = card_erp._inside_names(minutes)
            assert [(x["kind"], x["name"], x["no"]) for x in on if x not in before] == [("part", "바", "100004"), ("internal", "라", "202400001")]
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


# ── 증빙의 학번 · 사번으로 먼저 찾기 (담당자 2026-11-11) ─────────────────────────────────────────────
def test_minutes_table_takes_numbers_out_of_the_name_cell(tmp_path):
    """회의록 이름 칸에 '이름(학번)' 으로 적었으면 번호를 떼어 내 ERP 에서 번호로 먼저 찾는다 — 이름 칸에는 이름만."""
    data = minutes_data(attendees=[{"org": "강원대학교", "name": "가(202600001)"}, {"org": "가나다학과", "name": "나"}])
    for build, name in ((build_hwpx, "m.hwpx"), (build_docx, "m.docx")):
        path = tmp_path / name
        build(data, str(path))
        got = card.read_minutes(str(path))
        assert got.attendees == [("강원대학교", "가"), ("가나다학과", "나")], name
        assert got.numbers == {"가": "202600001"} and got.number_from == {"가": "회의록 표"}, name


def _docx_table(path, rows):
    """표 하나뿐인 .docx — 줄마다 칸 글자(학생이 고쳐 쓴 회의록 · 서명부 모양을 흉내)."""
    import zipfile
    cell = lambda t: f"<w:tc><w:p><w:r><w:t>{t}</w:t></w:r></w:p></w:tc>"  # noqa: E731
    body = "".join("<w:tr>" + "".join(cell(t) for t in row) + "</w:tr>" for row in rows)
    xml = ('<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body><w:tbl>{body}</w:tbl></w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return str(path)


def _hwpx_table(path, rows):
    import zipfile
    cells = ""
    body = ""
    for r, row in enumerate(rows):
        cells = "".join(f'<hp:tc><hp:subList><hp:p><hp:run><hp:t>{t}</hp:t></hp:run></hp:p></hp:subList>'
                        f'<hp:cellAddr colAddr="{c}" rowAddr="{r}"/><hp:cellSpan colSpan="1" rowSpan="1"/></hp:tc>' for c, t in enumerate(row))
        body += f"<hp:tr>{cells}</hp:tr>"
    xml = f'<?xml version="1.0" encoding="UTF-8"?><hs:sec xmlns:hs="s" xmlns:hp="p"><hp:p><hp:run><hp:tbl>{body}</hp:tbl></hp:run></hp:p></hs:sec>'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Contents/section0.xml", xml)
    return str(path)


def test_minutes_numbers_in_another_column_without_a_number_header(tmp_path):
    """담당자 2026-11-12 "다른 열에 학번이 있을 수도 있습니다" — 머리가 '성명' · '학과' · '비고' · 'ID' 여도, 소속 칸에 함께 적었어도 번호를 읽는다.
    전화 · 번호가 둘인 줄은 쓰지 않는다(이름으로 찾는다)."""
    rows = [["회의일시", "2026. 10. 12. (월) 17:00"],
            ["학과", "성명", "연락처", "비고"],
            ["컴퓨터공학과", "가나다", "010-1234-5678", "202600001"],
            ["AI융합학과", "라마바", "01022223333", "( 202600002 )"],
            ["가나다학과", "사아자", "", ""],
            ["가나다학과", "차카타", "202600003", "202600004"]]
    got = card.read_minutes(_docx_table(tmp_path / "m.docx", rows))
    assert got.attendees == [("컴퓨터공학과", "가나다"), ("AI융합학과", "라마바"), ("가나다학과", "사아자"), ("가나다학과", "차카타")]
    assert got.numbers == {"가나다": "202600001", "라마바": "202600002"} and set(got.number_from.values()) == {"회의록 표"}
    rows = [["소속", "이름", "ID", "서명"],
            ["컴퓨터공학과", "가나다", "202600001", ""],
            ["컴퓨터공학과(202600005)", "라마바", "", ""],
            ["강원대학교", "사아자", "학번: 202600006", ""]]
    got = card.read_minutes(_hwpx_table(tmp_path / "m.hwpx", rows))
    assert got.attendees == [("컴퓨터공학과", "가나다"), ("컴퓨터공학과", "라마바"), ("강원대학교", "사아자")]
    assert got.numbers == {"가나다": "202600001", "라마바": "202600005", "사아자": "202600006"}
    # 다른 표(금액 · 날짜)는 참석자 표로 보지 않는다
    assert card.minutes_rows(_docx_table(tmp_path / "x.docx", [["품명", "금액"], ["커피", "45000"]]))[0] == []


def test_sign_sheet_tables_are_read_row_by_row_so_the_number_column_can_be_anywhere(tmp_path):
    """서명부 · 참석자 명단(.docx · .hwpx)은 칸이 아니라 줄로 읽는다 — 성명과 학번 사이에 학과 칸이 끼어도 같은 줄의 번호. PDF 처럼 칸이 줄마다 나뉜 글도."""
    rows = [["연번", "성명", "학과", "학번", "서명"], ["1", "가나다", "컴퓨터공학과", "202600001", ""], ["2", "라마바", "AI융합학과", "202600002", ""]]
    for name, build in (("서명부.docx", _docx_table), ("서명부.hwpx", _hwpx_table)):
        sheet = build(tmp_path / name, rows)
        assert card.table_lines(sheet)[1] == "1 가나다 컴퓨터공학과 202600001"
        m = card.Minutes(attendees=[("컴퓨터공학과", "가나다"), ("AI융합학과", "라마바")])
        card.attendee_numbers(m, [sheet], read_text=lambda path, pages=3: "")
        assert m.numbers == {"가나다": "202600001", "라마바": "202600002"} and m.number_from["가나다"] == name, name
    text = "연번\n성명\n학과\n학번\n1\n가나다\n컴퓨터공학과\n202600001\n2\n라마바\nAI융합학과\n202600002"
    assert idnums.numbers_for_names([text], ["가나다", "라마바"]) == {"가나다": "202600001", "라마바": "202600002"}


def test_sign_sheet_numbers_are_only_told_when_the_minutes_has_a_list(tmp_path):
    """결제 건 폴더의 서명부 PDF 에 '이름 학번' 이 같은 줄에 있으면 그 번호를 읽지만 — 회의록이 있으면 등록은 회의록 명단의 번호로만(담당자 2026-12-18
    "회의록 파일의 명단의 이름 검토(이름과 학번/사번만 검토)"). 서명부의 번호는 확인할 것으로 알리기만 한다."""
    period = tmp_path / "26-09(09.09. ~ 10.08.)"
    folder = period / "기타운영경비 0915 사업단 운영회의"
    touch(folder / "0915 영수증.pdf")
    touch(folder / "회의 서명부.pdf")
    build_hwpx(minutes_data(attendees=[{"org": "강원대학교", "name": "가가"}, {"org": "가나다학과", "name": "나나"},
                                       {"org": "한림대학교", "name": "다다"}]), str(folder / "2026-09-15 화 운영회의.hwpx"))
    sheet = "연번 소속 성명 학번 서명\n1 가나다학과 나나 202600002 (서명)\n2 한림대학교 다다 202699999\n3 강원대학교 가가"
    job = card.load_job(str(period), read_text=reader({"0915 영수증.pdf": RECEIPT, "회의 서명부.pdf": sheet}))
    m = job.items[0].meeting
    assert m.numbers == {"나나": "202600002", "다다": "202699999"} and m.number_from["나나"] == "회의 서명부.pdf"
    assert m.side_numbers == {"나나", "다다"} and not m.stand_in
    _v, people, _missing = card_erp.meeting_plan(job.items[0], [participants.Member("가가", "100001")])
    assert [(p.name, p.kind, p.emp_no) for p in people] == [("가가", "part", "100001"), ("나나", "external", ""), ("다다", "external", "")]
    plan = card_erp.plan_item(job.items[0], 0, [participants.Member("가가", "100001")])
    outside = next(e for e in plan.entries if e.label == "외부참석자")
    assert "다른 서류(회의 서명부.pdf)에 번호 202600002" in outside.check and not any(e.label == "내부참석자" for e in plan.entries)


def test_meeting_without_minutes_uses_the_sign_sheet_numbers_and_names(tmp_path):
    """회의록이 없는 회의비(결과보고 · 서명부로 명단) — 서명부의 번호는 명단의 번호로 쓰고, 번호가 없는 사람은 이름으로 찾는다(담당자 2026-12-18)."""
    period = tmp_path / "26-09(09.09. ~ 10.08.)"
    folder = period / "기타운영경비 17 0915 데이터 특강"
    touch(folder / "0915 영수증.pdf")
    touch(folder / "특강 결과보고.pdf")
    touch(folder / "특강 서명부.pdf")
    report = "특강 결과 보고\n1. 행사명: 데이터 특강\n2. 일시: 2026. 9. 15.(화) 14:00 ~ 16:00\n3. 장소: 사업단 세미나실\n" \
             "4. 주요 내용: 데이터 보안 사례를 함께 살펴보고 실습하였음.\n"
    sheet = "참석자 서명부\n연번 소속 성명 학번 서명\n1 가나다학과 나나 202600002 (서명)\n2 가나다학과 라라 (서명)\n3 한림대학교 다다 (서명)"
    job = card.load_job(str(period), read_text=reader({"0915 영수증.pdf": RECEIPT, "특강 결과보고.pdf": report, "특강 서명부.pdf": sheet}))
    m = job.items[0].meeting
    assert m.stand_in and "나나" not in m.side_numbers and m.numbers.get("나나") == "202600002"
    _v, people, _missing = card_erp.meeting_plan(job.items[0], [])
    assert [(p.name, p.kind, p.emp_no, p.by_name) for p in people] == [("나나", "internal", "202600002", False), ("라라", "internal", "", True),
                                                                       ("다다", "external", "", False)]


def test_classify_uses_the_evidence_number_before_the_name():
    members = [participants.Member("라", "200001"), participants.Member("라", "200002"), participants.Member("가", "100001")]
    numbers = {"라": "200002", "가": "202600009", "신": "202600005", "외": "202600006"}
    got = participants.classify([("", "라"), ("", "가"), ("", "신"), ("한림대학교", "외"), ("", "무")], members, numbers,
                                {"신": "서명부.pdf"})
    by = {p.name: p for p in got}
    assert (by["라"].kind, by["라"].emp_no, by["라"].note) == ("part", "200002", "")        # 동명이인이어도 번호로 한 사람
    # 번호가 명단의 직번과 달라도 이름이 명단에 하나면 참여인력(담당자 2026-11-12) — 확인할 것으로
    assert (by["가"].kind, by["가"].emp_no) == ("part", "100001") and "직번(100001)과 다르지만" in by["가"].hint
    assert (by["신"].kind, by["신"].emp_no, by["신"].no_from) == ("internal", "202600005", "서명부.pdf")
    # 소속은 보지 않는다 — 회의록 명단에 학번이 있으면 내부참석자(그 번호로만 찾는다), 없으면 외부참석자(담당자 2026-12-18)
    assert (by["외"].kind, by["외"].emp_no) == ("internal", "202600006")
    assert (by["무"].kind, by["무"].emp_no, by["무"].org) == ("external", "", participants.NO_ORG)
    # 번호가 없거나 같은 이름 누구와도 다르면 — 명단의 같은 이름이 둘이면 사람에게
    assert participants.classify([("", "라")], members)[0].note.startswith("참여인력 명단에 같은 이름이 2명")
    assert participants.classify([("", "라")], members, {"라": "202600001"})[0].note.startswith("참여인력 명단에 같은 이름이 2명")


def test_finder_windows_search_internal_only_by_number():
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    pages = {"http://erp.test/minutes": MINUTES_WITH_FINDERS, "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": MULTI_WINDOW}
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            # 검색 칸에 넣은 말을 회의록등록 창에 모은다 — 번호가 먼저인지
            record = "function search() { const q0 = (document.getElementById('SEARCH_NM') || document.getElementById('EMP_NM')).value.trim(); " \
                     "(window.opener.qs = window.opener.qs || []).push(q0); "
            pages = {url: body.replace("function search() { ", record, 1) for url, body in pages.items()}
            context.route("http://erp.test/**", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8",
                                                                            body=pages[route.request.url]))
            context.on("dialog", lambda d: d.dismiss())
            minutes = context.new_page()
            minutes.goto("http://erp.test/minutes")
            people = [participants.Attendee("바", "", "part", "100004", no_from=participants.ROSTER),      # 목록 그대로에서 직번으로 — 검색 없이
                      participants.Attendee("마", "", "internal", "100009", no_from="서명부.pdf"),         # 인적정보조회에서 번호로
                      participants.Attendee("라", "마바사학과", "internal", "999999", no_from="회의록 표")]  # 번호로 0줄 → 건너뜀(이름으로 다시 찾지 않음)
            wait = lambda s: minutes.wait_for_timeout(int(s * 1000))  # noqa: E731
            lines: list[str] = []
            names = lambda: [x["name"] for x in card_erp._inside_names(minutes)]  # noqa: E731
            report = attendees.add(minutes, people, lines.append, wait, names)
            # 담당자 2026-12-18 "내부참석자 등록시 학번을 검색하고 학번 검색이 되지 않으면 건너뛰기" — 외부참석자로 넣는 것은 card_erp
            assert report.added == ["바", "마"] and report.left == {"라": attendees.NO_NOT_FOUND}
            assert minutes.evaluate("window.qs") == ["100009", "999999"]   # 참여인력선택은 검색하지 않았다(목록 그대로에서 직번) · 이름 검색 없음
            assert any("직번 · 목록 그대로" in line for line in lines) and any("인적정보 찾기(번호)" in line for line in lines)
            assert not any(n in line for line in lines for n in ("100004", "100009", "999999", "202400001"))   # 기록에 번호 없음
            on = card_erp._inside_names(minutes)
            assert [(x["kind"], x["name"], x["no"]) for x in on] == [("part", "바", "100004"), ("internal", "나", "100002"),   # 나: 처음부터 있던 줄
                                                                        ("internal", "마", "100009")]
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


def _server(pages: dict):
    """모의 ERP 응답 — Playwright 는 처리기의 인자가 둘이면 요청을 둘째로 넘기므로 인자 하나짜리 함수로."""
    def serve(route):
        body = pages.get(route.request.url)
        route.fulfill(status=200 if body is not None else 404, content_type="text/html; charset=utf-8", body=body or "")
    return serve


def test_internal_attendee_is_checked_with_the_mouse_and_never_confirmed_with_an_empty_basket():
    """2026-11-11 20:18 실제: 인적정보조회에서 화면 스크립트로 누른 체크가 '고른 사람' 표에 쌓이지 않아 [확인] 에 '선택된 내역이 없습니다' —
    내부참석자를 하나도 못 넣었다. 이제 사람처럼 마우스로 체크하고(진짜 입력만 받는 창도 됨), 표가 비면 [확인] 을 누르지 않고 까닭을 남긴다."""
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    click = "onclick=\"pick(' + i + ', this)\""
    trusted = MULTI_WINDOW.replace(click, "onclick=\"if (event.isTrusted) pick(' + i + ', this)\"")
    never = MULTI_WINDOW.replace(click, "")
    assert trusted != MULTI_WINDOW and never != MULTI_WINDOW
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            for window, picked in ((trusted, True), (never, False)):
                pages = {"http://erp.test/minutes": MINUTES_WITH_FINDERS, "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": window}
                context = browser.new_context()
                context.route("http://erp.test/**", _server(pages))
                alerts: list[str] = []
                context.on("dialog", lambda d: (alerts.append(d.message), d.dismiss()))
                minutes = context.new_page()
                minutes.goto("http://erp.test/minutes")
                wait = lambda s, m=minutes: m.wait_for_timeout(int(s * 1000))  # noqa: E731
                lines: list[str] = []
                names = lambda m=minutes: [x["name"] for x in card_erp._inside_names(m)]  # noqa: E731
                report = attendees.add(minutes, [participants.Attendee("라", "마바사학과", "internal", "202400001")], lines.append, wait, names)
                if picked:
                    assert report.added == ["라"] and alerts == []
                else:
                    assert report.added == [] and "'고른 사람' 표에 들어가지 않음" in report.left["라"] and alerts == []   # [확인] 을 누르지 않았다
                    assert any("체크된 줄 1 · 고른 사람 칸 0" in line for line in lines)
                    assert len(context.pages) == 1                                   # 그 창은 닫았다
                context.close()
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


def _arrow_window(down_name: str, up_name: str) -> str:
    """체크만으로는 '고른 사람' 표가 비고 ⬇ 를 눌러야 담기는 인적정보조회(담당자 그림 2026-11-11 — 목록과 표 사이 오른쪽에 글자 없는 ⬇ · ⬆)."""
    arrows = ('<div style="text-align:right">'
              f'<a href="#none" onclick="{down_name}()" style="display:inline-block;width:20px;height:20px;background:#e33"></a> '
              f'<a href="#none" onclick="{up_name}()" style="display:inline-block;width:20px;height:20px;background:#33e"></a></div>')
    script = (f"function {down_name}() {{ setTimeout(() => {{ for (const r of document.querySelectorAll('.jgrid-row')) {{"
              " if (!r.querySelector('input').checked) continue; const p = shown[+r.getAttribute('r')]; const tr = document.createElement('tr');"
              " tr.innerHTML = '<td>' + p[1] + '<input type=\"hidden\" name=\"CFRC_IN_EMP_NO\" value=\"' + p[0] + '\"></td><td>' + p[3] + '</td>';"
              " document.getElementById('basket').appendChild(tr); } }, 200); }\n"
              f"function {up_name}() {{ document.querySelectorAll('#basket tr:not(:first-child)').forEach(tr => tr.remove()); }}\n")
    window = MULTI_WINDOW.replace("onclick=\"pick(' + i + ', this)\"", "")
    window = window.replace('<table id="basket">', arrows + '<table id="basket">', 1)
    return window.replace("draw();\n</script>", script + "draw();\n</script>", 1)


def test_internal_attendee_is_moved_down_into_the_basket_with_the_arrow():
    """2026-11-11 담당자 그림: 줄은 체크됐는데 '고른 사람' 표가 비어 있었다 — 목록과 표 사이의 ⬇ 로 담는다. 이름으로 '내림' 을 알면 그것,
    모르면 왼쪽부터(그림에서 ⬇ 이 왼쪽). '올림' 으로 보이는 것은 누르지 않는다."""
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            for down, up in (("fn_moveDown", "fn_moveUp"), ("fnA", "fnB"), ("fnA", "fn_up")):
                window = _arrow_window(down, up)
                assert "pick(' + i" not in window and down + "()" in window
                pages = {"http://erp.test/minutes": MINUTES_WITH_FINDERS, "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": window}
                context = browser.new_context()
                context.route("http://erp.test/**", _server(pages))
                alerts: list[str] = []
                context.on("dialog", lambda d: (alerts.append(d.message), d.dismiss()))
                minutes = context.new_page()
                minutes.goto("http://erp.test/minutes")
                wait = lambda s, m=minutes: m.wait_for_timeout(int(s * 1000))  # noqa: E731
                lines: list[str] = []
                names = lambda m=minutes: [x["name"] for x in card_erp._inside_names(m)]  # noqa: E731
                report = attendees.add(minutes, [participants.Attendee("라", "", "internal", "202400001", no_from="서명부.pdf")],
                                       lines.append, wait, names)
                assert report.added == ["라"] and alerts == [], (down, up, lines)
                assert any("⬇ 로 '고른 사람' 표에 담음" in line for line in lines)
                assert not any("202400001" in line for line in lines)       # 기록에 번호 없음
                on = card_erp._inside_names(minutes)
                assert [(x["kind"], x["no"]) for x in on if x["name"] == "라"] == [("internal", "202400001")]
                context.close()
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


def _batch_run(window: str, people: list):
    """인적정보조회 창 하나로 여러 사람 — (보고, 기록 줄, 창이 열린 수, 알림, 회의록등록 표의 내부참석자). 브라우저가 없으면 건너뛴다."""
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            pages = {"http://erp.test/minutes": MINUTES_WITH_FINDERS, "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": window}
            context = browser.new_context()
            context.route("http://erp.test/**", _server(pages))
            alerts: list[str] = []
            opened: list = []
            context.on("dialog", lambda d: (alerts.append(d.message), d.dismiss()))
            context.on("page", opened.append)
            minutes = context.new_page()
            minutes.goto("http://erp.test/minutes")
            wait = lambda s: minutes.wait_for_timeout(int(s * 1000))  # noqa: E731
            lines: list[str] = []
            names = lambda: [x["name"] for x in card_erp._inside_names(minutes)]  # noqa: E731
            report = attendees.add(minutes, people, lines.append, wait, names)
            inside = [(x["name"], x["no"]) for x in card_erp._inside_names(minutes) if x["kind"] == "internal"]
            pages_left = len(context.pages)
            browser.close()
            return report, lines, len(opened) - 1, alerts, inside, pages_left
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


def test_internal_attendees_go_into_one_finder_window_and_one_confirm():
    """담당자 2026-12-16 그림 — 인적정보조회는 여러 사람을 차례로 검색해 체크 · 빨간 ⬇ 로 '고른 사람' 표에 담았다가 [확인] 한 번에 등록한다
    (전에는 사람마다 창을 열고 닫아 39명에 6분). 같은 이름 둘을 이어 찾아 결과 목록이 그대로면 앞 사람의 체크를 끄고 고른다."""
    window = _arrow_window("fn_moveDown", "fn_moveUp")
    # 결과가 같으면 다시 그리지 않는 목록(앞 사람의 체크가 남는다)
    window = window.replace("shown = all.filter(p => p[1] === q || p[0] === q); setTimeout(draw, 100);",
                            "const next = all.filter(p => p[1] === q || p[0] === q); if (JSON.stringify(next) === JSON.stringify(shown)) return;"
                            " shown = next; setTimeout(draw, 100);", 1)
    assert "JSON.stringify(next)" in window
    # 이름으로 찾는 사람은 회의록 없는 회의비(결과보고 · 서명부 명단)에서만(by_name — 담당자 2026-12-18)
    people = [participants.Attendee("라", "마바사학과", "internal", by_name=True),   # 같은 이름 셋 중 소속으로
              participants.Attendee("라", "산학협력단", "internal", by_name=True),   # 같은 검색 결과 — 앞 체크를 끄고 이 줄
              participants.Attendee("사", "", "internal", by_name=True),           # 졸업 하나뿐 — 안 고른다(창은 그대로 다음 사람)
              participants.Attendee("마", "", "internal", "100009", no_from="서명부.pdf")]
    report, lines, opened, alerts, inside, pages_left = _batch_run(window, people)
    assert opened == 1, lines                                               # 창은 한 번만
    assert report.added == ["라", "라", "마"] and set(report.left) == {"사"} and alerts == []
    assert inside == [("나", "100002"), ("라", "202400001"), ("라", "200001"), ("마", "100009")]
    assert any("남은 체크 1개를 껐습니다" in line for line in lines)
    assert sum("⬇ 단추를 찾습니다" in line for line in lines) == 1         # 단추 모양은 처음 한 번만 기록
    assert pages_left == 1
    assert not any(n in line for line in lines for n in ("202400001", "200001", "100009", "마바사학과"))


def test_a_stray_person_in_the_basket_stops_the_confirm():
    """⬇ 뒤 '고른 사람' 표에 앱이 담지 않은 사람이 들어가면 [확인] 하지 않는다 — 회의록에 엉뚱한 사람이 남지 않게(⬆ 는 누르지 않음)."""
    window = _arrow_window("fn_moveDown", "fn_moveUp")
    stray = ("let strayed = false; function addStray() { if (strayed) return; strayed = true; const tr = document.createElement('tr');"
             " tr.innerHTML = '<td>사<input type=\"hidden\" name=\"CFRC_IN_EMP_NO\" value=\"300001\"></td><td>아자학과</td>';"
             " document.getElementById('basket').appendChild(tr); }\n")
    window = window.replace("function fn_moveDown() { setTimeout(() => {", stray + "function fn_moveDown() { setTimeout(() => { addStray();", 1)
    assert "addStray();" in window
    people = [participants.Attendee("라", "마바사학과", "internal", "202400001"), participants.Attendee("마", "", "internal", "100009")]
    report, lines, opened, alerts, inside, pages_left = _batch_run(window, people)
    assert report.added == [] and set(report.left) == {"라", "마"}
    assert all("회의록에 없는 사람이 함께 들어가" in why for why in report.left.values())
    assert inside == [("나", "100002")] and alerts == [] and pages_left == 1      # [확인] 없이 창만 닫았다


# ── 회의비 · 다과비 1인 한도와 다과비 칸 (담당자 2026-11-11) ─────────────────────────────────────────────
def test_need_heads_is_cost_over_the_per_person_limit_rounded_up():
    """16만원이면 4명 이상(1인 5만원). 한도가 없으면 따지지 않는다."""
    assert card_erp.need_heads(160000, 50000) == 4
    assert card_erp.need_heads(150000, 50000) == 3 and card_erp.need_heads(150001, 50000) == 4
    assert card_erp.need_heads(30000, 50000) == 1
    assert card_erp.need_heads(0, 50000) == 0 and card_erp.need_heads(160000, 0) == 0


def test_choose_any_skips_people_already_in_the_tables_inactive_rows_and_other_periods():
    rows = [{"k_EMP_NO": "100001", "k_EMP_NM": "가", "k_WORK_STS_NM": "재직(직원)"},
            {"k_EMP_NO": "100002", "k_EMP_NM": "나", "k_WORK_STS_NM": "퇴직"},
            {"k_EMP_NO": "100003", "k_EMP_NM": "다", "k_PART_TRM_DT": "2025-03-01 ~ 2026-02-28"},
            {"k_EMP_NO": "100004", "k_EMP_NM": "라", "k_PART_TRM_DT": "2026-03-01 ~ 2027-02-28"},
            {"k_EMP_NO": "100004", "k_EMP_NM": "라"},                       # 같은 사람 두 줄
            {"k_EMP_NO": "100005", "k_EMP_NM": "마"},
            {"k_EMP_NO": "100006", "k_EMP_NM": "바"}]
    day = D(2026, 10, 12)
    assert attendees.choose_any(rows, 5, ["가"], day=day) == [3, 5, 6]          # 가: 이미 있음 · 나: 퇴직 · 다: 참여기간 밖 · 라 둘째 줄: 같은 사람
    assert attendees.choose_any(rows, 2, [], taken_nos=["100001"], day=day) == [3, 5]
    assert attendees.choose_any(rows, 9, [], day=None) == [0, 2, 3, 5, 6]      # 회의일을 모르면 참여기간은 안 본다
    assert attendees.choose_any(rows, 0, []) == []


def test_snack_is_read_from_folder_minutes_then_shop_name():
    m = card.Minutes(merchant="가나다 식당", agenda="운영 회의", content=["다과를 곁들여 운영 현황을 논의하였음."])
    assert card.snack_of("09_ 1015 다과 운영회의", None, "") == (True, "폴더 이름")
    assert card.snack_of("09_ 1015 식비 운영회의", m, "스타벅스 춘천점") == (False, "폴더 이름")     # 사람이 적은 것이 먼저
    assert card.snack_of("09_ 1015 운영회의", m, "가나다 식당") == (True, "회의록")
    assert card.snack_of("09_ 1015 운영회의", card.Minutes(content=["식사와 다과"]), "") == (False, "")    # 둘 다 있으면 모름
    assert card.snack_of("09_ 1015 운영회의", None, "스타벅스 춘천점") == (True, "가맹점 '스타벅스 춘천점'")
    assert card.snack_of("09_ 1015 운영회의", None, "가나다 식당") == (False, "")


def test_plan_says_snack_and_arbitrary_people_for_the_per_person_limit(tmp_path):
    job, item = _meeting_item(tmp_path, attendees=[{"org": "강원대학교", "name": "가"}, {"org": "가나다학과", "name": "나"}],
                              content=["운영 현황과 일정을 함께 논의하였음.", "다음 회의 날짜를 정하였음."])
    item.amount, item.snack, item.snack_from = 160000, True, "폴더 이름"
    plan = card_erp.plan_item(item, 0, [])
    text = "\n".join(plan.lines)
    assert "다과비(폴더 이름) — 회의록등록 창에서 식비청구 '아니오' · 회의비(다과)(B) 160,000원" in text
    assert "1인 50,000원 한도로 4명 이상 필요 — 회의록 2명, 2명은 참여인력에서 임의로 넣고 저장(확인 필요)" in text
    assert any("2명을 참여인력에서 임의로 넣음" in r for r in plan.review)


CARD_FORM = """<html><body>
<input id="REQ_PTCL" value=""><span id="REQ_DIV_LNK"></span>
<input type="button" id="btn_addEvid2" value="신규등록" onclick="window.open('http://erp.test/minutes', 'mw', 'width=900,height=700')">
<script>function fn_evidCallback(t) { document.getElementById('REQ_PTCL').value = t; document.getElementById('REQ_DIV_LNK').textContent = t; }</script>
</body></html>"""

MEETING_FIELDS = """
<input id="CFRC_DT" class="text dis" value="2026-10-12" readonly><input id="WEEKEND" value="월요일" readonly>
<input id="CFRC_PLCE" class="text"><textarea id="CFRC_PURS"></textarea><textarea id="CFRC_CONT"></textarea><input id="RMK" class="text">
<input type="hidden" id="CARD_ADDR" value="강원 춘천시 가나다로 1">
<label><input type="radio" id="MEAL_REQ_YN_1" name="MEAL_REQ_YN" class="radio" checked>예</label>
<label><input type="radio" id="MEAL_REQ_YN_2" name="MEAL_REQ_YN" class="radio">아니오</label>
<input id="MEAL_COST" class="text num" value="160,000" onkeyup="sum()"><input id="SNACK_COST" class="text num" onkeyup="sum()">
<input id="MEAL_SNACK_COST" class="text num dis" value="160,000" readonly>
<input type="hidden" id="CFRC_LIMITED_YN" value="Y"><input type="hidden" id="CFRC_LIMITED_AMT" value="50000">
<a id="save" name="save" href="javascript:" onclick="save()">저장</a>
"""
MEETING_SCRIPT = """
function num(v) { return parseInt(String(v || '').replace(/[^0-9]/g, '') || '0'); }
function sum() { MEAL_SNACK_COST.value = (num(MEAL_COST.value) + num(SNACK_COST.value)).toLocaleString(); }
function heads() { return document.querySelectorAll('#rtaskTb tr.generated, #rtaskTb1 tr.generated').length +
  Array.from(document.querySelectorAll('#rtaskTb2 tr.generated input[name=CFRC_OUT_EMP_NM]')).filter(e => e.value.trim()).length; }
function save() { if (!confirm('저장하시겠습니까?')) return;
  if (num(MEAL_SNACK_COST.value) / heads() > num(CFRC_LIMITED_AMT.value)) { alert('1인당 회의비가 한도를 넘습니다.'); return; }
  opener.saved = {heads: heads(), meal: num(MEAL_COST.value), snack: num(SNACK_COST.value), no: MEAL_REQ_YN_2.checked};
  opener.fn_evidCallback('회의일자:20261012/ 회의장소:' + CFRC_PLCE.value); window.close(); }
</script></body></html>"""
MEETING_WINDOW = (MINUTES_WITH_FINDERS.replace('<input type="button" id="btnRowAdd2"', MEETING_FIELDS + '<input type="button" id="btnRowAdd2"', 1)
                  .replace("</script></body></html>", MEETING_SCRIPT))


def test_one_participant_is_added_when_nobody_from_the_minutes_is_on_the_participant_list():
    """담당자 PC 2026-11-12 14:47 — 회의록 사람을 모두 내부참석자로 넣고 [저장] 하자 ERP 가 '참여인력은 필수입력값 입니다' 로 막았고 창이 그대로 열려 멈췄다.
    참여인력이 한 명도 없으면 참여인력선택에서 한 명을 임의로 넣고 확인할 것으로 남긴 뒤 저장한다(사람 수는 1인 한도로는 넉넉해도)."""
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    pages = {"http://erp.test/card": CARD_FORM, "http://erp.test/minutes": MEETING_WINDOW.replace('value="160,000"', 'value="50,000"'),
             "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": MULTI_WINDOW}
    item = card.CardItem(folder="x", name="261012_(17)_가나다", code="07", used=D(2026, 10, 12), amount=50000, req_div="17",
                         meeting_region="춘천",
                         meeting=card.Minutes(start="17:00", end="18:00", place="공학관 413호", agenda="실습 준비",
                                              content=["멘토링에서 안내받은 내용으로 실습 준비 사항을 논의하였음."],
                                              attendees=[("마바사학과", "라")], numbers={"라": "202400001"}))
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8",
                                                                            body=pages[route.request.url]))
            page = context.new_page()
            page.goto("http://erp.test/card")
            wait = lambda s: page.wait_for_timeout(int(s * 1000))  # noqa: E731
            logs: list[str] = []
            asked: list[str] = []
            result = card_erp.ItemResult(index=0, name=item.name)
            ok, why = card_erp._minutes(page, page.main_frame, item, logs.append, lambda m: asked.append(m) or False, wait, [], result, [])
            assert (ok, asked) == (True, []), (why, asked, logs)
            assert any("1번째 사람: 내부참석자로 — 목록 3줄에 같은 이름이 없음" in line for line in logs), logs
            arbitrary = [r for r in result.review if r.startswith("임의로 넣은 참여인력(확인 필요): 가")]
            assert arbitrary and "ERP 는 참여인력이 한 명 이상이어야 저장되는데" in arbitrary[0], result.review
            assert page.evaluate("window.saved")["heads"] == 3                         # 창에 있던 사람 · 라 · 임의 1명
            assert [c.get("k_EMP_NO") for c in result.part_list or []] == ["100001", "100002", "100004"]   # 읽은 ERP 목록을 결과에 남김(미리 보기용)
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


def test_real_erp_arrows_are_told_apart_by_their_picture_not_their_alt_text():
    """실제 ERP(2026-11-12 기록): ⬆ 은 <img id=btnRowDel alt='추가' src=…funup…>, ⬇ 은 <img id=btnRowAdd alt='삭제' src=…fundown…> — alt 가 거꾸로라
    글자로만 가리면 ⬆ 을 먼저 눌렀다. 그림 주소 · id 로 가려 ⬇ 만 누른다."""
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    window = _arrow_window("fnA", "fnB")
    window = window.replace('<a href="#none" onclick="fnA()" style="display:inline-block;width:20px;height:20px;background:#e33"></a> ',
                            "").replace('<a href="#none" onclick="fnB()" style="display:inline-block;width:20px;height:20px;background:#33e"></a>',
                                        '<img id="btnRowDel" class="f_right" alt="추가" width="20" height="20" style="cursor:pointer" '
                                        'src="../../img/comm/button/btn_bg_funup_off.gif" onclick="window.opener.upPressed = true; fnB()"> '
                                        '<img id="btnRowAdd" class="f_right" alt="삭제" width="20" height="20" style="cursor:pointer" '
                                        'src="../../img/comm/button/btn_bg_fundown_off.gif" onclick="fnA()">')
    assert "btnRowDel" in window and "fnA()" in window
    pages = {"http://erp.test/minutes": MINUTES_WITH_FINDERS, "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": window}
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", _server(pages))
            context.on("dialog", lambda d: d.dismiss())
            minutes = context.new_page()
            minutes.goto("http://erp.test/minutes")
            wait = lambda s, m=minutes: m.wait_for_timeout(int(s * 1000))  # noqa: E731
            lines: list[str] = []
            names = lambda m=minutes: [x["name"] for x in card_erp._inside_names(m)]  # noqa: E731
            report = attendees.add(minutes, [participants.Attendee("라", "", "internal", "202400001", no_from="서명부.pdf")],
                                   lines.append, wait, names)
            assert report.added == ["라"], lines
            arrows = next(line for line in lines if "⬇ 단추를 찾습니다" in line)
            assert "[up] img btnRowDel" in arrows and "[down] img btnRowAdd" in arrows
            assert not minutes.evaluate("window.upPressed")                       # ⬆ 은 누르지 않았다
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


def test_snack_and_per_person_limit_fill_arbitrary_participants_and_save_without_asking():
    """다과비 16만원(1인 5만원 — 4명) · 회의록 참석자 둘 중 하나는 학번으로 찾지 못해 외부참석자(소속 = 학번)로 — 식비청구 '아니오' · 다과 칸에 금액,
    참여인력에서 한 명을 임의로 채워 4명으로 저장하고, 못 찾은 사람 · 임의로 넣은 사람을 '확인 필요' 로 남긴다. 노란 띠로 묻지 않는다."""
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    pages = {"http://erp.test/card": CARD_FORM, "http://erp.test/minutes": MEETING_WINDOW, "http://erp.test/part": PART_WINDOW,
             "http://erp.test/multi": MULTI_WINDOW}
    item = card.CardItem(folder="x", name="09_ 1012 다과 운영회의", code="09", used=D(2026, 10, 12), amount=160000, req_div="17",
                         snack=True, snack_from="폴더 이름", meeting_region="춘천",
                         meeting=card.Minutes(start="10:00", end="11:00", place="사업단 회의실", agenda="운영 회의",
                                              content=["사업단 운영 현황과 하반기 일정을 논의하였음."],
                                              attendees=[("가나다학과", "가"), ("", "사")],
                                              numbers={"사": "300009"}, number_from={"사": "회의록 표"}))
    members = [participants.Member("가", "100001", "가나다학과")]
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8",
                                                                            body=pages[route.request.url]))
            page = context.new_page()
            page.goto("http://erp.test/card")
            wait = lambda s: page.wait_for_timeout(int(s * 1000))  # noqa: E731
            logs: list[str] = []
            asked: list[str] = []
            result = card_erp.ItemResult(index=0, name=item.name)
            ok, why = card_erp._minutes(page, page.main_frame, item, logs.append, lambda m: asked.append(m) or False, wait, [], result, members)
            assert (ok, asked) == (True, []), (why, asked, logs)
            saved = page.evaluate("window.saved")
            assert saved == {"heads": 4, "meal": 0, "snack": 160000, "no": True}       # 나(창에 있던 사람) · 가 · 사(외부) · 임의 1명
            assert any("다과비(폴더 이름) — 식비청구 '아니오' · 회의비(다과) 160,000원" in line for line in result.lines)
            # 학번으로 못 찾은 사람은 건너뛰고 외부참석자(소속 = 학번)로 — 검토필요(담당자 2026-12-18)
            assert any(r.startswith("사(학번 · 사번 300009): 그 학번 · 사번으로 찾은 사람이 없음") and "검토필요" in r for r in result.review)
            assert not any(r.startswith("회의록에서 못 정한 사람") for r in result.review)
            assert any("✓ 외부참석자: 사 · 300009" in line for line in logs)          # 외부참석자 표에 성명 · 소속(학번)
            # 차례 — 참여인력 먼저, 그다음 내부참석자(학번), 외부참석자는 맨 뒤(건너뛴 사람까지)
            at = lambda word: next(i for i, line in enumerate(logs) if word in line)  # noqa: E731
            assert at("참여인력 찾기(") < at("인적정보 찾기(번호)") < at("외부참석자: 사")
            arbitrary = [r for r in result.review if r.startswith("임의로 넣은 참여인력(확인 필요): 바")]
            assert arbitrary and "1인 50,000원 한도로 4명 이상 필요" in arbitrary[0]
            assert not any("회의록에 없는 참여인력: 바" in r for r in result.review)            # 임의로 넣은 사람은 따로 알린다
            assert not any(n in line for line in logs for n in ("100004", "바 ", "'바'"))      # 기록에 사번 · 이름 없음
            assert any("임의로 1명 넣음" in line for line in logs)
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


# ── 미리 보기도 참여인력을 가리게 — 넣을 때 읽은 ERP 참여인력 목록을 과제마다 기억 (담당자 2026-11-12) ──────────────
def test_erp_participant_list_is_remembered_per_project_and_used_by_the_preview():
    """담당자 2026-11-12 미리 보기 그림 — 참여연구원 명단 파일이 없어 참여인력 두 사람이 '내부참석자' 로 보였다("참여인력인데").
    넣을 때 회의록등록 창에서 읽은 ERP 참여인력 목록을 과제마다 남기고, 미리 보기는 그 목록으로 나눈다. 이름 · 번호는 가짜."""
    rows = [{"k_EMP_NO": "100001", "k_EMP_NM": "가", "k_BLNG_DEPT_NM": "가나다학과"},
            {"k_EMP_NO": "100002", "k_EMP_NM": "나 ", "k_BLNG_DEPT_NM": "자유전공학부"},
            {"k_EMP_NO": "", "k_EMP_NM": ""}]
    assert participants.remembered("202408470003") == ([], "")
    assert participants.remember_list("2024-0847-0003", rows) == 2                # 이름 없는 줄은 뺌 · 과제번호는 숫자만
    members, at = participants.remembered("202408470003")
    assert [(m.name, m.emp_no, m.dept) for m in members] == [("가", "100001", "가나다학과"), ("나", "100002", "자유전공학부")] and at
    assert participants.remembered("202409710003") == ([], "")                  # 다른 과제는 따로
    assert participants.remember_list("202408470003", []) == 0 and participants.remembered("202408470003")[0]   # 빈 목록으로 지우지 않음
    # 같은 이름은 앞 목록(ERP)의 것만 — 명단 파일과 겹쳐 '같은 이름 둘' 이 되지 않게
    both = participants.merged(members, [participants.Member("가", "999999"), participants.Member("다", "100003")])
    assert [(m.name, m.emp_no) for m in both] == [("가", "100001"), ("나", "100002"), ("다", "100003")]
    # 미리 보기: 명단이 있으면 이름이 명단에 있는 사람이 참여인력으로(소속은 보지 않음 — 2026-12-18), 없으면 '미리 보기에서는 못 가림'
    item = card.CardItem(folder="x", name="261012_(17)_회의", req_div="17", amount=100000, used=D(2026, 10, 12),
                         meeting=card.Minutes(attendees=[("가나다학과", "가"), ("자유전공학부", "나"), ("한림대학교", "가"), ("", "라")]))
    plan = card_erp.plan_item(item, 0, both)
    part = next(e for e in plan.entries if e.label == "참여인력")
    assert part.value.startswith("3명: 가(100001)") and "참여인력 명단으로 나눔" in part.source and "동명이인" in part.check
    assert next(e for e in plan.entries if e.label == "외부참석자").value.startswith("1명: 라")   # 학번 없는 사람은 외부
    bare = card_erp.plan_item(item, 0, [])
    outside = next(e for e in bare.entries if e.label == "외부참석자")
    assert outside.value.startswith("4명") and "미리 보기에서는 참여인력을 가리지 못함" in outside.check
    assert "참여인력 명단이 아직 없음" in outside.source


def test_popup_mismatch_compares_the_window_with_the_picked_payment():
    popup = {"CFRC_DT": "2026-10-12", "MEAL_COST": "160,000", "SNACK_COST": "",
             "CARD_USE_SITE": "가나다 식당(사용일:2026-10-12 14:30:05)(강원 춘천시 가나다로 1)"}
    same = {"EXP_DT": "20261012", "REQ_AMT": "160000", "BUY_WHERE": "가나다 식당", "USED_TIME": "143005"}
    assert card_erp.popup_mismatch(popup, same) == ""
    assert card_erp.popup_mismatch(dict(popup, MEAL_COST="0", SNACK_COST="160,000"), same) == ""      # 다과로 옮긴 창도 같은 결제 건
    assert card_erp.popup_mismatch(popup, dict(same, EXP_DT="2026-10-15")) == "회의일자 10-12 · 사용일 10-15"
    assert "회의비 160,000원 · 청구액 50,000원" in card_erp.popup_mismatch(popup, dict(same, REQ_AMT="50,000"))
    # 같은 날 · 같은 금액의 다른 결제 건 — 가맹점 · 시각으로 가린다
    assert card_erp.popup_mismatch(popup, dict(same, BUY_WHERE="라마바 카페")) == "가맹점이 다름"
    assert card_erp.popup_mismatch(popup, dict(same, USED_TIME="91005")) == "사용 시각이 다름"
    assert card_erp.popup_mismatch({"CFRC_DT": "", "MEAL_COST": ""}, same) == ""                       # 모르는 칸은 견주지 않는다


def test_a_minutes_window_left_open_for_another_payment_is_closed_and_opened_again():
    """2026-11-16 검수 — 앞 결제 건에서 연 회의록등록 창이 남은 채(멈춤 · 사람이 연 창) 다음 결제 건을 넣으면, open_popup 은 '이 화면에서 연 창' 이라
    그대로 썼다(카드청구 화면은 결제 건마다 같은 화면). 그러면 이 결제 건의 회의록이 앞 결제 건의 회의일자 · 금액으로 저장된다.
    지금 고른 결제 건과 창의 회의일자 · 금액이 다르면 닫고 새로 연다."""
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    form = CARD_FORM.replace('<input id="REQ_PTCL" value="">',
                             '<input id="REQ_PTCL" value=""><input id="EXP_DT" value="2026-10-12"><input id="REQ_AMT" value="160,000">'
                             '<input id="BUY_WHERE" value="가나다 식당">')
    fresh = MEETING_WINDOW.replace('value="2026-10-12"', 'value="2026-10-15"').replace('value="160,000"', 'value="50,000"')
    served: list[str] = []
    which = {"stale": True}

    def serve(route):
        url = route.request.url
        if url == "http://erp.test/minutes":
            served.append(url)
            body = MEETING_WINDOW if which["stale"] else fresh      # 처음 연 창은 앞 결제 건(10-12 · 160,000원)
        else:
            body = {"http://erp.test/card": form, "http://erp.test/part": PART_WINDOW, "http://erp.test/multi": MULTI_WINDOW}[url]
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=body)

    item = card.CardItem(folder="x", name="261015_(17)_가나다", code="07", used=D(2026, 10, 15), amount=50000, req_div="17",
                         meeting_region="춘천",
                         meeting=card.Minutes(start="17:00", end="18:00", place="공학관 413호", agenda="실습 준비",
                                              content=["멘토링에서 안내받은 내용으로 실습 준비 사항을 논의하였음."],
                                              attendees=[("마바사학과", "라")], numbers={"라": "202400001"}))
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", serve)
            page = context.new_page()
            page.goto("http://erp.test/card")
            wait = lambda s: page.wait_for_timeout(int(s * 1000))  # noqa: E731
            logs: list[str] = []
            # 앞 결제 건(10-12 · 160,000원)에서 연 창이 남아 있다
            stale, _why = payee.open_popup(page, page.main_frame, "btn_addEvid2", card_erp.MINUTES_PROBE_JS, logs.append)
            stale.wait_for_load_state()
            which["stale"] = False
            page.evaluate("() => { EXP_DT.value = '2026-10-15'; REQ_AMT.value = '50,000'; BUY_WHERE.value = '라마바 식당'; }")
            asked: list[str] = []
            result = card_erp.ItemResult(index=0, name=item.name)
            ok, why = card_erp._minutes(page, page.main_frame, item, logs.append, lambda m: asked.append(m) or False, wait, [], result, [])
            assert (ok, asked) == (True, []), (why, asked, logs)
            assert any("다른 결제 건의 것입니다(회의일자 10-12 · 사용일 10-15 · 회의비 160,000원 · 청구액 50,000원)" in line for line in logs), logs
            assert any("회의록등록 창: 회의일자 2026-10-15" in line for line in logs), logs
            assert stale.is_closed() and len(served) == 2
            assert page.evaluate("window.saved")["meal"] == 50000                      # 새로 연 창(이 결제 건)으로 저장
            # 같은 결제 건의 창이면 그대로 쓴다(다시 열지 않음)
            served.clear()
            again, _why = payee.open_popup(page, page.main_frame, "btn_addEvid2", card_erp.MINUTES_PROBE_JS, logs.append)
            again.wait_for_load_state()
            popup, state, why = card_erp._open_minutes(page, page.main_frame, logs.append, wait)
            assert popup is again and state["CFRC_DT"] == "2026-10-15" and len(served) == 1
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise
