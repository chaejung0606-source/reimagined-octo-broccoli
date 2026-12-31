"""(97) 학회참가 증빙 — 학술행사참가 창을 앱이 작성(claims/conference.py, 실측 2026-12-15 18:26).

담당자 2026-12-14 "증빙에서 등록을 클릭해서 등록된 행사(학회)가 있는지 검색을 해보고 있으면 해당 학회 선택 없으면 등록을 클릭해서 학회 정보 입력 후
등록해서 등록한 학회를 선택하고 참여자정보를 넣으면 됩니다" · 2026-12-15 "학회참가에 대해서 이전에 등록하는 방법은 알려드렸습니다".
가짜 ERP 주소를 가로채 실제 Chromium 으로 본다 — 실측한 id(학술행사참가 rcomm_0145_01 · 학술행사조회 rcomm_0145_02)와 같은 모양, 실명 · 실제 값은 없다.
"""
from __future__ import annotations

import datetime as dt
import os

import pytest

from claim_downloader.claims import card, conference, participants as part_mod

D = dt.date


def _conf(**kw) -> card.Conference:
    base = dict(name="AICompS 2026", start=D(2026, 11, 18), end=D(2026, 11, 20), place="제주 ICC")
    base.update(kw)
    return card.Conference(**base)


def _row(name, start="2026-11-18", end="2026-11-20", org="가나학회"):
    return {"text": f"{name} {org} {start} {end}", "cells": {"k_CONF_NAME": name, "k_CONF_ORG_NAME": org, "k_CONF_ST_DT": start, "k_CONF_ED_DT": end}}


def test_queries_start_with_the_distinctive_latin_word_then_name_then_everything():
    assert conference.queries(_conf()) == ["AICompS", ""]
    assert conference.queries(_conf(name="2026 한국소프트웨어종합학술대회")) == ["한국소프트웨어종합학술대회", ""]
    assert conference.queries(_conf(name="KSC 2026 한국소프트웨어종합학술대회")) == ["KSC", "KSC 한국소프트웨어종합학술대회", ""]
    assert conference.tokens("The 2026 International Conference on AI (KSC)") == ["ai", "ksc"]


def test_search_window_is_a_month_around_the_conference_and_never_over_five_months():
    assert conference.search_window(_conf(), None) == (D(2026, 10, 18), D(2026, 12, 21))
    start, end = conference.search_window(card.Conference(name="가나"), D(2026, 11, 20))
    assert start == D(2026, 10, 6) and end <= D(2027, 2, 28) and (end.year - start.year) * 12 + end.month - start.month <= 5


def test_match_picks_the_one_event_by_name_and_dates_and_skips_last_year():
    rows = [_row("AICompS 2025", "2025-11-19", "2025-11-21"), _row("AICompS 2026 (The 2026 Int'l Conference)"), _row("KSC 2026", "2026-12-17", "2026-12-19")]
    index, why = conference.match_events(rows, _conf())
    assert index == 1 and "학회명" in why
    assert conference.match_events([_row("aicomps2026")], _conf())[0] == 0                 # 띄어쓰기 · 대소문자 무시
    assert conference.match_events([_row("AICompS 2026", "2026-05-01", "2026-05-02")], _conf())[0] is None   # 기간이 다름
    index, why = conference.match_events([_row("AICompS 2026"), _row("AICompS 2026 워크숍")], _conf())
    assert index == 0 and "이름이 같은 행사 하나" in why
    assert conference.match_events([_row("AICompS 2026 가"), _row("AICompS 2026 나")], _conf())[0] is None
    assert conference.match_events([_row("다라 학회")], _conf())[0] is None
    assert conference.match_events([_row("AICompS 2026")], card.Conference(name=""))[0] is None


def test_register_values_take_organizer_from_documents_or_a_society_merchant():
    values, missing, review = conference.register_values(_conf(org="가나정보학회"))
    assert values == {"CONF_NAME": "AICompS 2026", "CONF_ORG_NAME": "가나정보학회", "CONF_ST_DT": "2026-11-18", "CONF_ED_DT": "2026-11-20",
                      "CONF_LOC": "제주 ICC"} and not missing and not review
    values, missing, review = conference.register_values(_conf(), shop="한국가나학회")
    assert values["CONF_ORG_NAME"] == "한국가나학회" and review and "결제 가맹점" in review[0]
    values, missing, _ = conference.register_values(card.Conference(name="가나"), shop="다라마트")
    assert "CONF_ORG_NAME" not in values and missing == ["주관단체명", "개최기간", "개최지"]
    assert conference.foreign("Honolulu, Hawaii, USA") and not conference.foreign("제주 ICC")


def test_organizer_is_read_from_the_label_not_from_department_words():
    assert card.organizer("□ 주최/주관: 한국가나학회, IEEE\n") == "한국가나학회"
    assert card.organizer("- 주 관 : (사)한국다라학회") == "한국다라학회"
    assert card.organizer("주관부서: 사업단\n") == "" and card.organizer("주관기관 2026년 10월\n") == ""


ERP = "https://knu-icf.kangwon.ac.kr"

MAIN = """<input id=PROC_TYP_CD value=P11><input id=BUY_WHERE value='한국가나학회'><input id=REQ_PTCL>
<label><input type=radio name=REQ_DIV_CD id=REQ_DIV_CD value=97 checked>(97) 학회참가</label>
<a id=btn_addEvid href=# onclick="window.open('/rcomm_0145_01.act','evid','width=600,height=400'); return false;">[등록]</a>
<a id=REQ_DIV_LNK href=# style="display:none"></a>
<a href=# onclick="window.applied=true">신청</a>
<script>window.evid = function(name, seq) { REQ_DIV_LNK.textContent = '학술행사명:' + name; REQ_DIV_LNK.style.display = '';
  REQ_PTCL.value = '학술행사명:' + name; window.evidSeq = seq; };</script>"""

ENTRY = """<input type=hidden id=RTN_FUNC value=ctl.fn_evidCallback><input type=hidden id=REQ_DIV_CD value=97><input type=hidden id=CONF_SEQ_NO>
<input id=CONF_NAME readonly><input type=button id=btnConfSearch onclick="window.open('/rcomm_0145_02.act','conf','width=600,height=400')">
<input id=CONF_ORG_NAME readonly><input id=CONF_ST_DT readonly><input id=CONF_ED_DT readonly><input id=CONF_LOC readonly>
<input id=CONF_ENT_ST_DT value=2026-12-15><select id=CONF_ENT_ST_HOUR><option>00시</option><option>09시</option><option>18시</option></select>
<select id=CONF_ENT_ST_MIN><option>00분</option><option>30분</option></select>
<input id=CONF_ENT_ED_DT value=2026-12-15><select id=CONF_ENT_ED_HOUR><option>00시</option><option>09시</option><option>18시</option></select>
<select id=CONF_ENT_ED_MIN><option>00분</option><option>30분</option></select>
<label><input type=radio name=DAF_CD id=DAF_CD1 checked>국내</label><label><input type=radio name=DAF_CD id=DAF_CD2>국외</label>
<table id=partInfo><tr><th>학번(직번)</th><th>성명</th></tr></table>
<input type=button id=btnRowAdd onclick="window.open('/rcomm_0029_01.act','part','width=500,height=400')">
<input type=button id=btnRowDel onclick="window.opener.rowDel=true">
<a id=btn_save href=# onclick="save(); return false;">저장</a>
<script>
window.uf_rcomm_0145_02Params = function(key, p) { CONF_SEQ_NO.value = p.CONF_SEQ_NO; CONF_NAME.value = p.CONF_NAME; CONF_ORG_NAME.value = p.CONF_ORG_NAME;
  CONF_ST_DT.value = p.CONF_ST_DT; CONF_ED_DT.value = p.CONF_ED_DT; CONF_LOC.value = p.CONF_LOC; };
window.uf_rcomm_0010_01Params = function(list) { list.forEach(p => { const tr = document.createElement('tr'); tr.className = 'generated';
  tr.innerHTML = '<td><input name=EMP_NO value="' + p.no + '"></td><td><input name=EMP_NM value="' + p.name + '"></td>'; partInfo.appendChild(tr); }); };
function save() {
  if (!CONF_SEQ_NO.value) { alert('행사명을 입력하세요'); return; }
  if (!document.querySelector('#partInfo input[name=EMP_NM]')) { alert('참여자를 입력하세요'); return; }
  if (!confirm('저장하시겠습니까?')) return;
  window.opener.entryState = [CONF_ENT_ST_DT.value, CONF_ENT_ST_HOUR.value, CONF_ENT_ED_DT.value, CONF_ENT_ED_HOUR.value, DAF_CD2.checked];
  window.opener.evid(CONF_NAME.value, CONF_SEQ_NO.value); window.close();
}
</script>"""

SEARCH = """<input type=hidden id=RTN_FUNC value=uf_rcomm_0145_02Params><input type=hidden id=POP_KEY value=1>
<input id=START_DATE value=2026-11-15><input id=END_DATE value=2026-12-15><input id=SEARCH_NM>
<input type=button id=btn_search onclick="find()">
<a id=btn_reg href=# onclick="obj_info.style.display=''; return false;">등록</a>
<a id=btn_mod href=# onclick="window.opener.opener.modified=true; return false;">수정</a>
<a id=btn_del href=# onclick="window.opener.opener.deleted=true; return false;">삭제</a>
<a id=btn_cfrm href=# onclick="cfrm(); return false;">확인</a>
<div class=jgrid-viewport style="height:120px;overflow:auto" id=list></div>
<div id=obj_info style="display:none"><input id=CONF_NAME><input id=CONF_ORG_NAME><input id=CONF_ST_DT><input id=CONF_ED_DT>
<input id=CONF_LOC><input type=checkbox id=INSF_SCTY_CHK_YN><a id=btn_save href=# onclick="regSave(); return false;">저장</a></div>
<script>
const KEY = 'coss_conf_events';
function events() { return JSON.parse(localStorage.getItem(KEY) || '[]'); }
function find() {
  const q = SEARCH_NM.value.toLowerCase(), s = START_DATE.value, e = END_DATE.value;
  const hits = events().filter(x => (!q || x.CONF_NAME.toLowerCase().indexOf(q) >= 0) && x.CONF_ED_DT >= s && x.CONF_ST_DT <= e);
  window.shown = hits;
  list.innerHTML = hits.map((x, i) => '<div class=jgrid-row r=' + i + '><input type=checkbox class=k_checkbox><span class=k_CONF_NAME>' + x.CONF_NAME
    + '</span><span class=k_CONF_ORG_NAME>' + x.CONF_ORG_NAME + '</span><span class=k_CONF_ST_DT>' + x.CONF_ST_DT + '</span><span class=k_CONF_ED_DT>'
    + x.CONF_ED_DT + '</span></div>').join('') || '<div>조회된 내역이 없습니다</div>';
}
function cfrm() {
  const boxes = Array.from(document.querySelectorAll('.jgrid-row input[type=checkbox]'));
  const i = boxes.findIndex(b => b.checked);
  if (i < 0) { alert('행사를 선택하여 주시기 바랍니다.'); return; }
  window.opener.uf_rcomm_0145_02Params(POP_KEY.value, window.shown[i]); window.close();
}
// 실측(2026-12-16): 담당자는 부실학회 체크 없이 [저장] → '저장하시겠습니까?' · '저장되었습니다.' → 목록에 그 학회 한 줄(부실학회확인 N)
function regSave() {
  if (localStorage.getItem('coss_need_insf') && !INSF_SCTY_CHK_YN.checked) { alert('부실학회여부를 확인하세요'); return; }
  if (!CONF_NAME.value || !CONF_ORG_NAME.value || !CONF_ST_DT.value || !CONF_ED_DT.value || !CONF_LOC.value) { alert('필수값을 입력하세요'); return; }
  if (!confirm('저장하시겠습니까?')) return;
  const list = events(); list.push({CONF_SEQ_NO: 'C' + (list.length + 1), CONF_NAME: CONF_NAME.value, CONF_ORG_NAME: CONF_ORG_NAME.value,
    CONF_ST_DT: CONF_ST_DT.value, CONF_ED_DT: CONF_ED_DT.value, CONF_LOC: CONF_LOC.value});
  localStorage.setItem(KEY, JSON.stringify(list)); window.opener.opener.registered = (window.opener.opener.registered || 0) + 1;
  window.opener.opener.registeredInsf = INSF_SCTY_CHK_YN.checked;
  alert('저장되었습니다.'); find();
}
</script>"""

# 학회참가의 참여인력선택(rcomm_0029_01, 실측 2026-12-16) — 숨은 #CHK_GB=3(여럿) · #RTN_FUNC=uf_rcomm_0010_01Params
PART = """<input type=hidden id=RTN_FUNC value=uf_rcomm_0010_01Params><input type=hidden id=CHK_GB value=3><input id=EMP_NM><input type=button id=btn_search>
<a id=btnItem href=# onclick="ok(); return false;">확인</a><div class=jgrid-viewport id=plist></div>
<script>
const people = [['100001', '가나다'], ['100002', '라마바'], ['100003', '사아자']];
plist.innerHTML = people.map((p, i) => '<div class=jgrid-row r=' + i + '><input type=checkbox><span class=k_EMP_NO>' + p[0]
  + '</span><span class=k_EMP_NM>' + p[1] + '</span></div>').join('');
function ok() {
  const picked = people.filter((p, i) => document.querySelectorAll('.jgrid-row input')[i].checked).map(p => ({no: p[0], name: p[1]}));
  if (!picked.length) { alert('선택된 내역이 없습니다'); return; }
  window.opener.uf_rcomm_0010_01Params(picked); window.close();
}
</script>"""


def _page(url: str) -> str:
    for key, body in (("rcomm_0145_01", ENTRY), ("rcomm_0145_02", SEARCH), ("rcomm_0029_01", PART)):
        if key in url:
            return body
    return MAIN


def _run(events: list[dict], person=None, conf=None, members=None, need_insf=False):
    sync_api = pytest.importorskip("playwright.sync_api")
    logs: list[str] = []
    asked: list[str] = []
    try:
        with sync_api.sync_playwright() as p:
            path = "/opt/pw-browsers/chromium"
            browser = p.chromium.launch(executable_path=path if os.path.exists(path) else None)
            context = browser.new_context()
            context.route(ERP + "/**", lambda route: route.fulfill(
                content_type="text/html; charset=utf-8", body="<html><body>" + _page(route.request.url) + "</body></html>"))
            main = context.new_page()
            main.goto(ERP + "/rexpe_0083_01.act")
            main.evaluate("(list) => localStorage.setItem('coss_conf_events', JSON.stringify(list))", events)
            main.evaluate("(need) => need ? localStorage.setItem('coss_need_insf', '1') : localStorage.removeItem('coss_need_insf')", need_insf)

            def ask(message: str) -> bool:
                asked.append(message)
                if person is not None:
                    person(context)
                return True

            item = card.CardItem(folder="x", name="1120_(97)_AICompS 2026 등록비", used=D(2026, 11, 20), req_div="97",
                                 conference=conf or _conf(org=""))
            people = members if members is not None else [part_mod.Member("가나다", "100001"), part_mod.Member("사아자", "")]
            messages: list[str] = []
            done = conference.fill(main, main.main_frame, item, people, logs.append, ask, lambda s: main.wait_for_timeout(int(s * 1000)),
                                   messages, shop="한국가나학회")
            flags = main.evaluate("() => [window.applied, window.modified, window.deleted, window.rowDel].map(Boolean)")
            state = main.evaluate("() => [window.entryState, window.evidSeq, window.registered || 0,"
                                  " document.querySelector('#REQ_DIV_LNK').textContent, window.registeredInsf]")
            pages = len(context.pages)
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "browserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise
    return done, flags, state, pages, asked, logs, messages


EVENT = {"CONF_SEQ_NO": "C9", "CONF_NAME": "AICompS 2026 (The 2026 Int'l Conference)", "CONF_ORG_NAME": "한국가나학회",
         "CONF_ST_DT": "2026-11-18", "CONF_ED_DT": "2026-11-20", "CONF_LOC": "제주"}


def test_registered_conference_is_found_chosen_people_added_and_saved_without_asking():
    others = [dict(EVENT, CONF_SEQ_NO="C1", CONF_NAME="AICompS 2025", CONF_ST_DT="2025-11-19", CONF_ED_DT="2025-11-21"),
              dict(EVENT, CONF_SEQ_NO="C2", CONF_NAME="KSC 2026", CONF_ST_DT="2026-12-17", CONF_ED_DT="2026-12-19")]
    done, flags, state, pages, asked, logs, messages = _run(others + [EVENT])
    assert done.ok and not done.by_person and not asked, (done.why, asked, logs)
    assert flags == [False] * 4                                         # 신청 · 수정 · 삭제 · 행 삭제 — 하나도 안 눌림
    entry_state, seq, registered, link, _insf = state
    assert seq == "C9" and registered == 0 and link.startswith("학술행사명:AICompS 2026")
    assert entry_state == ["2026-11-18", "09시", "2026-11-20", "18시", False]
    assert pages == 1                                                   # 앱이 연 창은 모두 닫힘
    assert any("참여자(참여인력) 자동 선택: 가나다, 사아자" in line for line in done.lines)
    assert any("참여기간" in text for text in done.review) and "저장하시겠습니까?" in messages
    assert any("학술행사조회 [검색] 'AICompS' → 1줄" in line for line in logs), logs   # 이름 일부로 찾아 지난해 · 다른 학회는 거름


def test_unregistered_conference_is_registered_by_the_app_like_the_person_did_then_picked():
    """담당자 2026-12-16 "학회참가는 내가 했던대로 만들거나 검색해서 선택하면 됩니다" — 실측대로 등록 칸을 채우고 [저장](부실학회 체크는 안 함) → 그 줄을 골라 넣는다."""
    done, flags, state, pages, asked, logs, messages = _run([])
    assert done.ok and not done.by_person and not asked, (done.why, asked, logs)
    assert flags == [False] * 4 and pages == 1
    entry_state, seq, registered, link, insf = state
    assert registered == 1 and seq == "C1" and insf is False and link.startswith("학술행사명:AICompS 2026")
    assert "저장되었습니다." in messages
    assert any("앱이 학술행사조회에 새로 등록" in text and "부실학회여부확인완료" in text for text in done.review), done.review
    assert any("결제 가맹점" in text for text in done.review)            # 주관단체명을 가맹점으로 넣은 것은 신청 전 확인
    assert any("등록 칸의 [저장] 누름" in line for line in logs)
    assert any("참여자(참여인력) 자동 선택: 가나다, 사아자" in line for line in done.lines)


def test_register_refused_by_erp_goes_to_the_person_then_app_picks_it():
    def person(context):
        """ERP 가 등록을 받지 않았다(부실학회 확인을 요구하는 경우) — 사람이 확인해 체크하고 [저장]. 앱은 체크하지 않는다."""
        search = next(pg for pg in context.pages if "rcomm_0145_02" in pg.url)
        assert search.evaluate("() => !document.getElementById('INSF_SCTY_CHK_YN').checked && document.getElementById('obj_info').style.display === ''")
        search.evaluate("() => { INSF_SCTY_CHK_YN.checked = true; window.confirm = () => true; window.alert = () => {}; regSave(); }")

    done, flags, state, pages, asked, logs, _messages = _run([], person=person, need_insf=True)
    assert done.ok and done.by_person, (done.why, logs)
    assert len(asked) == 1 and "등록되지 않았습니다" in asked[0] and "부실학회여부를 확인하세요" in asked[0], asked
    assert flags == [False] * 4 and state[2] == 1 and state[1] == "C1" and state[4] is True and pages == 1


def test_register_form_with_an_empty_field_is_left_for_the_person_to_save():
    def person(context):
        search = next(pg for pg in context.pages if "rcomm_0145_02" in pg.url)
        assert search.evaluate("() => document.getElementById('CONF_LOC').value") == ""
        search.evaluate("() => { CONF_LOC.value = '제주'; window.confirm = () => true; window.alert = () => {}; regSave(); }")

    done, flags, state, pages, asked, logs, _messages = _run([], person=person, conf=_conf(org="", place=""))
    assert done.ok and done.by_person, (done.why, logs)
    assert len(asked) == 1 and "개최지" in asked[0] and "[등록] 칸을 채웠습니다" in asked[0], asked
    assert state[2] == 1 and not any("등록 칸의 [저장] 누름" in line for line in logs)


def test_people_not_on_the_list_are_left_to_the_person_and_nobody_means_ask():
    def person(context):
        entry = next(pg for pg in context.pages if "rcomm_0145_01" in pg.url)
        entry.evaluate("() => window.uf_rcomm_0010_01Params([{no: '100002', name: '라마바'}])")

    done, flags, state, pages, asked, logs, _ = _run([EVENT], person=person, members=[part_mod.Member("차카타", "")])
    assert done.ok and done.by_person and flags == [False] * 4
    assert len(asked) == 1 and "차카타" in asked[0] and "참여인력선택 목록에 없음" in asked[0]
    assert any("앱이 넣지 못한 사람" in text for text in done.review)


def test_card_flow_falls_back_to_the_person_only_when_the_window_cannot_open(monkeypatch):
    """card_erp._conference — 앱이 작성했으면 사람 차례 없이 붙은 증빙만 보고, 학술행사참가 창을 못 열었을 때만 전처럼 노란 띠로."""
    from claim_downloader.claims import card_erp

    class Frame:
        def __init__(self):
            self.linked = False

        def evaluate(self, js, *args):
            if js == card_erp.EVIDENCE_BUTTONS_JS:
                return True
            if js == card_erp.LINK_TEXT_JS:
                return "학술행사명:AICompS 2026" if self.linked else ""
            if "const out = {};" in js:                     # read_state
                return {"BUY_WHERE": {"tag": "input", "value": "한국가나학회"}}
            return None

    item = card.CardItem(folder="x", name="1120_(97)_AICompS 2026 등록비", req_div="97", conference=_conf())
    result = card_erp.ItemResult(index=1, name=item.name)
    frame = Frame()
    seen: dict = {}

    def done_by_app(page, frm, it, people, log, ask, wait, messages, shop=""):
        seen["shop"] = shop
        frm.linked = True
        return conference.Result(ok=True, review=["학회 참여기간을 …"], lines=["학회: 학술행사조회에서 골랐습니다"])

    monkeypatch.setattr(conference, "fill", done_by_app)
    asked: list[str] = []
    ok, why, needs, by_person = card_erp._conference(None, frame, item, print, lambda m: asked.append(m) or True, lambda _s: None, [], result, [])
    assert ok and needs and not by_person and not asked and seen["shop"] == "한국가나학회"
    assert result.lines == ["학회: 학술행사조회에서 골랐습니다"] and result.review == ["학회 참여기간을 …"]

    monkeypatch.setattr(conference, "fill", lambda *a, **k: conference.Result(fallback=True, why="학술행사참가 창을 열지 못함: 시간 초과"))
    frame = Frame()

    def ask(message):
        asked.append(message)
        frame.linked = True
        return True

    ok, why, needs, by_person = card_erp._conference(None, frame, item, print, ask, lambda _s: None, [], card_erp.ItemResult(1, "x"), [])
    assert ok and needs and by_person and len(asked) == 1 and "학회를 검색해" in asked[0]


def test_random_participants_skip_people_at_a_conference_that_day():
    """2026-12-15 실제 기록: 회의비에 임의로 고른 참여인력 넷이 차례로 '회의일자에 출장중' — 같은 폴더의 학회참가 결제 건의 사람들이었다."""
    from claim_downloader.claims import card_erp

    class Job:
        items = [card.CardItem(folder="a", req_div="97", conference=_conf(text="가나다_참가확인서.pdf 라마바 교수")),
                 card.CardItem(folder="b", req_div="97", conference=card.Conference(name="날짜 모름", text="사아자")),
                 card.CardItem(folder="c", req_div="17")]

    members = [part_mod.Member("가나다", "1"), part_mod.Member("라마바", "2"), part_mod.Member("사아자", "3")]
    goers = card_erp.conference_goers(Job, members)
    assert goers == [(D(2026, 11, 18), D(2026, 11, 20), ["가나다", "라마바"])]
    assert card_erp.busy_on(goers, D(2026, 11, 19)) == ["가나다", "라마바"] and card_erp.busy_on(goers, D(2026, 11, 21)) == []
    assert card_erp.busy_on(goers, None) == []
    assert card_erp.SAME_TIME_RE.search("동일 시간에 등록되어있는 회의 내역이 있습니다.\n 그래도 회의를 등록하시겠습니까?")
