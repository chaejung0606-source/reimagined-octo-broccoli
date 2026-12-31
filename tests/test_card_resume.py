"""카드청구 — 회의내용 ERP 한도 · 출장중인 사람 바꾸기 · Database 오류 다시 누르기 · 멈춘 결제 건만 다시 읽고 이어 넣기(2026-12-14 담당자 기록).

18:49 실제: 결제 건 5 의 회의내용(학생 회의록 PDF, 1,500자)을 넣자 ERP 가 '한글 1000자(영문 2000자) 초과 입력할 수 없습니다.' 를 띄웠고
회의록등록 [저장] 이 Database 오류로 거절됐다. 그 [저장] 때 '김○○ 외 0명이 회의일자(2026-11-12)에 출장중입니다' 도 물었다 —
담당자 "이럴땐 가능한 참여인력 중 아무나 선택해서 넣고 검토필요로 표시하기" · "멈췄다가 다시 넣기 할 때 … 그냥 이어서 안됐던 부분에서 이어서" ·
"이어서 시작할 때는 멈춘 폴더의 파일만 다시 읽고 변경된 파일을 사용하기". 이름 · 번호는 가짜다.
"""
from __future__ import annotations

import datetime as dt
import os
import time

import pytest

from claim_downloader.claims import card, card_erp, minutes_pdf, participants

from test_card_erp import CARD_FORM, MEETING_WINDOW, MULTI_WINDOW, PART_WINDOW

D = dt.date
SENTENCE = "프로젝트 진행 상황을 확인하고 다음 개발 일정을 정하였다. "          # 한글 · 공백 · 마침표


# ── 한도 ─────────────────────────────────────────────────────────────────
def test_erp_counts_wide_letters_twice_and_cuts_at_a_sentence_end():
    assert card_erp.erp_len("가나 ab") == 2 + 2 + 1 + 2
    text = SENTENCE * 60                                                     # 한글 1000자를 넘는다
    cut, was = card_erp.fit_erp(text, 2000, 2)
    assert was and card_erp.erp_len(cut, 2) <= 2000 and cut.endswith("정하였다.")
    assert card_erp.erp_len(cut, 2) >= 2000 * 0.7
    assert card_erp.fit_erp("짧은 내용입니다.", 2000, 2) == ("짧은 내용입니다.", False)
    one = "가" * 1500                                                        # 문장 끝이 없으면 한도에서
    assert card_erp.fit_erp(one, 2000, 2) == ("가" * 1000, True)


def test_the_limit_is_read_from_the_erp_alert_not_hard_coded():
    assert card_erp.limit_from("한글 1000자(영문 2000자) 초과 입력할 수 없습니다.") == (2000, 2)
    assert card_erp.limit_from("한글 500자(영문 1,000자) 초과 입력할 수 없습니다.") == (1000, 2)
    assert card_erp.limit_from("저장하시겠습니까?") is None


def test_plan_cuts_long_content_and_says_so(tmp_path):
    item = card.CardItem(folder=str(tmp_path), name="1112_(17)_돈까스단_2차 멘토링_증빙", code="03", used=D(2026, 11, 12), amount=59700,
                         req_div="17", meeting=card.Minutes(start="13:00", end="14:50", place="서암관 202호", agenda="진행 상황 확인",
                                                            content=[SENTENCE * 30, SENTENCE * 30], attendees=[("가나다학과", "가")]))
    values, _people, _missing = card_erp.meeting_plan(item, [])
    assert card_erp.erp_len(values["CFRC_CONT"]) <= 2000
    cut = card_erp.cut_fields(item, values)
    assert [k for k, _f, _p in cut] == ["CFRC_CONT"]
    note = card_erp.limit_note(*cut[0])
    full = card_erp.full_content(item.meeting)
    assert "회의내용이 ERP 한도(한글 1,000자 · 영문 2,000자)를 넘어" in note and f"(전체 {len(full):,}자)" in note
    plan = card_erp.plan_item(item, 0, [])
    assert any("ERP 한도(한글 1,000자)를 넘어 앞부분만 넣음" in e.check for e in plan.entries), plan.entries
    assert any(r.startswith("회의내용이 ERP 한도") for r in plan.review)


# ── 회의록 PDF 참석자 표 — 프로젝트 이름 · 빈 소속 칸 ─────────────────────────────────
def test_project_title_in_the_attendee_area_is_not_a_person_and_an_empty_org_does_not_take_the_next_row():
    """실제(2026-12-14): 외부참석자 'AI Data Center · 장애 로그 분석 Agent'(프로젝트 이름)와, 소속이 빈 줄이 다음 줄의 '팀장 신○○ AI융합학과' 를
    소속으로 가져가 번호까지 밀린 것."""
    text = ("회의록\n회의일시 2026. 11. 12.(목) 13:00 ~ 14:50\n장소 서암관 202호\n프로젝트명 AI Data Center 장애 로그 분석 Agent\n"
            "참석자\n구분 이름 학과 학번\n멘토 가나\n팀장 다라 가나다학과 202600001\n팀원 마바 가나다학과 202600002\n"
            "AI Data Center 장애 로그 분석 Agent\n회의 내용\n장애 로그를 모아 분석하는 에이전트의 초안을 함께 검토하였다.")
    parsed = minutes_pdf.parse(text)
    assert [(org, name, no) for org, name, no in parsed.people] == [("", "가나", ""), ("가나다학과", "다라", "202600001"),
                                                                    ("가나다학과", "마바", "202600002")], parsed.people


# ── 회의록등록 창 (모의 — test_card_erp 의 MEETING_WINDOW 에 출장 확인 · 글자 한도 · Database 오류를 더함) ──────────────
TRIP_CHECK = """function save() {
  const names = Array.from(document.querySelectorAll('#rtaskTb tr.generated input[name=CFRC_IN_EMP_NM], #rtaskTb1 tr.generated input[name=CFRC_OUT_EMP_NM]'))
    .map(e => e.value.trim()).filter(Boolean);
  const away = names.filter(n => (window.TRIP || []).includes(n));
  if (away.length && !confirm(away[0] + ' 외 ' + (away.length - 1) + '명이 회의일자(2026-10-12)에 출장중입니다.\\n(202400000000 과제에 포함)\\n계속 처리하시겠습니까?')) return;
  if (bytes(CFRC_CONT.value) > 2000) { alert('Database 를 처리하던중 정의되지 않은 오류가 발생하였습니다.'); return; }
  if ((window.DB_FAILS || 0) > 0) { window.DB_FAILS--; alert('Database 를 처리하던중 정의되지 않은 오류가 발생하였습니다.'); return; }
  if (!confirm('저장하시겠습니까?')) return;"""
LIMITS = """
function bytes(s) { let n = 0; for (const c of s) n += c.charCodeAt(0) < 128 ? 1 : 2; return n; }
document.getElementById('CFRC_CONT').addEventListener('keyup', () => { if (bytes(CFRC_CONT.value) > 2000) alert('한글 1000자(영문 2000자) 초과 입력할 수 없습니다.'); });
"""


def _window(trip=(), db_fails=0):
    head = f"<script>window.TRIP = {list(trip)!r}; window.DB_FAILS = {db_fails};</script>".replace("'", '"')
    body = MEETING_WINDOW.replace("value=\"160,000\"", "value=\"50,000\"").replace(
        "function save() { if (!confirm('저장하시겠습니까?')) return;", TRIP_CHECK, 1)
    assert TRIP_CHECK in body
    return body.replace("</script></body></html>", LIMITS + "</script>" + head + "</body></html>")


def _item(content=None, attendees=None, numbers=None):
    return card.CardItem(folder="x", name="261012_(17)_가나다", code="07", used=D(2026, 10, 12), amount=50000, req_div="17",
                         meeting_region="춘천",
                         meeting=card.Minutes(start="17:00", end="18:00", place="공학관 413호", agenda="실습 준비",
                                              content=content or ["멘토링에서 안내받은 내용으로 실습 준비 사항을 논의하였음."],
                                              attendees=attendees or [("가나다학과", "가"), ("마바사학과", "라")],
                                              numbers=numbers or {"라": "202400001"}))


def _run_minutes(window: str, item, members=()):
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    pages = {"http://erp.test/card": CARD_FORM, "http://erp.test/minutes": window, "http://erp.test/part": PART_WINDOW,
             "http://erp.test/multi": MULTI_WINDOW}
    opened = []

    def serve(route):
        if route.request.url.endswith("/minutes"):
            opened.append(time.time())
        body = pages.get(route.request.url)
        route.fulfill(status=200 if body else 404, content_type="text/html; charset=utf-8", body=body or "")

    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", serve)
            page = context.new_page()
            page.goto("http://erp.test/card")
            wait = lambda s: page.wait_for_timeout(int(s * 1000))  # noqa: E731
            logs: list[str] = []
            asked: list[str] = []
            result = card_erp.ItemResult(index=0, name=item.name)
            ok, why = card_erp._minutes(page, page.main_frame, item, logs.append, lambda m: asked.append(m) or False, wait, [], result,
                                        list(members))
            saved = page.evaluate("window.saved || null")
            pages_left = len(context.pages)
            browser.close()
            return ok, why, asked, logs, result, saved, len(opened), pages_left
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise


MEMBERS = [participants.Member("가", "100001", "가나다학과")]


def test_someone_on_a_trip_is_left_out_and_an_arbitrary_participant_takes_the_place():
    ok, why, asked, logs, result, saved, opened, pages_left = _run_minutes(_window(trip=["가"]), _item(), MEMBERS)
    assert (ok, asked) == (True, []), (why, asked, logs)
    assert opened == 2 and pages_left == 1                                     # 출장 확인 창을 '취소' → 창을 닫고 새로 열어 다시
    assert any("출장중입니다" in line and "앱이 '취소'" in line for line in logs), logs
    assert any("회의일자에 출장중인 사람 — 빼고 참여인력을 임의로 넣어" in line for line in logs), logs
    assert saved and saved["heads"] == 3                                       # 창에 있던 나 · 라 · 임의 1명(가는 빠짐)
    trip = [r for r in result.review if r.startswith("회의일자에 출장중인 사람(ERP 알림): 가")]
    assert trip, result.review
    arbitrary = [r for r in result.review if r.startswith("임의로 넣은 참여인력(확인 필요): 바")]
    assert arbitrary and "회의일자에 출장중이라 뺀 사람 1명" in arbitrary[0], result.review
    assert len([r for r in result.review if r.startswith("회의일자에 출장중인 사람")]) == 1   # 앞 시도의 글이 겹치지 않는다


def test_a_person_still_on_a_trip_after_leaving_them_out_is_saved_and_flagged():
    """'나' 는 창을 새로 열어도 처음부터 들어 있는 사람 — 뺄 수 없으니 묻는 대로 [확인] 하고 저장한 뒤 확인할 것으로."""
    ok, why, asked, logs, result, saved, opened, _left = _run_minutes(_window(trip=["가", "나"]), _item(), MEMBERS)
    assert (ok, asked) == (True, []), (why, asked, logs)
    assert opened == 4 and saved                                               # 가 · 나 · 나(또) → 넷째에 그대로 저장
    assert any("뺀 뒤에도 또 나와" in line for line in logs), logs
    assert any("빼고 다시 해도 또 나와 그대로 저장했습니다" in r for r in result.review), result.review


def test_long_content_is_cut_before_typing_so_the_window_saves():
    ok, why, asked, logs, result, saved, opened, _left = _run_minutes(_window(), _item(content=[SENTENCE * 60]), MEMBERS)
    assert (ok, asked) == (True, []), (why, asked, logs)
    assert opened == 1 and saved
    assert not any("초과 입력할 수 없습니다" in line for line in logs)            # 넣기 전에 잘라 알림이 뜨지 않았다
    assert any(r.startswith("회의내용이 ERP 한도(한글 1,000자 · 영문 2,000자)를 넘어") for r in result.review), result.review


def test_an_unknown_limit_is_learned_from_the_erp_alert_and_the_field_cut_again(monkeypatch):
    monkeypatch.setattr(card_erp, "FIELD_LIMITS", {})                          # 한도를 모를 때 — ERP 알림에서 읽는다
    ok, why, asked, logs, result, saved, _opened, _left = _run_minutes(_window(), _item(content=[SENTENCE * 60]), MEMBERS)
    assert (ok, asked) == (True, []), (why, asked, logs)
    assert any("초과 입력할 수 없습니다" in line for line in logs)
    assert any("ERP 알림의 한도(영문 2,000자)로" in line for line in logs), logs
    assert card_erp.FIELD_LIMITS["CFRC_CONT"] == (2000, 2) and saved


def test_a_database_error_on_the_minutes_save_is_pressed_again_in_the_same_window(monkeypatch):
    monkeypatch.setattr(card_erp, "SAVE_AGAIN_WAIT", 0.2)
    ok, why, asked, logs, result, saved, opened, _left = _run_minutes(_window(db_fails=1), _item(), MEMBERS)
    assert (ok, asked) == (True, []), (why, asked, logs)
    assert opened == 1 and saved
    assert any("Database 오류로 거절해" in line and "다시 누릅니다(1/2)" in line for line in logs), logs


# ── 멈춘 결제 건만 다시 읽기 ───────────────────────────────────────────────────
def test_only_the_stopped_payment_folder_is_read_again_and_changed_files_are_named(tmp_path):
    claim = tmp_path / "26-11(11.09. ~ 12.08.)" / "03_[교육연구프로그램개발운영비] 카드 결제 건(26.11.09.~26.12.08.)"
    one = claim / "261109_(17)_가나다_회의"
    two = claim / "261112_(17)_라마바_회의"
    for folder in (one, two):
        folder.mkdir(parents=True)
        (folder / "영수증.jpg").write_bytes(b"x")
    job = card.load_job(str(claim), read_text=lambda _p, pages=3: "")
    sheet = job.sheets[0]
    first, second = sheet.items
    first.status, second.status = "saved", "stopped"
    (two / "회의록.pdf").write_bytes(b"%PDF-1.4")                            # 멈춘 결제 건 폴더에 파일을 더함
    os.utime(two / "영수증.jpg", (time.time() + 5, time.time() + 5))         # 고침
    (one / "다른 것.jpg").write_bytes(b"y")                                    # 저장한 결제 건 폴더는 읽지 않는다
    seen = []
    fresh = card.reread_item(sheet, 1, read_text=lambda p, pages=3: seen.append(os.path.basename(p)) or "")
    assert sheet.items[0] is first and first.status == "saved" and len(first.files) == 1
    assert sheet.items[1] is fresh and fresh.status == "" and fresh.code == "03"
    assert card.files_changed(second, fresh) == ["영수증.jpg", "회의록.pdf"]
    assert all("다른 것" not in name for name in seen)


# ── 멈춘 청구서를 결의서내역에서 띄우기 ───────────────────────────────────────────
def _session(monkeypatch, answers):
    from claim_downloader import navigate, session as session_mod

    calls = []

    def fake_open(_context, project, summary, log, wait, states=(), seq="", find=None, also_summary=False):
        calls.append((seq, summary, also_summary))
        return answers[len(calls) - 1]

    monkeypatch.setattr(navigate, "open_saved_sheet", fake_open)
    s = object.__new__(session_mod.ErpSession)
    logs: list[str] = []
    s.log = logs.append
    s._wait = lambda _s: None

    class Page:
        context = object()

    s.page = Page()
    return s, calls, logs


def test_the_stopped_card_claim_is_looked_up_by_number_or_summary_in_one_read(monkeypatch):
    from claim_downloader import navigate
    sheet = card.CardSheet("03", None, None, items=[card.CardItem(folder="a", name="가", status="saved")])
    sheet.req_cnt = "478"
    frame = object()
    monkeypatch.setattr(navigate, "_sheet_state", lambda f: {"REQ_CNT": "478"} if f is frame else {})
    s, calls, logs = _session(monkeypatch, [("page", frame, {}, "")])
    found, gone = s._open_own_card_sheet(None, sheet, "03_[가] 카드 결제 건", "1")
    assert found == ("page", frame) and not gone and calls == [("478", "03_[가] 카드 결제 건", True)]
    # 없으면 ERP 에서 지운 것 — 화면이 저장 기록을 지울지 묻는다
    s, calls, logs = _session(monkeypatch, [(None, None, {}, "…에 결의번호 478 나 대표적요 '…' 청구서가 없습니다")])
    assert s._open_own_card_sheet(None, sheet, "03_[가] 카드 결제 건", "1") == (None, True)
    # 신청한 뒤(진행구분이 임시저장 아님) — 지운 것이 아니다
    s, calls, logs = _session(monkeypatch, [(None, None, {}, "결의번호 478 청구서가 있지만 진행구분이 임시저장 · 보완 이(가) 아닙니다")])
    assert s._open_own_card_sheet(None, sheet, "03_[가] 카드 결제 건", "1") == (None, False) and len(calls) == 1


class _Grid:
    """가상 스크롤 목록 흉내 — 한 번에 보이는 줄만 돌려주고, skip 에 든 번호는 첫 번 내릴 때 건너뛴다(빨리 내리면 그리지 못한 줄)."""
    def __init__(self, rows, skip=(), window=25):
        self.rows, self.skip, self.window, self.top, self.sweeps = rows, set(skip), window, 0, 0

        class P:
            def wait_for_timeout(_self, _ms):
                pass
        self.page = P()

    def evaluate(self, js, arg=None):
        from claim_downloader import erp
        if js == erp._SCROLL_TOP_JS:
            self.top = 0
            self.sweeps += 1
            return None
        if js == erp._SCROLL_INFO_JS:
            return {"top": self.top, "h": self.window, "sh": len(self.rows)}
        if js == erp._SCROLL_BY_JS:
            self.top = min(len(self.rows), self.top + max(1, int((self.window - 2) * arg)))
            return None
        if js == erp._PARSE_ROWS_JS:
            shown = self.rows[self.top:self.top + self.window]
            return [r for r in shown if not (self.sweeps == 1 and int(r["no"]) in self.skip)]
        raise AssertionError(js[:40])


def _rows(n):
    return [{"r": str(i), "no": str(i + 1), "seq": str(500 - i), "gubun": "카드청구", "cont": f"청구 {i}", "amt": "1", "state": "임시저장",
             "docNo": ""} for i in range(n)]


def test_collect_all_reads_again_slowly_when_row_numbers_have_gaps():
    from claim_downloader import erp
    grid = _Grid(_rows(80), skip={32, 33, 60})
    rows = erp.collect_all(grid)
    assert len(rows) == 80 and erp.missing_numbers(rows) == [] and grid.sweeps == 2
    assert erp.collect_all(_Grid(_rows(80))) and erp.missing_numbers(_rows(80)) == []
    # 같은 결의서구분 · 결의번호인 임시저장 두 줄도 둘로 센다
    twins = _rows(2)
    twins[1]["seq"] = twins[0]["seq"]
    assert len(erp.collect_all(_Grid(twins))) == 2


# ── 화면 — [ERP 에 넣기] 를 다시 누르면 멈춘 결제 건 폴더만 다시 읽고, 바뀐 파일은 AI 로 읽은 뒤 이어서 ───────────────────
def test_claim_page_rereads_only_the_stopped_folder_then_asks_to_continue(tmp_path, monkeypatch):
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from claim_downloader.claims import card_ai, kinds
    from claim_downloader.ui.pages import claim as claim_page
    from claim_downloader.ui.worker import SessionWorker

    from test_card_ai import AI_DATA, make_item_folder, touch

    claim, folder = make_item_folder(tmp_path)
    other = claim / "261020_(17)_라마바"                                     # 저장한 결제 건 — 다시 읽지 않는다
    touch(other / "영수증.jpg")
    read_calls = []
    monkeypatch.setattr(card_ai, "read", lambda path, files, model=None: read_calls.append(os.path.basename(path)) or card_ai.clean(AI_DATA))
    shown = []
    monkeypatch.setattr(claim_page, "show_report", lambda *a, **k: shown.append(k.get("summary")) or False)

    def settle(page):
        for _ in range(300):
            app.processEvents()
            if not page._ai_reading:
                break
            time.sleep(0.02)
        for _ in range(5):
            app.processEvents()

    page = claim_page.ClaimPage(worker=SessionWorker())
    page._choose_kind(kinds.CARD)
    assert page.add_folder(str(claim), kinds.CARD)
    page.table.selectRow(0)
    settle(page)
    job = page._cards[0]
    sheet = job.sheets[0]
    assert sorted(read_calls) == ["261012_(17)_가나다", "261020_(17)_라마바"]
    stopped = next(i for i, it in enumerate(sheet.items) if it.folder == str(folder))
    saved = next(it for it in sheet.items if it.folder == str(other))
    saved.status, sheet.items[stopped].status = "saved", "stopped"       # 멈춘 뒤의 모습(card_erp._run 이 남긴 표시)
    touch(folder / "회의록_고침.pdf", "y")                                   # 멈춘 폴더의 파일을 고쳤다
    read_calls.clear()
    page._browser_open = True
    page._fill_card(0)
    assert page._resume_card == 0 and page._status[0] == "ai"                # 바뀐 파일을 AI 로 다시 읽는 중 — 확인 창은 아직
    assert shown == []
    settle(page)
    assert read_calls == ["261012_(17)_가나다"]                              # 멈춘 폴더만
    assert sheet.items[stopped].status == "" and saved.status == "saved" and page._resume_card == -1
    assert shown and len(shown) == 1                                          # 다 읽은 뒤 이어서 넣기 확인 창
    log = page.log_view.toPlainText()
    assert "멈춘 결제 건 폴더만 다시 읽음: 261012_(17)_가나다 — 바뀐 파일 1개: 회의록_고침.pdf" in log, log[-800:]
    assert "이어서 넣습니다" in log
    page.shutdown()


def test_hidden_number_clashing_with_another_row_is_still_this_claim_when_the_summary_matches(monkeypatch):
    from claim_downloader import navigate
    monkeypatch.setattr(navigate, "_sheet_state", lambda f: {"REQ_CNT": "478", "REQ_SEQ_NO": "new"})
    monkeypatch.setattr(navigate, "_shown_req_cnt", lambda f: "")
    monkeypatch.setattr(navigate, "_appl_cont", lambda f: "03_[가] 카드 결제 건")
    before = {"REQ_SEQ_NO": "old"}
    note: dict = {}
    # 목록의 결의번호 478 은 다른 청구서 — 이 화면의 대표적요가 같으므로 이 청구서(목록 32)
    assert navigate.sheet_mismatch(object(), "32", "03_[가] 카드 결제 건", before, others={"478": "09_[나] 다른 청구서"}, note=note) == ""
    assert note == {"hidden": "478", "by": "대표적요"}
    # 그 줄의 대표적요도 같으면(정말 같은 청구서가 둘) 아니다
    assert "다른 줄" in navigate.sheet_mismatch(object(), "32", "03_[가] 카드 결제 건", before, others={"478": "03_[가] 카드 결제 건"})
    # 옛 꼴(set) 도 그대로
    assert "다른 줄" in navigate.sheet_mismatch(object(), "32", "03_[가] 카드 결제 건", before, others={"478"})
