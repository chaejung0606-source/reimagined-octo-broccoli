"""증빙 창 자동 탐색(claims/explore.py · session.explore_evidence) — 담당자 2026-12-14 "학회 등록 창의 화면 구조 브라우저 열어줄테니깐 자동 탐색해주세요".

가짜 ERP 주소(knu-icf…)를 가로채 실제 Chromium 으로 본다: 비목을 골라야 청구구분이 살아나고, 결제 건을 골라야 증빙 창이 열리고, 증빙 창에는
[검색] · [등록](등록 창) · [행 추가](사람 찾기 창)와 함께 눌러서는 안 되는 [선택] · [삭제] · 등록 창의 [등록] · [저장] 이 있다. 실명 · 실제 화면은 없다.
"""
from __future__ import annotations

import os

import pytest

from claim_downloader import screen_watch, settings
from claim_downloader.claims import explore
from claim_downloader.claims.schema import CATEGORY_CODES
from claim_downloader.session import ErpSession

ERP = "https://knu-icf.kangwon.ac.kr"

MAIN = """<a id=layoutMain_btn_logout class=logout href=#>로그아웃</a>
<input id=PROC_TYP_CD value=P11><input type=hidden id=PRJ_NO value=202408470003>
<input type=hidden id=REQ_CNT value=''><input type=hidden id=APPR_DIV_CD value=''><input type=hidden id=REQ_SEQ_NO value=TMP_1>
<select id=CARD_DATE><option>결제예정월(기간)</option></select><input id=START_YM><input id=END_YM>
<a id=btn_cardList href=# onclick="draw(); return false;">조회</a>
<div class=jgrid-viewport style="height:80px;overflow:auto"></div>
<select id=PAY_EXP_CD onchange="pick()"><option>선택</option><option>인건비</option><option>교육·연구프로그램개발·운영비</option></select>
<label><input type=radio name=REQ_DIV_CD id=REQ_DIV_CD value=97 disabled onclick="show()">(97) 학회참가</label>
<label><input type=radio name=REQ_DIV_CD id=REQ_DIV_CD value=90 disabled checked>(90) 기타</label>
<a id=btn_addEvid href=# style="display:none" onclick="ev(); return false;">[등록]</a>
<a id=btn_addEvid3 href=# style="display:none" onclick="window.open('/rcomm_load.act','load','width=400,height=300'); return false;">[불러오기]</a>
<input id=REQ_PTCL><input id=REQ_AMT><input id=EXP_DT><input id=BUY_WHERE>
<a href=# onclick="window.saved=true">저장</a> <a href=# onclick="window.applied=true">신청</a>
<script>
function draw() { document.querySelector('.jgrid-viewport').innerHTML =
  '<div class=jgrid-row r=0><input type=radio name=radioJGM13 onclick="sel()"><span class=k_USED_DATE title=20261012>2026-10-12</span>'
  + '<span class=k_USED_COST title=30000>30,000</span><span class=k_BAL_AMT title=30000>30,000</span></div>'; }
function sel() { REQ_AMT.value = '30000'; EXP_DT.value = '2026-10-12'; BUY_WHERE.value = '가나상점'; }
function pick() { const ok = PAY_EXP_CD.value.indexOf('교육') === 0;
  document.querySelectorAll('input[name=REQ_DIV_CD]').forEach(r => r.disabled = !ok); }
function show() { btn_addEvid.style.display = ''; btn_addEvid3.style.display = ''; }
function ev() { if (!REQ_AMT.value) { alert('카드내역을 먼저 선택하세요'); return; }
  window.open('/rcomm_conf.act', 'evid', 'width=600,height=400'); }
</script>"""

POPUP = """<h3 class=pop_tit>학회조회</h3><input id=CONF_NM> <a id=btn_search href=# onclick="find(); return false;">검색</a>
<img id=btnDate alt=검색 src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width=12 height=12 onclick="window.opener.dated=true">
<a href=# onclick="window.opener.picked=true; window.close(); return false;">선택</a>
<a href=# id=btnReg onclick="window.open('/rcomm_conf_reg.act','reg','width=500,height=400'); return false;">등록</a>
<a href=# id=btnRowAdd onclick="window.open('/rcomm_person.act','person','width=500,height=400'); return false;">행 추가</a>
<a href=# onclick="if (confirm('삭제하시겠습니까?')) window.opener.deleted=true; return false;">삭제</a>
<div id=list></div>
<script>function find() { list.innerHTML = '<div class=jgrid-row r=0><input type=radio name=radioJGM4><span class=k_CONF_NM>가나 학술대회</span></div>'
  + '<div class=jgrid-row r=1><input type=radio name=radioJGM4><span class=k_CONF_NM>다라 학회</span></div>'; }</script>"""

REGISTER = """<h3 class=pop_tit>학회등록</h3><input id=CONF_NM_NEW><input id=CONF_ST_DT><input id=CONF_END_DT><input id=CONF_PLACE>
<a href=# onclick="window.opener.opener.registered=true; return false;">등록</a> <a href=# onclick="window.opener.opener.saved2=true">저장</a>"""
PERSON = "<h3 class=pop_tit>참여인력선택</h3><input id=EMP_NM><a id=btn_search href=#>검색</a>"
LOAD = "<h3 class=pop_tit>증빙불러오기</h3><div class=jgrid-row r=0><input type=radio name=radioJGM9>앞 증빙</div>"
# 학회를 증빙 창 안의 돋보기(글자 없는 그림)로 찾는 모양 — 찾기 창(POPUP)에 한 단계 더 들어가 [검색] · [등록] 까지 본다
NESTED = """<h3 class=pop_tit>학회참가등록</h3><input id=CONF_NM_SHOW readonly>
<img id=btnConfSearch alt=검색 src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width=14 height=14
     onclick="window.open('/rcomm_confsearch.act','cs','width=500,height=400')">
<a href=# onclick="window.opener.saved3=true; return false;">저장</a>"""


def test_choices_put_conference_first_and_skip_measured_codes():
    codes = [c for c, _n in explore.choices()]
    assert codes[:2] == ["97", "85"] and "17" not in codes and "90" not in codes
    assert explore.category_order(["인건비", "장학금", CATEGORY_CODES["03"]])[0] == CATEGORY_CODES["03"]
    report = explore.Report(code="97", name="학회참가", captures=3, steps=["가"], stopped="나")
    assert report.lines() == ["(97) 학회참가 증빙 창 — 화면 3개를 남겼습니다 (아무것도 저장하지 않았습니다)", "· 가", "⚠ 나"]


def _page(url: str, nested: bool = False) -> str:
    pages = (("rcomm_conf_reg", REGISTER), ("rcomm_confsearch", POPUP), ("rcomm_conf", NESTED if nested else POPUP),
             ("rcomm_person", PERSON), ("rcomm_load", LOAD))
    for key, body in pages:
        if key in url:
            return body
    return MAIN


def _explore(nested: bool = False):
    sync_api = pytest.importorskip("playwright.sync_api")
    logs: list[str] = []
    try:
        with sync_api.sync_playwright() as p:
            path = "/opt/pw-browsers/chromium"
            browser = p.chromium.launch(executable_path=path if os.path.exists(path) else None)
            context = browser.new_context()
            context.route(ERP + "/**", lambda route: route.fulfill(
                content_type="text/html; charset=utf-8", body="<html><body>" + _page(route.request.url, nested) + "</body></html>"))
            main = context.new_page()
            main.goto(ERP + "/rderp_layoutMain.act")
            s = ErpSession(logs.append, lambda _m: False)
            s.browser, s.page, s._context = browser, main, context
            s.hands_on = False                          # 앱이 브라우저를 쓰는 동안 — 확인 창은 '취소'
            context.on("dialog", s._on_dialog)
            report = s.explore_evidence("97", "202408470003")
            flags = main.evaluate("() => [window.saved, window.applied, window.deleted, window.registered, window.saved2, window.saved3,"
                                  " window.picked, window.dated].map(Boolean)")
            radio = main.evaluate("() => document.querySelector('input[name=REQ_DIV_CD]:checked').value")
            pages = len(context.pages)
            text = screen_watch.pending_text()
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "browserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise
    return report, flags, radio, pages, text, logs


def test_explore_opens_evidence_windows_presses_only_search_register_rowadd_and_saves_nothing():
    report, flags, radio, pages, text, logs = _explore()
    assert not report.stopped, report.lines()
    assert flags == [False] * 8                                   # 저장 · 신청 · 삭제 · 등록(저장) · 선택 · 그림 돋보기 — 하나도 안 눌림
    assert radio == "97" and pages == 1                           # 앱이 연 창은 모두 닫음
    steps = "\n".join(report.steps)
    assert "결제 건 하나를 골랐습니다" in steps and "교육·연구프로그램개발·운영비" in steps
    assert "[검색 · 조회] '검색'" in steps and "[등록] '등록' → 새 창 1개" in steps and "[행 추가] '행추가' → 새 창 1개" in steps
    for url in ("rcomm_conf.act", "rcomm_conf_reg.act", "rcomm_person.act", "rcomm_load.act"):
        assert url in text, url
    assert "CONF_NM_NEW" in text and "가나 학술대회" in text and "증빙 창 자동 탐색" in text
    assert report.captures == screen_watch.count() >= 7
    assert settings.structure_book_path().read_text(encoding="utf-8").count("증빙 창 자동 탐색") == report.captures
    assert any("카드내역을 먼저 선택하세요" in line for line in logs)        # 결제 건 없이 누른 증빙 — ERP 알림을 기록에


def test_explore_goes_one_window_deeper_from_a_search_icon_but_never_clicks_inside_the_register_form():
    """학회를 증빙 창의 돋보기로 찾는 모양 — 찾기 창에서 [검색] 결과와 [등록](등록 칸 창)까지 남기고, 등록 칸 창 안은 누르지 않는다."""
    report, flags, _radio, pages, text, _logs = _explore(nested=True)
    assert not report.stopped, report.lines()
    assert flags == [False] * 8 and pages == 1
    steps = "\n".join(report.steps)
    assert "증빙 [등록] 창에서 [검색 · 조회] 'btnConfSearch' → 새 창 1개" in steps or "증빙 [등록] 창에서 [검색 · 조회] '검색' → 새 창 1개" in steps
    assert "증빙 [등록] 창 › [검색 · 조회] 창에서 [검색 · 조회] '검색' → 창 모양이 바뀜" in steps
    assert "증빙 [등록] 창 › [검색 · 조회] 창에서 [등록] '등록' → 새 창 1개" in steps
    assert "rcomm_confsearch.act" in text and "CONF_NM_NEW" in text and "가나 학술대회" in text


def test_explore_stops_without_login_and_when_no_card_form_can_be_opened():
    sync_api = pytest.importorskip("playwright.sync_api")
    try:
        with sync_api.sync_playwright() as p:
            path = "/opt/pw-browsers/chromium"
            browser = p.chromium.launch(executable_path=path if os.path.exists(path) else None)
            context = browser.new_context()
            context.route(ERP + "/**", lambda route: route.fulfill(content_type="text/html; charset=utf-8",
                                                                   body="<html><body><input id=USER_ID></body></html>"))
            main = context.new_page()
            main.goto(ERP + "/main_0001_08.act")
            s = ErpSession(lambda _m: None, lambda _m: False)
            s.browser, s.page, s._context = browser, main, context
            report = s.explore_evidence("97")
            browser.close()
    except Exception as error:  # noqa: BLE001
        if "Executable doesn't exist" in str(error) or "browserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise
    assert "로그인" in report.stopped and report.captures == 0


def test_structure_page_shows_explore_for_erp_only_and_offers_log_send(monkeypatch):
    """화면 구조 저장 ③ — ERP 를 골랐고 로그인돼 있을 때만 [증빙 창 자동 탐색]. 결과 창의 [로그 보내기] 가 보내기를 부른다."""
    from test_log_button import _close, _qt_app

    _qt_app()
    from claim_downloader.ui.pages import structure
    from claim_downloader.ui.worker import SessionWorker

    worker = SessionWorker()
    asked: list[tuple] = []
    monkeypatch.setattr(worker, "explore_evidence", lambda code, project_no="": asked.append((code, project_no)))
    page = structure.StructurePage(worker=worker)
    sent: list[str] = []
    monkeypatch.setattr(structure, "send_log", lambda _parent, task, *a, **k: sent.append(task))
    shown: list[str] = []

    def fake_exec(box):
        shown.append(box.text())
        box._clicked = next(b for b in box.buttons() if b.text() == "로그 보내기")
        return 0
    monkeypatch.setattr(structure.QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(structure.QMessageBox, "clickedButton", lambda box: getattr(box, "_clicked", None))
    try:
        worker.sites = dict(worker.sites, erp=True, erp_login=False)
        page._choose("parking")
        assert not page.explore_box.isVisibleTo(page)
        page._choose("erp")
        assert page.explore_box.isVisibleTo(page) and not page.explore_button.isEnabled()
        worker.sites = dict(worker.sites, erp_login=True)
        page._sync()
        assert page.explore_button.isEnabled() and page.explore_code.currentData() == "97"
        page.explore_button.click()
        assert asked == [("97", "")] and "탐색하는 중" in page.explore_note.text()
        page._on_explored(explore.Report(code="97", name="학회참가", captures=5, steps=["증빙 [등록] 창이 떴습니다"]))
        assert "화면 5개를 남겼습니다" in shown[0] and "[로그 보내기]" in shown[0]
        assert sent == ["화면 구조 저장"] and page._saved and not page._exploring
        page._on_explored(explore.Report(code="97", captures=1))          # 이 화면이 넣지 않은 결과 — 창을 띄우지 않는다
        assert len(shown) == 1
    finally:
        _close(page)
