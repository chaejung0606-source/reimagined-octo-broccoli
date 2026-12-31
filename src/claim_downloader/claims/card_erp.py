"""카드청구 넣기 — 결제 기간 폴더(card.CardJob)의 청구서 하나(비목 하나)를 ERP 카드청구 작성 화면에 결제 건마다 한 줄씩 넣고 [저장].

실측(CLAUDE.md 14절 '카드청구 작성 화면' ① 14:14 · ② 14:32 회의록등록 · ④ 15:10 저장 뒤 · 15:32 (85) 등록 뒤, 2026-10-20).
화면은 `rexpe_0083_01.act`(#PROC_TYP_CD=P11). 결제 건 하나마다:

    미청구 카드내역 [조회] → 결제 건 라디오(card.pick — 사용일 · 금액 · 승인번호 · 카드 뒷자리 · 가맹점이 맞는 줄 **하나**일 때만)
    → ERP 가 채운 사용일 · 청구액이 폴더와 같은지 → 비목(#PAY_EXP_CD — 청구구분보다 먼저, 담당자) → 청구구분 라디오
    → (90) 기타: 청구내역(#REQ_PTCL) = `NN_건명`
      (17) 회의비: 증빙 [신규등록] → 회의록등록 창에 회의록(.hwpx)의 시간(HH:MM) · 장소 · 목적 · 내용 · 외부참석자 → 창의 [저장]
                   → ERP 가 채운 청구내역 앞에 `NN_`(공문의 비목). 참여인력 · 내부참석자는 [행 추가] 의 사람 찾기 창에서 하나로 확실할 때만
                   앱이 고르고(attendees.py, 실측 2026-11-11), 못 고른 사람은 노란 띠로 사람이. 다 들었는지는 두 표의 이름으로 본다
      (85) 소모성물품: [등록] 창이 미실측이라 **사람이** 물품 내역 · 물품검수 정보를 넣고 [계속] → 청구내역 앞에 `NN_`
    → 첨부(PDF · 그림) → 대표적요(#APPL_CONT) → 저장 전 검사 → [저장](form.save_draft) → 결의번호 · 줄이 늘었는지

확실하지 않으면 그 자리에서 **사람에게 묻는다**(ask — 장학금과 같은 노란 띠). 누르는 것(담당자 허락 2026-10-20 "네 눌러도 됩니다"):
[조회](#btn_cardList) · 결제 건 라디오 · 청구구분 라디오 · 증빙 [신규등록](#btn_addEvid2) · 회의록등록 창의 외부참석자 [행 추가](#btnRowAdd2) ·
(attendees.py 가) 참여인력 · 내부참석자 [행 추가] 와 그 사람 찾기 창의 [검색] · 줄 체크 · [확인] · 회의록등록 창의 [저장](#save) · 작성 화면 [저장] · 첨부(attach.py). [신청] · [삭제] · [초기화] · '새 청구서' · [카드매출전표] · '과제카드' 링크 ·
[불러오기] · 회의록 출력 · 행 삭제는 누르지 않는다(tests/test_safety.py). 새 카드청구 화면은 session 이 결의서내역의 [카드청구](#P11)로 띄운다
(navigate.open_card_sheet, 담당자 허락 2026-10-20) — 이 모듈은 그 화면 안에서만 누른다.

이 모듈은 Playwright 를 들여오지 않는다 — session.py 가 넘겨준 page · frame 만 쓴다.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import time
import traceback
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field, replace

from . import attach, attendees, card, conference, participants as part_mod, skip
from .form import DB_ERROR, FRAME_VISIBLE_JS, SAVE_AGAIN, SAVE_AGAIN_WAIT, SET_SELECT_JS, SET_TEXT_JS, read_state, save_draft
from .payee import CLICK_ID_JS, ROWS_JS, close_stale, find_popup, open_popup, wait_closed, wait_until
from .schema import CATEGORY_CODES, parse_amount

Ask = Callable[[str], bool]
MAX_ASKS = 3
TEST_PREFIX = "[시험] "

LIST_BUTTON_ID = "btn_cardList"          # 미청구 카드내역 [조회]
MINUTES_BUTTON_ID = "btn_addEvid2"       # (17) 증빙 [신규등록] → 회의록등록 창
MINUTES_SAVE_ID = "save"                 # 회의록등록 창의 [저장]
EXTERNAL_ADD_ID = "btnRowAdd2"           # 회의록등록 창의 외부참석자 [행 추가]
ALLOWED_CLICK_IDS = frozenset({LIST_BUTTON_ID, MINUTES_BUTTON_ID, MINUTES_SAVE_ID, EXTERNAL_ADD_ID})
# 절대 누르지 않는다 — 신청 · 지우기 · 다른 창(미실측) · 다른 증빙 불러오기
FORBIDDEN_IDS = ("btn_addEvid", "btn_addEvid3", "btn_gridCard", "btnRowDel", "btnRowDel1", "btnRowDel2",
                 "btnEmpInfo", "CALL_PRE_SFRC", "oz_report", "confirmBtn", "btn_addCheckDate", "btn_addUser", "btn_addRCVRUserNm",
                 "btnRcvr", "bgtAmtPU", "btnModApplCont")
ATTACH_SUFFIXES = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".bmp")
WEEKEND_WORDS = ("토요일", "일요일")
MIN_CONTENT = 20                         # 회의내용 20자 이상(#CFRC_CONTENT_LENGTH_LIMITED, 실측 ②)
# 회의록등록 칸의 글자 한도 — (영문 기준 자 수, 한글 한 자를 몇 자로 세나). 2026-12-14 실제(담당자 기록 18:49): 학생 회의록 PDF 의 내용(1,500자)을
# 넣자 ERP 가 '한글 1000자(영문 2000자) 초과 입력할 수 없습니다.' 를 띄웠고, 그 창의 [저장] 이 Database 오류로 거절됐다 — 담당자가 손으로 세 번
# 다시 눌러도 같았다(내용이 짧은 앞 결제 건 넷은 저장됨). 넣기 전에 한도까지 문장 끝에서 자르고(fit_erp), 다른 칸 · 다른 한도의 알림이 오면 그 글에서
# 한도를 읽어(limit_from) 그 칸을 다시 자른다 — 한도를 코드에 박아 두지 않고 ERP 가 말하는 대로
FIELD_LIMITS: dict[str, tuple[int, int]] = {"CFRC_CONT": (2000, 2)}
LIMIT_RE = re.compile(r"한\s*글\s*([\d,]+)\s*자\s*\(\s*영\s*문\s*([\d,]+)\s*자\s*\)\s*(?:초과|이상|까지|이내)")
CUT_RE = re.compile(r"(?<=[.!?。])\s+|\s+(?=(?:\d{1,2}[.)]|[-•·▪○◦※]|[가-하][.)])\s)")
# 회의록등록 [저장] 때 ERP 가 '김○○ 외 0명이 회의일자(2026-11-12)에 출장중입니다. … 계속 처리하시겠습니까?' 를 묻는다(2026-12-14 실제).
# 담당자 2026-12-14 "이럴땐 가능한 참여인력 중 아무나 선택해서 넣고 검토필요로 표시하기" — 그 확인 창은 '취소' 하고 그 사람을 뺀 채 창을 새로 열어
# 다시 넣는다(빠진 자리는 참여인력 임의로). 확인 창은 한 사람 이름만 대므로('외 N명') 한 번에 한 사람씩, TRIP_ROUNDS 번까지
TRIP_RE = re.compile(r"([^\s,]+?)\s*외\s*(\d+)\s*명이\s*회의\s*일자.{0,24}?출장\s*중")
TRIP_ROUNDS = 4
# 회의록등록 [저장] 때 '동일 시간에 등록되어있는 회의 내역이 있습니다. 그래도 회의를 등록하시겠습니까?'(2026-12-15 실제) — [확인] 하고 신청 전 확인에 남긴다
SAME_TIME_RE = re.compile(r"동일\s*시간에\s*등록")
WATCH_NOTE = "(그동안 앱이 이 창들의 화면 구조를 저절로 남깁니다 — 끝나고 [로그 보내기] 를 누르면 다음부터 앱이 합니다)"
DEFAULT_LIMIT = 50000                    # 회의비 1인 한도 — 회의록등록 창의 숨은 #CFRC_LIMITED_AMT(실측 50000). 미리 보기에서만 이 값을 쓴다

# 카드청구 작성 화면 — 일반청구(P10) 와 같은 칸 이름이 많아 #PROC_TYP_CD 로 가른다
PROBE_JS = """() => { const p = document.querySelector('#PROC_TYP_CD');
  return !!(p && p.value === 'P11' && document.querySelector('#btn_cardList') && document.querySelector('#REQ_PTCL')); }"""
MINUTES_PROBE_JS = """() => !!(document.querySelector('#CFRC_PLCE') && document.querySelector('#CFRC_ST_DTM')
  && document.querySelector('#CFRC_CONT') && document.querySelector('#save'))"""

# 보이는 청구구분 라디오(name=REQ_DIV_CD) 중 값이나 글자가 '(code)' 인 것을 켠다. 비목을 고르기 전에는 비활성이다(담당자 2026-10-20).
REQ_DIV_CLICK_JS = """(code) => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const txt = e => (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').trim();
  // 라디오마다 id 가 모두 'REQ_DIV_CD' 라(실측 ①) label[for] 로는 못 가린다 — 값, 아니면 감싼 label · 바로 뒤 글자
  const labelOf = r => {
    const lab = r.closest('label'); if (lab) return txt(lab);
    let n = r.nextSibling; while (n && n.nodeType === 3 && !n.textContent.trim()) n = n.nextSibling;
    if (n && n.nodeType === 3) return n.textContent.trim();
    if (n && n.nodeType === 1 && n.tagName !== 'INPUT') return txt(n);
    return '';
  };
  const radios = Array.from(document.querySelectorAll('input[type=radio][name=REQ_DIV_CD]'));
  const want = String(code);
  const hits = radios.filter(r => r.value === want || labelOf(r).replace(/\\s+/g, '').startsWith('(' + want + ')'));
  const hit = hits.find(vis) || hits[0];
  if (!hit) return {ok: false, why: '청구구분에 (' + want + ') 가 없음'};
  if (hit.disabled) return {ok: false, why: '청구구분이 비활성 — 비목을 먼저 고르세요'};
  if (!vis(hit)) return {ok: false, why: '청구구분이 화면에 보이지 않음'};
  if (hit.checked) return {ok: true, same: true};
  hit.click();
  return {ok: hit.checked, why: hit.checked ? '' : '눌렀는데 켜지지 않음'};
}"""
REQ_DIV_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const all = Array.from(document.querySelectorAll('input[name=REQ_DIV_CD]'));
  const on = all.filter(r => r.checked);
  return {value: String(((on.filter(vis)[0]) || on[0] || {}).value || ''), enabled: all.some(r => vis(r) && !r.disabled)};
}"""
# 청구구분을 고른 뒤 증빙 단추가 보이는지 — (17) 은 [신규등록] #btn_addEvid2 · [불러오기] #btn_addEvid3, (85) 는 [등록] #btn_addEvid(실측 14절).
# (17) · (85) · (90) 밖의 청구구분은 증빙 창이 미실측이라, 단추가 보이면 사람이 작성하고 안 보이면 (90) 처럼 증빙 없이 간다. 읽기만 한다.
EVIDENCE_BUTTONS_JS = """() => { const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  return ['btn_addEvid', 'btn_addEvid2', 'btn_addEvid3'].some(id =>
    Array.from(document.querySelectorAll('[id="' + id + '"]')).some(vis)); }"""
# 보이는 링크의 글자 — 붙은 증빙 요약(#REQ_DIV_LNK '물품명:…' · '회의일자:…', 실측 15:32)
LINK_TEXT_JS = """(id) => { const all = Array.from(document.querySelectorAll('[id="' + id + '"]'));
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const el = all.find(vis); return el ? (el.innerText || el.textContent || '').replace(/\\s+/g, ' ').trim() : ''; }"""
# JGM 줄 번호(r)로 그 줄의 라디오를 누른다 — 행 라디오의 name 은 그리드를 다시 그리면 바뀐다(radioJGM13 → radioJGM22, 실측 ④)
PICK_R_JS = """(r) => {
  const vis = e => { const b = e.getBoundingClientRect(); return b.width > 0 && b.height > 0; };
  const row = Array.from(document.querySelectorAll('.jgrid-row')).find(e => vis(e) && String(e.getAttribute('r')) === String(r));
  if (!row) return {ok: false, why: '그 줄이 화면에 없음'};
  const box = row.querySelector('input[type=radio]');
  if (!box) return {ok: false, why: '줄에 선택 칸이 없음'};
  box.click();
  if (!box.checked) { box.checked = true; box.dispatchEvent(new Event('change', {bubbles: true})); }
  return {ok: true};
}"""
SCROLL_JS = """(how) => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const v = Array.from(document.querySelectorAll('.jgrid-viewport')).find(e => vis(e) && e.querySelector('.jgrid-row'));
  if (!v) return {ok: false};
  if (how === 'top') v.scrollTop = 0;
  else if (typeof how === 'number') v.scrollTop = how;
  else if (how === 'next') v.scrollTop = Math.min(v.scrollHeight, v.scrollTop + Math.max(40, v.clientHeight - 60));
  return {ok: true, top: v.scrollTop, h: v.clientHeight, sh: v.scrollHeight};
}"""
GRID_SIGNATURE_JS = """() => { const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const rows = Array.from(document.querySelectorAll('.jgrid-row')).filter(vis);
  return rows.length + '|' + rows.map(r => (r.textContent || '').replace(/\\s+/g, '')).join('/').slice(0, 400); }"""
# 회의록등록 창 — 외부참석자 표(머리글 '성명* | 소속*' 둘뿐인 표)의 보이는 줄 수 · 빈 마지막 줄 채우기. 표를 못 찾으면 dynamic-input 칸으로.
EXTERNAL_ROWS_SNIPPET = """
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const norm = s => (s || '').replace(/[\\s*]/g, '');
  const table = Array.from(document.querySelectorAll('table')).find(t => {
    const heads = Array.from(t.querySelectorAll('th')).map(th => norm(th.textContent)).filter(x => x);
    return heads.length === 2 && heads[0] === '성명' && heads[1] === '소속';
  });
  const rows = table ? Array.from(table.querySelectorAll('tr')).filter(tr => vis(tr) && tr.querySelector('input[name=CFRC_OUT_EMP_NM]'))
                     : Array.from(document.querySelectorAll('input[name=CFRC_OUT_EMP_NM].dynamic-input')).filter(vis).map(e => e.closest('tr') || e.parentElement);
"""
EXTERNAL_COUNT_JS = "() => {" + EXTERNAL_ROWS_SNIPPET + " return rows.length; }"
# 빈 외부참석자 줄 — 창이 처음부터 빈 줄 하나(OUT_COUNT 1)를 두고 열릴 수 있어(실측 2026-11-11) [행 추가] 전에 그 줄부터 채운다
EXTERNAL_EMPTY_JS = "() => {" + EXTERNAL_ROWS_SNIPPET + """
  return rows.filter(tr => { const n = tr.querySelector('input[name=CFRC_OUT_EMP_NM]'); return n && !n.value.trim(); }).length; }"""
EXTERNAL_FILL_JS = "([name, org]) => {" + EXTERNAL_ROWS_SNIPPET + """
  const row = rows.find(tr => { const n = tr.querySelector('input[name=CFRC_OUT_EMP_NM]'); return n && !n.value.trim(); });
  if (!row) return {ok: false, why: '빈 외부참석자 줄이 없음'};
  const put = (el, value) => { if (!el || el.readOnly || el.disabled) return false; el.focus(); el.value = value;
    for (const t of ['input', 'keyup', 'change']) el.dispatchEvent(new Event(t, {bubbles: true})); el.blur(); return true; };
  const okName = put(row.querySelector('input[name=CFRC_OUT_EMP_NM]'), name);
  const okOrg = put(row.querySelector('input[name=DEPT_NM]'), org);
  return {ok: okName && okOrg, why: okName ? (okOrg ? '' : '소속 칸에 넣지 못함') : '성명 칸에 넣지 못함'};
}"""
EXTERNAL_NAMES_JS = "() => {" + EXTERNAL_ROWS_SNIPPET + """
  return rows.map(tr => { const n = tr.querySelector('input[name=CFRC_OUT_EMP_NM]'); return n ? n.value.trim() : ''; }).filter(x => x); }"""
# 회의록등록 창의 식비청구(name=MEAL_REQ_YN, 머리글 '식비청구 | 예 아니오') — 다과비는 '아니오' 를 고르고 회의비(다과)(B) #SNACK_COST 에 금액
# (담당자 2026-11-11). ERP 는 결제 금액을 회의비(식비)(A) #MEAL_COST 에 넣어 둔다(실측). '아니오' 가 하나로 정해질 때만 고르고, 이미 켜져 있으면 그대로
MEAL_NO_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const label = r => { const l = r.id && document.querySelector('label[for="' + r.id + '"]');
    if (l) return l.textContent || ''; const n = r.nextSibling; return n ? (n.textContent || '') : ''; };
  const radios = Array.from(document.querySelectorAll('input[type=radio][name=MEAL_REQ_YN]')).filter(vis);
  let no = radios.filter(r => /아니/.test(label(r)));
  if (!no.length) no = radios.filter(r => r.id === 'MEAL_REQ_YN_2');
  if (no.length !== 1) return {ok: false, why: "식비청구 '아니오' 가 " + no.length + '개'};
  if (!no[0].checked) no[0].click();
  return {ok: no[0].checked, why: no[0].checked ? '' : "'아니오' 가 골라지지 않음"};
}"""
# 회의록등록 창의 참여인력(#rtaskTb) · 내부참석자(#rtaskTb1) 줄에 들어 있는 사람(실측 2026-11-11 11:34) — 읽기만.
# 참여인력 줄: 사번 #CFRC_IN_EMP_NO · 성명 #CFRC_IN_EMP_NM(둘 다 읽기전용) · 소속 · 참여기간. 내부참석자 줄: 사번(읽기전용) · 성명 #CFRC_OUT_EMP_NM
# (외부참석자와 같은 이름) · 돋보기 · 소속. 두 표 모두 숨은 본뜸 줄이 하나 있어 보이는 줄만 센다. id 가 없으면 머리글로 표를 찾는다.
INSIDE_NAMES_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const norm = s => (s || '').replace(/[\\s*]/g, '');
  const heads = t => Array.from(t.querySelectorAll('th')).map(th => norm(th.textContent)).filter(x => x).join('|');
  const out = [];
  for (const [kind, id, want] of [['part', 'rtaskTb', '사번/학번|성명|소속|참여기간'], ['internal', 'rtaskTb1', '사번/학번|성명|소속']]) {
    const table = document.getElementById(id) || Array.from(document.querySelectorAll('table')).find(t => heads(t) === want);
    if (!table) continue;
    for (const tr of table.querySelectorAll('tr')) {
      if (!vis(tr)) continue;
      const names = Array.from(tr.querySelectorAll('input[name=CFRC_IN_EMP_NM], input[name=CFRC_OUT_EMP_NM]')).map(e => e.value.trim()).filter(x => x);
      const no = tr.querySelector('input[name=CFRC_IN_EMP_NO]');
      if (names.length) out.push({kind, name: names[0], no: no ? no.value.trim() : ''});
    }
  }
  return out;
}"""


# ── 결과 ─────────────────────────────────────────────────────────────────
@dataclass
class Entry:
    """ERP 에 넣을 값 하나 — 미리 보기 창이 칸 · 값 · 어디서 · 확인할 것으로 나눠 보인다
    (담당자 2026-11-11 "한눈에 뭐가 입력되고 뭐가 확인이 필요한 건지 알 수 있도록")."""
    label: str
    value: str
    source: str = ""
    check: str = ""                  # 비면 그대로 넣어도 되는 값, 있으면 사람이 볼 까닭


@dataclass
class ItemResult:
    index: int
    name: str
    status: str = "waiting"          # planned · saved · skipped · stopped
    lines: list[str] = field(default_factory=list)
    note: str = ""
    review: list[str] = field(default_factory=list)     # 저장했지만 [신청] 전에 사람이 볼 것
    entries: list[Entry] = field(default_factory=list)  # 미리 보기 — 넣을 값 하나하나
    part_list: list[dict] | None = None                  # 회의록등록 창에서 읽은 ERP 참여인력 목록(session 이 과제마다 기억 — 미리 보기용)
    appl_saved: str | None = None                        # [저장] 바로 뒤 대표적요 칸 — 앱이 다시 넣기 전 값(run 이 마지막 건으로 저장됐는지 본다)


@dataclass
class CardReport:
    dry_run: bool
    summary: str = ""                 # 대표적요
    results: list[ItemResult] = field(default_factory=list)
    blocked: str = ""
    stopped: bool = False
    req_cnt: str = ""
    messages: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)       # 청구서 전체에 대한 신청 전 확인할 것
    appl_ok: bool = True
    part_list: list[dict] | None = None                  # 마지막으로 읽은 ERP 참여인력 목록(ItemResult.part_list)

    @property
    def saved(self) -> int:
        return sum(1 for r in self.results if r.status == "saved")

    def review_items(self) -> list[str]:
        return list(self.notes) + [f"{r.index + 1}. {r.name} — {item}" for r in self.results for item in r.review]

    def lines(self) -> list[str]:
        head = "미리 보기 (ERP 에 넣지 않음)" if self.dry_run else f"ERP 임시저장 {self.saved}건" + (" — 멈춤" if self.stopped else "")
        out = [head, f"대표적요: {self.summary}"] + ([f"결의번호 {self.req_cnt}"] if self.req_cnt else [])
        if self.blocked:
            out.append("✗ " + self.blocked)
        review = self.review_items()
        if review:
            out.append(f"신청 전 확인할 것 {len(review)}건:")
            out.extend("  ! " + item for item in review)
        for r in self.results:
            mark = {"saved": "✓", "planned": "·", "skipped": "–", "stopped": "■"}.get(r.status, "·")
            out.append(f"{mark} {r.index + 1}. {r.name}" + (f" — {r.note}" if r.note else ""))
            out.extend("    " + line for line in r.lines)
        if not self.dry_run:
            out.append("사람이 할 것: ERP 에서 청구내역을 검토하고 [신청] 을 직접 누르세요 — 앱은 누르지 않습니다")
        return out


# ── 계획(미리 보기) ────────────────────────────────────────────────────────
def main_summary(sheet: card.CardSheet, test_mode: bool = False) -> str:
    return (TEST_PREFIX if test_mode else "") + sheet.main_summary


def attachments(item: card.CardItem) -> list[str]:
    """올릴 파일 — 결제 건 폴더의 PDF · 그림. 공문을 맨 앞에. 회의록(.hwpx) · 물품 표(.xlsx)는 PDF 로 저장해 두면 붙는다."""
    files = [p for p in item.files if p.lower().endswith(ATTACH_SUFFIXES)]
    files.sort(key=lambda p: (p != item.notice, p))
    return attach.attachable(files)


def erp_len(text: str, wide: int = 2) -> int:
    """ERP 가 세는 글자 수 — 영문 · 숫자 · 기호는 한 자, 한글처럼 넓은 글자는 wide 자('한글 1000자(영문 2000자)')."""
    return sum(1 if ord(c) < 128 else wide for c in text or "")


def fit_erp(text: str, limit: int, wide: int = 2) -> tuple[str, bool]:
    """ERP 한도(limit · wide)에 맞게 자른다 — (넣을 글, 잘랐나). 한도 안의 마지막 문장 끝 · 항목 앞에서 자르되 너무 짧아지면(한도의 70% 아래) 한도에서."""
    if not text or erp_len(text, wide) <= limit:
        return text, False
    used, cut = 0, 0
    for i, c in enumerate(text):
        used += 1 if ord(c) < 128 else wide
        if used > limit:
            break
        cut = i + 1
    head = text[:cut]
    ends = [m.start() for m in CUT_RE.finditer(head)]
    good = [e for e in ends if erp_len(head[:e], wide) >= limit * 0.7]
    return (head[:good[-1]] if good else head).rstrip(" ,·/-"), True


def limit_from(message: str) -> tuple[int, int] | None:
    """ERP 알림 '한글 1000자(영문 2000자) 초과 입력할 수 없습니다' → (2000, 2). 다른 글이면 None."""
    hit = LIMIT_RE.search(message or "")
    if not hit:
        return None
    wide_chars, narrow = int(hit.group(1).replace(",", "")), int(hit.group(2).replace(",", ""))
    if not wide_chars or not narrow:
        return None
    return narrow, max(1, round(narrow / wide_chars))


def limit_note(key: str, full: str, put: str) -> str:
    limit, wide = FIELD_LIMITS.get(key, (0, 2))
    what = {"CFRC_CONT": "회의내용", "CFRC_PURS": "회의목적", "CFRC_PLCE": "회의장소"}.get(key, key)
    return (f"{what}이 ERP 한도(한글 {limit // max(wide, 1):,}자 · 영문 {limit:,}자)를 넘어 앞부분 {len(put):,}자만 넣었습니다"
            f"(전체 {len(full):,}자) — 나머지는 첨부한 회의록에 있습니다. 회의록등록에서 확인하세요")


def meeting_plan(item: card.CardItem, members: list[part_mod.Member]) -> tuple[dict, list[part_mod.Attendee], list[str]]:
    """회의록등록 창에 넣을 값 · 참석자 나누기 · 모자란 것. 값 키는 창의 칸 id. 한도(FIELD_LIMITS)가 있는 칸은 그 안으로 자른다(limit_note)."""
    m = item.meeting or card.Minutes()
    values = {"CFRC_ST_DTM": m.start, "CFRC_END_DTM": m.end, "CFRC_PLCE": m.place, "CFRC_PURS": m.agenda,
              "CFRC_CONT": full_content(m)}
    for key, (limit, wide) in FIELD_LIMITS.items():
        if values.get(key):
            values[key], _cut = fit_erp(values[key], limit, wide)
    missing = [label for key, label in (("CFRC_ST_DTM", "회의 시작 시각"), ("CFRC_END_DTM", "끝 시각"), ("CFRC_PLCE", "회의장소"),
                                        ("CFRC_PURS", "회의목적(안건)"), ("CFRC_CONT", "회의내용")) if not values[key]]
    if values["CFRC_CONT"] and len(values["CFRC_CONT"].replace(" ", "")) < MIN_CONTENT:
        missing.append(f"회의내용이 {MIN_CONTENT}자보다 짧음")
    people = part_mod.classify(m.attendees, members, m.numbers, m.number_from, getattr(m, "side_numbers", ()), getattr(m, "stand_in", False))
    if not people:
        missing.append("참석자 이름")
    return values, people, missing


def full_content(m: card.Minutes) -> str:
    return " ".join(p.strip() for p in m.content if p.strip())


def cut_fields(item: card.CardItem, values: dict) -> list[tuple[str, str, str]]:
    """한도로 자른 칸 — (칸 id, 원래 글, 넣을 글)."""
    m = item.meeting or card.Minutes()
    full = {"CFRC_PLCE": m.place, "CFRC_PURS": m.agenda, "CFRC_CONT": full_content(m)}
    return [(key, full[key], values.get(key, "")) for key in full if full[key] and values.get(key, "") != full[key]]


def _source(m: card.Minutes, key: str) -> str:
    return card.SOURCE_TEXT.get(m.sources.get(key, ""), "회의록")


def _meeting_check(m: card.Minutes, key: str, missing: bool) -> str:
    if missing:
        return "회의록에서 못 읽음 — 노란 띠가 뜨면 회의록등록 창에 직접"
    if m.sources.get(key) == "ai":
        return "AI 가 읽은 값 — 회의록등록 창에서 맞는지 확인"
    return ""


def _meeting_entries(item: card.CardItem, values: dict, people: list, need: int, listed: bool = True) -> list[Entry]:
    """회의록등록 창에 들어갈 칸 — 시간 · 장소 · 목적 · 내용 · 참석자 · 회의비 · 인원."""
    m = item.meeting or card.Minutes()
    out = []
    start, end = values["CFRC_ST_DTM"], values["CFRC_END_DTM"]
    time_src = _source(m, "start") + (" · 끝은 시작 + 1시간(회의록에 끝 시각 없음)" if m.end_guessed else
                                      "" if m.sources.get("end", "") == m.sources.get("start", "") else " · 끝 " + _source(m, "end"))
    time_check = _meeting_check(m, "start", not start) or _meeting_check(m, "end", not end)
    out.append(Entry("회의 시간", f"{start or '?'} ~ {end or '?'}", time_src, time_check))
    out.append(Entry("장소", values["CFRC_PLCE"] or "?", _source(m, "place"), _meeting_check(m, "place", not values["CFRC_PLCE"])))
    out.append(Entry("목적(안건)", values["CFRC_PURS"] or "?", _source(m, "agenda"), _meeting_check(m, "agenda", not values["CFRC_PURS"])))
    content = values["CFRC_CONT"]
    short = bool(content) and len(content.replace(" ", "")) < MIN_CONTENT
    full = full_content(m)
    cut = bool(content) and content != full
    limit, wide = FIELD_LIMITS.get("CFRC_CONT", (0, 2))
    out.append(Entry("내용", (content[:90] + "…" if len(content) > 90 else content) or "?", _source(m, "content")
                     + (f" · {len(content)}자" if content else "") + (f"(전체 {len(full):,}자)" if cut else ""),
                     f"{MIN_CONTENT}자보다 짧음 — ERP 가 저장을 막음" if short else
                     f"ERP 한도(한글 {limit // max(wide, 1):,}자)를 넘어 앞부분만 넣음 — 나머지는 첨부한 회의록" if cut else
                     _meeting_check(m, "content", not content)))
    # 참여인력 명단 = 설정의 참여연구원 명단 파일 + 지난번 넣을 때 읽어 둔 ERP 참여인력 목록(participants.remembered). 둘 다 없으면 미리 보기는 참여인력을 못 가린다
    who_src = _source(m, "attendees") + (" → 참여인력 명단으로 나눔" if listed else
                                         " → 참여인력 명단이 아직 없음(설정의 참여연구원 명단 · 한 번 넣으면 앱이 그 과제의 ERP 참여인력 목록을 기억)")
    # 담당자 2026-12-18 차례 — ① 이름이 참여인력 명단에 있으면 참여인력(먼저) ② 회의록 명단에 학번 · 사번이 있으면 내부참석자(그 번호로만 찾고,
    # 못 찾거나 이름이 다르면 외부참석자 — 소속 = 그 학번, 검토필요) ③ 둘 다 아니면 외부참석자(소속 · 이름)
    for kind, how in (("part", "이름이 참여인력 명단에 있음 — 참여인력으로 먼저, 앱이 참여인력 [행 추가] 창에서 고름(같은 이름이 여럿이면 직번으로)"),
                      ("internal", ("회의록이 없어 결과보고 · 서명부로 읽은 명단 — 학번 · 사번이 있으면 그 번호로, 없으면 이름(· 소속)으로 인적정보조회에서 찾고, "
                                   "못 찾으면 건너뛰고 외부참석자(소속 = 학번, 번호가 없으면 명단의 소속)로 넣고 검토필요" if getattr(m, "stand_in", False) else
                                   "회의록 명단에 학번 · 사번이 있음 — 인적정보조회에서 그 번호로만 찾고(이름으로 다시 찾지 않음), 못 찾거나 찾은 사람의 이름이 다르면 "
                                   "건너뛰고 외부참석자(소속 = 그 학번 · 성명 = 이름)로 넣고 검토필요")
                       + ". 넣을 때 ERP 참여인력 목록에 이름이 있으면 참여인력으로"),
                      ("external", "참여인력도 아니고 회의록 명단에 학번 · 사번이 없음 — 앱이 성명 · 소속을 넣음(ERP 에서 찾지 않음). "
                                   "넣을 때 ERP 참여인력 목록에 이름이 있으면 참여인력으로")):
        group = [p for p in people if p.kind == kind]
        if group:
            # 번호를 어디서 읽었나 — 참여연구원 명단 말고 증빙(회의록 표 · 서명부 · AI)에서 온 것만 적는다
            froms = sorted({p.no_from.replace(part_mod.ROSTER + " · ", "") for p in group
                            if p.emp_no and p.no_from and p.no_from != part_mod.ROSTER})
            src = f"{who_src} · 학번 · 사번: {', '.join(froms)} · {how}" if froms else f"{who_src} · {how}"
            checks = ["AI 가 읽은 사람 — 회의록등록 창에서 확인"] if m.sources.get("attendees") == "ai" else []
            # 같은 말은 한 번에 — '가, 나, 다: 학번 · 사번이 없어 이름으로 찾음 …'
            said: dict[str, list[str]] = {}
            for p in group:
                for text in (p.hint, p.note):
                    if text:
                        said.setdefault(text, []).append(p.name)
            checks += [f"{', '.join(names)}: {text}" for text, names in said.items()]
            if kind in ("internal", "external") and not listed:
                checks.append("참여인력 명단이 없어 미리 보기에서는 참여인력을 가리지 못함 — 넣을 때 ERP 참여인력 목록에 이름이 있으면 참여인력으로 넣음")
            out.append(Entry(part_mod.Attendee("", kind=kind).kind_name, f"{len(group)}명: " + ", ".join(p.label() for p in group), src,
                             " · ".join(checks)))
    short_heads = need - len(people)
    out.append(Entry("인원", f"{len(people)}명 (1인 {DEFAULT_LIMIT:,}원 한도로 {need}명 이상)",
                     "회의록 참석자 수",
                     f"{short_heads}명이 모자라 참여인력에서 임의로 넣고 저장 — 누가 들어갔는지 확인" if short_heads > 0 else ""))
    if item.snack:
        weak = item.snack_from.startswith(("가맹점", "AI"))
        out.append(Entry("회의비", f"다과(B) {item.amount:,}원 · 식비청구 '아니오'" if item.amount else "다과(B) · 식비청구 '아니오'",
                         f"다과비로 봄 — {item.snack_from}", "다과비가 맞는지 확인" if weak else ""))
    else:
        out.append(Entry("회의비", f"식비(A) {item.amount:,}원" if item.amount else "식비(A)", "ERP 가 결제 금액을 넣어 둠"))
    return out


NAME_TITLE_RE = r"(?:교수|학생|님|연구원|연구교수|박사|조교|대학원생|선생|씨|팀장|위원)"


def name_in(text: str, name: str) -> bool:
    """글에 그 이름이 낱말로 있나 — 앞뒤가 한글이 아니거나 뒤에 직함('교수' · '님' …)이 붙은 것. '가나다라' 안의 '가나다' 는 아니다."""
    name = re.sub(r"\s+", "", name or "")
    if len(name) < 2:
        return False
    return bool(re.search(rf"(?<![가-힣]){re.escape(name)}(?:(?![가-힣])|(?={NAME_TITLE_RE}))", text or ""))


def conference_people(item: card.CardItem, members: list[part_mod.Member]) -> tuple[list[part_mod.Member], str]:
    """(97) 학회참가의 참여자 — 참여인력 명단(참여연구원 명단 파일 + 앱이 기억한 ERP 참여인력 목록)에 있는 사람 가운데 결제 건 폴더의 파일 이름 ·
    문서(공문 · 참가확인서 · 영수증) 글에 이름이 나오는 사람만(담당자 2026-12-14 "참여자 정보는 참여인력만 넣을 수 있습니다. 참여인력 외 사람은
    넣지 않아도 됩니다"). 명단에 같은 이름이 여럿이면 한 번만(사번은 ERP 창에서 고른다). 돌려주는 둘째 것은 어디서 찾았는지 한 줄."""
    conf = item.conference
    if conf is None or not members:
        return [], ""
    out: list[part_mod.Member] = []
    seen: set[str] = set()
    for member in members:
        key = re.sub(r"\s+", "", member.name or "")
        if key and key not in seen and name_in(conf.text, key):
            seen.add(key)
            out.append(member)
    return out, "참여인력 명단에 있는 사람 가운데 결제 건 폴더의 파일 이름 · 문서에 이름이 나오는 사람"


def conference_other(item: card.CardItem, members: list[part_mod.Member]) -> str:
    """(97) 학회참가인데 결제 건 폴더의 파일(지원명단 · 지원내역 · 참가명단 · 참가확인서 · 공문 · 파일 이름)에 참여인력 이름이 하나도 없으면
    (90) 기타로 넣을 까닭 — 아니면 ''. 담당자 2026-12-16 "내가 청구종류를 학회참가라고 적었는데 지원명단,내역, 참가명단 등 파일에서 참여인력이
    없다면 청구종류를 기타로 선택하고 저장해주세요"(학회참가의 참여자는 참여인력만 넣을 수 있다 — 2026-12-14). 참여인력 명단(설정의 참여연구원 명단 ·
    앱이 기억한 ERP 참여인력 목록)을 모르면 가리지 못해 '' — 학회참가 그대로. 미리 보기에서 사람이 청구구분을 고쳐 둔 건도 그대로."""
    from . import card_edits
    if item.req_div != "97" or not members or item.req_div_from == card_edits.FROM_TEXT:
        return ""
    people, _how = conference_people(item, members)
    if people:
        return ""
    return (f"폴더 이름은 (97) 학회참가지만 결제 건 폴더의 파일(지원명단 · 지원내역 · 참가명단 · 참가확인서 · 공문)에 참여인력 {len(members)}명 "
            "가운데 이름이 나오는 사람이 없어 (90) 기타로 넣음")


def _conference_entries(item: card.CardItem, members: list[part_mod.Member]) -> list[Entry]:
    conf = item.conference or card.Conference()
    people, how = conference_people(item, members)
    out = [Entry("학회명", conf.name or "?", conf.name_from, "" if conf.name else "학회명을 모름 — 폴더 건명에 학회 이름을 적어 주세요"),
           Entry("기간", conf.period or "?", conf.period_from, "" if conf.start else "공문 · 참가확인서에서 기간을 못 읽음 — 학회를 새로 등록할 때 직접"),
           Entry("장소", conf.place or "?", conf.place_from, "" if conf.place else "장소를 못 읽음 — 학회를 새로 등록할 때 직접")]
    if not members:
        out.append(Entry("참여자(참여인력)", "?", "참여인력 명단이 아직 없음",
                         "참여인력 명단(설정의 참여연구원 명단 · 회의비를 한 번 넣으면 앱이 그 과제의 ERP 참여인력 목록을 기억)이 없어 참여자를 못 정함 — "
                         "노란 띠가 뜨면 참여인력만 직접"))
    else:
        out.append(Entry("참여자(참여인력)", f"{len(people)}명: " + ", ".join(p.name + (f"({p.emp_no})" if p.emp_no else "") for p in people)
                         if people else "0명", how,
                         "" if people else "폴더의 파일 이름 · 문서에 참여인력 이름이 없음 — 참가확인서 이름을 '이름_참가확인서' 꼴로 두면 찾음"))
    out.append(Entry("증빙", "[등록] → 학회 검색(있으면 고름, 없으면 위 값으로 학회를 등록한 뒤 고름) → 참여기간 · 참여자(참여인력만) → [저장]",
                     "앱이 작성(학술행사참가 창)",
                     "" if conf.name and conf.start and conf.place else
                     "학회를 새로 등록해야 하면 비어 있는 칸(?)은 노란 띠에서 직접 넣고 등록 칸의 [저장]"))
    return out


def plan_item(item: card.CardItem, index: int, members: list[part_mod.Member] | None = None) -> ItemResult:
    result = ItemResult(index=index, name=item.name, status="planned")
    lines = result.lines
    entries = result.entries
    pick_check = " · ".join(item.blocking() + (["금액을 모름 — 넣을 때 미청구 카드내역에서 맞는 줄을 직접 고르시면 그 결제 금액으로 넣음"
                                                  + (f"(공문의 계획 금액 {item.plan_amount:,}원은 쓰지 않음)" if item.plan_amount else "")]
                                                 if item.amount is None else []))
    entries.append(Entry("결제 건", (f"{item.used:%Y-%m-%d} · " if item.used else "") + (f"{item.amount:,}원" if item.amount is not None else "금액 모름")
                         if item.used or item.amount is not None else "?",
                         "미청구 카드내역에서 사용일 · 금액이 같은 줄을 고름" + (f" — 금액은 {item.amount_from}" if item.amount_from else ""),
                         pick_check))
    entries.append(Entry("비목", CATEGORY_CODES.get(item.code, "?"), f"청구서 폴더 이름 '{item.code}_'" if item.code else "",
                         "" if item.code else "비목을 모름 — 청구서 폴더 이름을 'NN_' 으로 시작하게"))
    other = conference_other(item, members or [])
    div = "90" if other else item.req_div
    div_name = f"(90) {card.REQ_DIV_NAMES.get('90', '기타')}" if other else item.req_div_name
    entries.append(Entry("청구구분", div_name or "?", other or item.req_div_from, "" if div else "청구구분을 모름"))
    if other:
        result.review.append(other + " — 학회참가로 넣을 것이면 참가확인서 · 명단 파일 이름에 참여인력 이름(예: '이름_참가확인서')을 넣고 [다시 읽기]")
    lines.append(f"결제 건: 사용일 {item.used:%Y-%m-%d} · {item.amount:,}원" if item.used and item.amount is not None
                 else "결제 건: " + " · ".join(item.blocking()))
    lines.append(f"비목 {CATEGORY_CODES.get(item.code, '?')} → 청구구분 {div_name or '?'}")
    if div == "90":
        lines.append(f"청구내역: {item.summary}")
        entries.append(Entry("청구내역", item.summary, "건명"))
    elif item.req_div == "17":
        values, people, missing = meeting_plan(item, members or [])
        entries.extend(_meeting_entries(item, values, people, need_heads(item.amount or 0, DEFAULT_LIMIT), listed=bool(members)))
        for key, full, put in cut_fields(item, values):
            result.review.append(limit_note(key, full, put))
        lines.append(f"회의록등록: {values['CFRC_ST_DTM'] or '?'}~{values['CFRC_END_DTM'] or '?'}"
                     + (" (끝 시각은 회의록에 없어 시작 + 1시간)" if item.meeting and item.meeting.end_guessed else "")
                     + f" · 장소 {values['CFRC_PLCE'] or '?'} · 목적 {values['CFRC_PURS'][:30] or '?'}")
        for kind in ("part", "internal", "external"):
            who = [p.label() for p in people if p.kind == kind]
            if who:
                lines.append(f"  {part_mod.Attendee('', kind=kind).kind_name}: " + ", ".join(who)
                             + {"external": " — 앱이 성명 · 소속을 넣음(참여인력 · 내부참석자 다음에)",
                                  "part": " — 먼저 넣음, 앱이 [행 추가] 창에서 고름(같은 이름이 여럿이면 직번으로)",
                                  "internal": " — 학번 · 사번으로만 찾고 못 찾거나 이름이 다르면 외부참석자(소속 = 학번)로, 검토필요"}[kind])
        if item.snack:
            lines.append(f"다과비({item.snack_from}) — 회의록등록 창에서 식비청구 '아니오' · 회의비(다과)(B) "
                         + (f"{item.amount:,}원" if item.amount else "결제 금액"))
        need = need_heads(item.amount or 0, DEFAULT_LIMIT)
        if need > len(people):
            short = need - len(people)
            lines.append(f"  1인 {DEFAULT_LIMIT:,}원 한도로 {need}명 이상 필요 — 회의록 {len(people)}명, {short}명은 참여인력에서 임의로 넣고 저장(확인 필요)")
            result.review.append(f"회의록 참석자 {len(people)}명 — 1인 {DEFAULT_LIMIT:,}원 한도로 {need}명이 필요해 {short}명을 참여인력에서 임의로 넣음")
            if "참석자 이름" in missing:
                missing.remove("참석자 이름")
        lines.append(f"청구내역: ERP 가 회의록에서 채운 글 앞에 {item.line_code or '?'}_")
        entries.append(Entry("청구내역", f"{item.line_code or '?'}_ + ERP 가 회의록에서 채운 글", "공문의 비목" if item.notice_code else "청구서의 비목"))
        if missing:
            result.review.append("회의록에서 못 읽음: " + " · ".join(missing))
    elif item.req_div == "85":
        lines.append("소모성물품: [등록] 창 · 물품검수 정보는 사람이 넣음 (창 미실측)")
        lines.append(f"청구내역: ERP 가 채운 글 앞에 {item.line_code or '?'}_")
        entries.append(Entry("물품 · 검수", "[등록] 창의 물품 내역 · 물품검수 정보", "사람이 넣음(창 미실측)", "노란 띠가 뜨면 직접 넣고 [계속]"))
        entries.append(Entry("청구내역", f"{item.line_code or '?'}_ + ERP 가 채운 '물품명:…'", "청구서의 비목"))
    elif item.req_div == "97":
        conf_entries = _conference_entries(item, members or [])
        entries.extend(conf_entries)
        for e in conf_entries[:4]:
            lines.append(f"{e.label}: {e.value}")
        lines.append("학회참가: 앱이 증빙 [등록] 창을 작성 — 학회를 찾아 고르고(없으면 등록) 참여기간 · 참여자(참여인력만)를 넣어 [저장]")
        lines.append(f"청구내역: 증빙이 채운 글 앞에 {item.line_code or '?'}_ — 증빙이 없으면 {item.summary}")
        entries.append(Entry("청구내역", f"{item.line_code or '?'}_ + 증빙이 채운 글 (증빙이 없으면 '{item.summary}')", "청구서의 비목"))
    elif item.req_div:
        lines.append(f"{item.req_div_name}: 앱이 청구구분을 고르고, 증빙 창이 뜨면 사람이 작성 (창 미실측)")
        lines.append(f"청구내역: 증빙이 채운 글 앞에 {item.line_code or '?'}_ — 증빙이 없으면 {item.summary}")
        entries.append(Entry("증빙", f"{item.req_div_name} 증빙 창", "사람이 작성(창 미실측)", "증빙 창이 뜨면 직접 작성하고 [계속]"))
        entries.append(Entry("청구내역", f"{item.line_code or '?'}_ + 증빙이 채운 글 (증빙이 없으면 '{item.summary}')", "청구서의 비목"))
    files = attachments(item)
    lines.append(f"첨부 {len(files)}개: " + (" · ".join(os.path.basename(f) for f in files) or "없음"))
    entries.append(Entry("첨부", f"{len(files)}개: " + (" · ".join(os.path.basename(f) for f in files) or "없음"),
                         "결제 건 폴더의 PDF · 그림(공문 먼저, '기타' 폴더 빼고)"))
    result.review += item.blocking() + item.notes
    return result


# ── 화면 찾기 ────────────────────────────────────────────────────────────
def _matches(frame) -> bool:
    try:
        return frame.evaluate(PROBE_JS) is True
    except Exception:  # noqa: BLE001 — 로딩 중
        return False


def find_card_form(context):
    """열린 창에서 카드청구 작성 프레임. 여럿이면 화면에 보이는 것. (창, 프레임) 또는 (None, None)."""
    found = [(page, frame) for page in context.pages for frame in page.frames if _matches(frame)]
    for page, frame in found:
        try:
            if frame.evaluate(FRAME_VISIBLE_JS) is True:
                return page, frame
        except Exception:  # noqa: BLE001
            continue
    return found[0] if found else (None, None)


def wait_for_card_form(context, wait: Callable[[float], None], tries: int = 12):
    for attempt in range(max(1, tries)):
        page, frame = find_card_form(context)
        if frame is not None:
            return page, frame
        if attempt + 1 < tries:
            wait(0.5)
    return None, None


# ── 작은 도구 ────────────────────────────────────────────────────────────
def _state(frame, ids) -> dict:
    state = read_state(frame, list(ids))
    return {k: (state.get(k) or {}).get("value", "") if isinstance(state.get(k), dict) else "" for k in ids}


def _text_of(frame, element_id: str) -> str:
    """고르기 칸이면 고른 보기의 글자, 글 칸이면 값."""
    item = read_state(frame, [element_id]).get(element_id) or {}
    return str(item.get("text") if item.get("tag") == "select" else item.get("value", "")).strip()


def _set(frame, kind: str, element_id: str, value: str) -> dict:
    try:
        return frame.evaluate(SET_SELECT_JS if kind == "select" else SET_TEXT_JS, [element_id, value])
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}


def _click(where, element_id: str) -> dict:
    assert element_id in ALLOWED_CLICK_IDS
    try:
        return where.evaluate(CLICK_ID_JS, element_id)
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}


def _link(frame, element_id: str) -> str:
    try:
        return str(frame.evaluate(LINK_TEXT_JS, element_id) or "")
    except Exception:  # noqa: BLE001
        return ""


def _squash(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _day(value: str) -> dt.date | None:
    digits = re.sub(r"\D", "", str(value or ""))
    try:
        return dt.date(int(digits[:4]), int(digits[4:6]), int(digits[6:8])) if len(digits) >= 8 else None
    except ValueError:
        return None


def _ask_until(check: Callable[[], tuple[bool, str]], ask: Ask, message_for: Callable[[str], str],
               wait: Callable[[float], None]) -> tuple[bool, str]:
    ok, why = check()
    asks = 0
    while not ok and asks < MAX_ASKS:
        asks += 1
        if not ask(message_for(why)):
            return False, why + " — 멈춤"
        wait(0.5)
        ok, why = check()
    return ok, why


@contextmanager
def _collect(where, messages: list[str], log: Callable[[str], None], decide: Callable[[str], bool] | None = None):
    """앱이 창을 다루는 동안의 ERP 알림 · 확인 창 — 글을 모으고 [확인]. 사람을 기다리기 전에 떼야 사람에게 창이 보인다(7절 10번).
    decide(글) 이 False 면 그 확인 창은 '취소'(출장중 확인 — TRIP_RE)."""
    def on_dialog(dialog) -> None:
        text = dialog.message.strip()
        messages.append(text)
        accept = decide(text) if decide is not None else True
        log("ERP 알림(회의록등록 창): %s%s" % (text[:200], "" if accept else " → 앱이 '취소'"))
        try:
            if accept:
                dialog.accept()
            else:
                dialog.dismiss()
        except Exception:  # noqa: BLE001
            pass
    try:
        where.on("dialog", on_dialog)
    except Exception:  # noqa: BLE001 — 닫힌 창
        yield
        return
    try:
        yield
    finally:
        try:
            where.remove_listener("dialog", on_dialog)
        except Exception:  # noqa: BLE001
            pass


# ── 미청구 카드내역 ────────────────────────────────────────────────────────
def _signature(frame) -> str:
    try:
        return str(frame.evaluate(GRID_SIGNATURE_JS))
    except Exception:  # noqa: BLE001
        return "?"


def search(frame, start: dt.date | None, end: dt.date | None, log, wait) -> tuple[bool, str]:
    """[조회] — 결제예정월(기간)(기본 조건)을 결제 기간 첫 달 ~ 끝 달의 다음 달로 넓힌다. 사용일 9일 ~ 다음 달 8일의 결제는 대개 끝 달에
    빠져나가지만(실측: 10-12 사용 → 11-23 결제) 앞뒤 달을 더 봐도 고르는 규칙(사용일 · 금액)이 같아 해가 없다.
    조회 조건이 다른 것으로 바뀌어 있으면 화면에 있는 조건 그대로 조회한다."""
    if end:
        first = dt.date((start or end).year, (start or end).month, 1)
        after = dt.date(end.year + (end.month == 12), end.month % 12 + 1, 1)
        choice = _text_of(frame, "CARD_DATE")
        if choice.replace(" ", "") == "결제예정월(기간)":
            for element_id, value in (("START_YM", f"{first:%Y-%m}"), ("END_YM", f"{after:%Y-%m}")):
                done = _set(frame, "text", element_id, value)
                if not done.get("ok"):
                    log("조회 조건 %s 을 %s 로 두지 못함 — %s" % (element_id, value, done.get("why", "")))
        else:
            log("조회 조건이 '%s' 라 그대로 조회합니다" % (choice or "?"))
    before = _signature(frame)
    clicked = _click(frame, LIST_BUTTON_ID)
    if not clicked.get("ok"):
        return False, "[조회] 를 누르지 못함: " + str(clicked.get("why", ""))
    wait_until(lambda: _signature(frame) not in (before, "?"), wait, tries=16, step=0.5)
    wait(0.5)
    return True, ""


def read_payments(frame, wait, max_scrolls: int = 40) -> list[card.Payment]:
    """그리드의 결제 건 전부 — 가상 스크롤이면 위에서 끝까지 내리며 줄 번호(r)로 모은다. Payment.index = 줄 번호."""
    seen: dict[str, dict] = {}

    def grab() -> None:
        try:
            listing = frame.evaluate(ROWS_JS)
        except Exception:  # noqa: BLE001
            return
        if listing.get("kind") != "grid":
            return
        for row in listing.get("rows") or []:
            key = str(row.get("r") if row.get("r") not in (None, "") else f"t{row.get('text', '')}")
            cells = row.get("cells") or {}
            if "k_USED_DATE" in cells or "k_USED_COST" in cells:
                seen.setdefault(key, cells)

    info = _scroll(frame, "top", wait)
    grab()
    last = -1
    for _ in range(max_scrolls):
        if not info or info["top"] + info["h"] >= info["sh"] - 5 or info["top"] == last:
            break
        last = info["top"]
        info = _scroll(frame, "next", wait)
        grab()
    _scroll(frame, "top", wait)
    out = []
    for position, (key, cells) in enumerate(seen.items()):
        payment = card.payment_from_cells(int(key) if key.isdigit() else -1 - position, cells)
        out.append(payment)
    return out


def _scroll(frame, how, wait) -> dict | None:
    try:
        info = frame.evaluate(SCROLL_JS, how)
    except Exception:  # noqa: BLE001
        return None
    if not info or not info.get("ok"):
        return None
    if how != "info":
        wait(0.2)
    return info


def pick_row(frame, key: int, wait) -> tuple[bool, str]:
    """줄 번호 key 의 라디오를 누른다 — 화면에 안 그려졌으면 위에서부터 내리며 찾는다."""
    info = _scroll(frame, "top", wait)
    for _ in range(40):
        try:
            done = frame.evaluate(PICK_R_JS, key)
        except Exception as error:  # noqa: BLE001
            done = {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}
        if done.get("ok") or done.get("why") != "그 줄이 화면에 없음":
            return bool(done.get("ok")), str(done.get("why", ""))
        if not info or info["top"] + info["h"] >= info["sh"] - 5:
            break
        top = info["top"]
        info = _scroll(frame, "next", wait)
        if not info or info["top"] == top:
            break
    return False, "고를 줄을 목록에서 찾지 못함"


# ── 넣기 ─────────────────────────────────────────────────────────────────
SELECTED_IDS = ("EXP_DT", "BUY_WHERE", "REQ_AMT", "LNK_CARD_NO", "LNK_REQ_SEQ_NO", "SLIP_DT")


def _selected(frame) -> dict:
    return _state(frame, SELECTED_IDS)


def _is_selected(state: dict) -> bool:
    return bool(state.get("EXP_DT") and state.get("REQ_AMT") and (state.get("LNK_REQ_SEQ_NO") or state.get("BUY_WHERE")))


def _selection_matches(item: card.CardItem, state: dict, by_approval: bool = False, any_day: bool = False) -> tuple[bool, str]:
    """고른 결제 건이 폴더와 맞는지. 승인번호로 고른 줄이면(by_approval) 금액이 달라도 그 줄이 맞다 — 금액은 확인할 것으로 남긴다.
    any_day 면 사용일이 달라도 된다(앞뒤 며칠 안의 같은 금액 줄로 고른 것 — card.pick)."""
    used = _day(state.get("EXP_DT", ""))
    amount = parse_amount(state.get("REQ_AMT"))
    bad = []
    if item.used and used and used != item.used and not any_day:
        bad.append(f"사용일이 폴더({item.used:%m-%d})와 다름({used:%m-%d})")
    if item.amount is not None and amount is not None and amount != item.amount and not by_approval:
        bad.append(f"청구액이 폴더({item.amount:,}원)와 다름({amount:,}원)")
    if not _is_selected(state):
        bad.append("결제 건이 골라지지 않음")
    return (not bad), " · ".join(bad)


def sheet_owner(frame, sheet: card.CardSheet, summary: str) -> tuple[bool, str]:
    """카드청구 화면이 새 청구서이거나 이 청구서(결의번호 · 대표적요)인지."""
    s = _state(frame, ["REQ_CNT", "APPR_DIV_CD", "APPL_CONT"])
    if not s["REQ_CNT"] and s["APPR_DIV_CD"] != "40":
        return True, "새 카드청구서"
    if sheet.req_cnt and s["REQ_CNT"] == sheet.req_cnt:
        return True, f"이 청구서(결의번호 {s['REQ_CNT']})에 이어서"
    if s["APPL_CONT"] and _squash(s["APPL_CONT"]) == _squash(summary):
        return True, f"대표적요가 같은 청구서(결의번호 {s['REQ_CNT'] or '?'})에 이어서"
    return False, f"카드청구 화면이 이미 저장된 다른 청구서입니다(결의번호 {s['REQ_CNT'] or '?'} · 대표적요 '{s['APPL_CONT'] or '없음'}')"


def run(page, frame, job: card.CardJob, sheet: card.CardSheet, log: Callable[[str], None], ask: Ask,
        wait: Callable[[float], None] = time.sleep, messages: list[str] | None = None,
        should_stop: Callable[[], bool] = lambda: False, on_item: Callable[[int, str, str], None] | None = None,
        dry_run: bool = True, members: list[part_mod.Member] | None = None, test_mode: bool = False,
        find_frame: Callable[[], tuple] | None = None, watch: Callable[[str], None] | None = None) -> CardReport:
    """청구서 하나(sheet)의 결제 건을 차례로 넣는다. find_frame() 은 사람이 새 화면을 띄운 뒤 카드청구 프레임을 다시 찾는다.
    watch(이름) 은 미실측 증빙 창을 사람에게 넘기는 동안 앱이 그 창들의 화면 구조를 저절로 남기게 한다(session.watch_screens — 끝나면 watch(''))."""
    live = messages if messages is not None else []
    members = members or []
    summary = main_summary(sheet, test_mode)
    items = sheet.items
    left = sum(1 for item in items if item.status != "saved")
    log("카드청구 %s — %s · 결제 %d건" % ("미리 보기" if dry_run else "시작", summary, len(items))
        + (f" (남은 {left}건)" if left != len(items) and not test_mode else ""))
    if dry_run:
        report = CardReport(dry_run=True, summary=summary, req_cnt=sheet.req_cnt)
        report.results = [plan_item(item, i, members) for i, item in enumerate(items) if item.status != "saved"]
        return report
    if not test_mode:
        return _run(page, frame, job, sheet, summary, log, ask, wait, live, should_stop, on_item, members, find_frame, watch)
    # 시험 — 진짜 결의번호 · 저장 표시와 섞지 않는다(시험 청구서는 담당자가 ERP 에서 지운다. 지우기 전까지 그 결제 건은 미청구 목록에서 빠진다)
    real_req, real_status = sheet.req_cnt, [i.status for i in items]
    sheet.req_cnt = sheet.test_req_cnt
    for item in items:
        item.status = ""
    try:
        return _run(page, frame, job, sheet, summary, log, ask, wait, live, should_stop, on_item, members, find_frame, watch)
    finally:
        sheet.test_req_cnt, sheet.req_cnt = sheet.req_cnt, real_req
        for item, status in zip(items, real_status):
            item.status = status


def _run(page, frame, job, sheet, summary, log, ask, wait, live, should_stop, on_item, members, find_frame, watch=None) -> CardReport:
    report = CardReport(dry_run=False, summary=summary, req_cnt=sheet.req_cnt)
    items = sheet.items
    notify = on_item or (lambda _i, _s, _d: None)

    # 청구서 하나에 한 비목 — 다른 청구서가 떠 있으면 사람이 새 카드청구 화면을 띄운다(#P11 은 앱이 누르지 않는다)
    def owner() -> tuple[bool, str]:
        nonlocal page, frame
        if find_frame is not None:
            found_page, found = find_frame()
            if found is not None:
                page, frame = found_page, found
        ok, why = sheet_owner(frame, sheet, summary)
        if not ok:
            return False, why + ". 결의서내역에서 [카드청구] 를 눌러 새 카드청구 화면을 띄운 뒤"
        try:
            shown = frame.evaluate(FRAME_VISIBLE_JS) is not False
        except Exception:  # noqa: BLE001
            shown = True
        # 결의서내역을 읽느라(18절) 목록 탭이 앞으로 오면 카드 화면이 숨는다 — 숨은 그리드는 줄이 그려지지 않아 결제 건을 못 고른다
        return (True, why) if shown else (False, "카드청구 화면이 다른 탭 뒤에 있습니다. 위쪽 '청구서(카드)' 탭을 눌러 앞으로 가져온 뒤")

    ok, why = _ask_until(owner, ask, lambda w: f"{w} [계속].", wait)
    if not ok:
        report.blocked, report.stopped = why, True
        return report
    log("카드청구 — " + why)

    # 앞에서 멈춘 회의록등록 창이 남아 있으면 닫는다 — 이어 넣을 때 바뀐 파일 · 고친 값으로 새로 연다(사람이 그 창에서 고친 것은 버린다)
    left_popup = find_popup(page.context, MINUTES_PROBE_JS) if page is not None else None
    if left_popup is not None:
        log("앞에서 멈춘 회의록등록 창이 남아 있어 닫습니다 — 그 결제 건은 새로 엽니다")
        close_stale(left_popup, lambda _m: None)
    ok, why = search(frame, job.start, job.end, log, wait)
    if not ok:
        report.blocked, report.stopped = why, True
        return report
    payments = read_payments(frame, wait)
    log("미청구 카드내역 %d건" % len(payments))
    pending = [i for i, item in enumerate(items) if item.status != "saved"]
    plan = dict(zip(pending, card.assign([items[i] for i in pending], payments)))
    for i in pending:
        key, why = plan[i]
        log("  %d. %s → %s" % (i + 1, items[i].name, ("줄 %s (%s)" % (key, why)) if key is not None else why))

    # 노란 띠에 [이 건 넘기기](담당자 2026-12-16 — claims/skip.py) — 그 결제 건의 첨부 · 증빙이 작성 화면에 아직 없을 때만
    item_ask = skip.offering(ask, lambda: _clean_line(frame))
    for i in pending:
        if should_stop():
            report.stopped = True
            break
        item = items[i]
        result = ItemResult(index=i, name=item.name)
        notify(i, "running", "")
        live.clear()
        try:
            ok, note = _run_item(page, frame, job, sheet, item, i, plan[i], summary, log, item_ask, wait, live, result, members, watch)
        except skip.SkipItem:
            ok, note = _after_skip(page, frame, item, log)
            result.lines.append(note)
        except Exception as error:  # noqa: BLE001 — 한 건에서 터져도 어디까지 됐는지는 알려 준다
            log("카드청구 오류(%s)\n%s" % (item.name, traceback.format_exc()))
            ok, note = False, "오류: " + (str(error).splitlines()[0][:100] if str(error) else type(error).__name__)
        report.messages.extend(live)
        live.clear()
        if result.part_list:
            report.part_list = result.part_list
        result.note = note
        if ok == "skipped":
            result.status = "skipped"
        else:
            result.status = "saved" if ok else "stopped"
        if result.status == "saved":
            item.status = "saved"
            report.req_cnt = sheet.req_cnt
        elif result.status == "stopped":
            item.status = "stopped"             # 이어 넣을 때 이 결제 건 폴더만 다시 읽는다(card.reread_item — 화면이 본다). 기록에는 남기지 않는다
        report.results.append(result)
        notify(i, "review" if result.status == "saved" and result.review else result.status, note)
        if result.status == "stopped":
            report.stopped = True
            log("카드청구 멈춤 — %d. %s: %s" % (i + 1, item.name, note))
            break
    if report.saved:
        # 마지막으로 저장한 건의 [저장] 바로 뒤 값으로 본다 — 앱이 다시 넣은 뒤 칸을 읽으면 늘 같아 이 알림이 결코 뜨지 않았다(2026-11-16 검수)
        last = next((r for r in reversed(report.results) if r.status == "saved"), None)
        appl = last.appl_saved if last is not None and last.appl_saved is not None else ""
        if last is None or last.appl_saved is None:
            try:
                appl = _state(frame, ["APPL_CONT"])["APPL_CONT"]
            except Exception:  # noqa: BLE001
                appl = ""
        report.appl_ok = _squash(appl) == _squash(summary)
        if not report.appl_ok:
            # 대표적요는 줄을 [저장] 할 때 함께 저장되는 것으로 보인다(미실측) — 마지막 줄 뒤에 넣은 값은 저장되지 않았을 수 있다
            report.notes.append(f"대표적요 '{summary}' 가 저장됐는지 ERP 의 대표적요 칸에서 확인하세요 (지금 칸: '{appl or '빔'}')")
    log("카드청구 끝 — 임시저장 %d건%s" % (report.saved, " (멈춤)" if report.stopped else ""))
    for line in report.review_items():
        log("  신청 전 확인: " + line)
    return report


def _clean_line(frame) -> bool:
    """작성 화면에 [저장] 하지 않은 그 결제 건의 첨부 · 붙은 증빙이 없나 — 있으면 넘기지 않는다(다음 결제 건의 [저장] 에 함께 저장된다)."""
    return attach.file_count(frame) == 0 and not _link(frame, "REQ_DIV_LNK")


SKIP_POPUPS = (("MINUTES", "회의록등록 창"), ("PART", "참여인력선택 창"), ("MULTI", "인적정보조회 창"), ("PART29", "참여인력선택 창"),
               ("CONF_SEARCH", "학술행사조회 창"), ("CONF_ENTRY", "학술행사참가 창"), ("ATTACH", "파일등록 창"))


def _after_skip(page, frame, item: card.CardItem, log) -> tuple[object, str]:
    """[이 건 넘기기] 뒤 — 그 결제 건에서 앱이 연 창을 닫고(창 닫기 — ERP 단추가 아니다) 작성 화면에 그 건의 첨부 · 증빙이 없으면 넘긴다.
    띠가 떠 있는 동안 사람이 첨부 · 증빙을 넣었으면 넘기지 않고 멈춘다(다음 결제 건과 섞이지 않게)."""
    probes = {"MINUTES": MINUTES_PROBE_JS, "PART": attendees.PART_PROBE_JS, "MULTI": attendees.MULTI_PROBE_JS,
              "PART29": conference.PART29_PROBE_JS, "CONF_SEARCH": conference.SEARCH_PROBE_JS, "CONF_ENTRY": conference.ENTRY_PROBE_JS,
              "ATTACH": attach.POPUP_PROBE_JS}
    if page is not None:
        for key, what in SKIP_POPUPS:
            for _round in range(3):                 # 같은 종류의 창이 둘 남았을 수도 있다
                popup = find_popup(page.context, probes[key])
                if popup is None:
                    break
                close_stale(popup, lambda _m: None, what)
    try:
        clean = _clean_line(frame)
    except Exception:  # noqa: BLE001 — 화면을 못 읽으면 넘기지 않는다
        clean = False
    if not clean:
        log(f"[이 건 넘기기] — {item.name}: 작성 화면에 이 건의 첨부(또는 증빙)가 이미 들어가 있어 넘기지 않고 멈춥니다")
        return False, ("넘기려 했지만 작성 화면에 이 건의 첨부(또는 증빙)가 이미 들어가 있어 멈춤 — 이 건을 마저 넣고 [저장] 하거나 "
                       "그 첨부 · 증빙을 지운 뒤 다시 누르세요")
    item.status = "skipped"                 # 다음에 누르면 이 결제 건 폴더만 다시 읽고(화면) 남은 건과 함께 넣는다. 기록하지 않는다
    log(f"[이 건 넘기기] — {item.name}: 넘기고 다음 결제 건부터 넣습니다")
    return "skipped", skip.SKIPPED_NOTE


def _settle_choice(frame, item: card.CardItem, key, why: str, ask: Ask, wait, result: ItemResult,
                   log: Callable[[str], None]) -> tuple[bool, str]:
    """고른 결제 건을 정한다 — 앱이 고른 줄(key)이 폴더와 안 맞으면 한 번 묻고, 사람이 고른 줄은 그대로 믿고 그 결제 금액으로 넣는다."""
    if key is not None:
        loose = "다름(확인)" in why           # 승인번호 · 가맹점으로 고른 줄 — 금액이 달라도 그 줄이 맞다(확인할 것으로 남김)
        any_day = loose and "사용일이 폴더(" in why   # 앞뒤 며칠 안의 같은 금액 줄 — 사용일이 달라도 그 줄
        ok, bad = _selection_matches(item, _selected(frame), loose, any_day)
        if not ok:
            if not ask(f"{item.name}: 앱이 고른 줄이 폴더와 맞지 않습니다 — {bad}. 미청구 카드내역에서 맞는 줄의 라디오를 고른 뒤 [계속] — "
                       "고르신 줄의 결제 금액으로 넣습니다."):
                return False, bad + " — 멈춤"
            key = None                       # 이제 사람이 고른 줄
    differ = ""
    if key is None:
        # 사람이 직접 고른 줄은 그대로 믿는다 — 폴더 금액 · 사용일과 달라도 다시 묻지 않는다(2026-12-14 실제: 담당자가 맞는 줄을 골랐는데
        # 폴더에서 잘못 읽은 금액 30,000원과 다르다고 [계속] 마다 다시 물어 멈췄다 — "미청구내역 고르고 다시하는데 왜 못알아들어")
        ok, why = _ask_until(lambda: (_is_selected(_selected(frame)), "결제 건이 골라지지 않음"), ask,
                             lambda w: f"{item.name}: 미청구 카드내역에서 줄의 라디오가 골라지지 않았습니다 — 맞는 줄을 고른 뒤 [계속].", wait)
        if not ok:
            return False, why
        _same, differ = _selection_matches(item, _selected(frame))
    chosen = _selected(frame)
    paid = parse_amount(chosen.get("REQ_AMT"))
    if paid is not None and item.amount is not None and paid != item.amount:
        shown = f"{chosen.get('EXP_DT') or '?'} · {chosen.get('BUY_WHERE') or '?'} · {paid:,}원"
        how = "직접 고르신" if key is None else "고른"
        result.review.append(f"{how} 결제 건({shown})의 금액이 폴더에서 읽은 금액 {item.amount:,}원"
                             + (f"({item.amount_from})" if item.amount_from else "")
                             + f"과 다릅니다 — 결제 금액 {paid:,}원으로 넣었습니다. 일부만 청구할 것이면 작성 화면의 청구액을 고치세요")
        log(f"결제 금액 {paid:,}원으로 넣습니다 — 폴더에서 읽은 금액 {item.amount:,}원과 다름")
        item.amount, item.amount_from = paid, "ERP 결제 건"
    elif paid is not None and item.amount is None:
        # 폴더에서 금액을 못 읽은 건 — 고른 결제 건의 금액으로(다과비 · 1인 한도 셈도 이 값으로). 공문의 계획 금액은 쓰지 않는다(2026-12-15)
        result.review.append(f"영수증 · 회의록 · 결과보고에서 금액을 못 읽어 {'직접 고르신' if key is None else '고른'} 결제 건의 금액 {paid:,}원으로 "
                             "넣었습니다 — 맞는 결제 건인지 확인하세요")
        log(f"결제 금액 {paid:,}원으로 넣습니다 — 폴더에서 금액을 못 읽음")
        item.amount, item.amount_from = paid, "ERP 결제 건"
    day_note = next((part for part in differ.split(" · ") if part.startswith("사용일")), "")
    if key is None and day_note:
        result.review.append(f"직접 고르신 결제 건의 {day_note} — 맞는 결제 건인지 확인하세요")
    elif key is not None and "다름(확인)" in why:
        # 앱이 짐작으로 고른 줄(가맹점 · 앞뒤 날의 같은 금액 · 결과보고 금액 안) — 왜 그 줄인지 신청 전 확인으로
        result.review.append(f"앱이 짐작으로 고른 결제 건입니다({why.replace('(확인)', '')}) — 맞는 결제 건인지 확인하세요")
    result.lines.append(f"결제 건: {chosen.get('EXP_DT')} · {chosen.get('BUY_WHERE')} · {chosen.get('REQ_AMT')}원")
    return True, ""


def _run_item(page, frame, job, sheet, item: card.CardItem, index: int, planned: tuple, summary: str, log, ask: Ask, wait,
              messages: list[str], result: ItemResult, members, watch=None) -> tuple[object, str]:
    log("── %d. %s (사용일 %s · %s원 · %s)" % (index + 1, item.name, f"{item.used:%m-%d}" if item.used else "?",
                                          f"{item.amount:,}" if item.amount is not None else "?", item.req_div_name))
    if item.blocking():
        return False, "폴더에서 " + " · ".join(item.blocking()) + " — 폴더 이름이나 파일을 고친 뒤 [다시 읽기]"
    if item.amount is None or item.amount_from in card.PLAN_SOURCES:
        # 결제 금액을 영수증 · 회의록 · 결과보고에서 못 읽은 까닭을 기록으로 보게 — AI 가 읽었는지 · 무엇을 찾았는지(값 없이).
        # 공문 · 계획(안)의 금액은 쓰지 않는다(담당자 2026-12-15) — 있으면 있다고만
        log("%s — AI 읽기: %s%s%s" % (
            "금액을 모름" if item.amount is None else f"금액은 {item.amount_from}의 합계",
            item.ai_found or ("읽었지만 결과 없음" if item.ai_read else "읽지 않음"),
            " · 영수증일 수 있는 그림 %d곳" % len(item.picture_pages) if item.picture_pages else " · 그림이 든 쪽 못 찾음",
            " · 공문 계획 금액은 쓰지 않음" if item.plan_amount else ""))

    # 1. 결제 건 — 맞는 줄이 하나면 앱이, 아니면 사람이 라디오를 누른다
    key, why = planned
    payments = read_payments(frame, wait)
    if not payments:
        # 저장 뒤 화면이 다시 열리면 목록이 비어 있을 수 있다 — 다시 [조회]
        searched, _w = search(frame, job.start, job.end, log, wait)
        payments = read_payments(frame, wait) if searched else []
    # 넣을 때 다시 고른다(저장한 줄이 빠지며 줄 번호가 바뀐다). 계획 때처럼 같은 청구서의 다른 결제 건이 승인번호로 정해 둔 줄은 빼고 고른다 —
    # 같은 날 · 같은 금액 둘 중 하나가 승인번호로 정해진 경우 다른 하나는 계획에서는 정해졌는데 넣을 때 다시 사람에게 물었다(2026-11-16 검수)
    others = {card._approval_key(o.approval) for o in sheet.items if o is not item and o.approval}
    taken = {p.index for p in payments if card._approval_key(p.approval) and card._approval_key(p.approval) in others}
    again, again_why = card.pick(item, payments, taken, guess=False)
    if again is None:
        # 짐작(가맹점)은 같은 청구서의 다른 결제 건이 금액으로 맞는 줄을 뺀 뒤에 — assign 과 같게(2026-12-15)
        for other in sheet.items:
            if other is not item and other.status != "saved":
                found, _w = card.pick(other, payments, taken, guess=False)
                if found is not None:
                    taken.add(found)
        again, again_why = card.pick(item, payments, taken)
    if key is not None and again is not None:
        key, why = again, again_why
    elif key is not None:
        key, why = None, again_why
    if key is not None:
        done, pick_why = pick_row(frame, key, wait)
        if not done:
            key, why = None, pick_why
    if key is not None:
        wait_until(lambda: _is_selected(_selected(frame)), wait, tries=16, step=0.5)
        log("결제 건 고름: 줄 %s (%s)" % (key, why))
    else:
        log("결제 건을 앱이 고르지 않음: " + why)
        if "목록에 없음" in why:
            if not ask(f"{item.name}: {why}. 이미 청구한 건이면 [계속] 을 누르면 이 건을 건너뜁니다. 아니면 조회 조건(기간)을 바꿔 [조회] 하고 "
                       "맞는 줄의 라디오를 직접 고른 뒤 [계속]."):
                return False, why + " — 멈춤"
            if not _is_selected(_selected(frame)):
                result.lines.append("건너뜀 — 미청구 카드내역에 없음")
                return "skipped", "미청구 카드내역에 없어 건너뜀(이미 청구했을 수 있음)"
        else:
            # 금액 · 사용일을 모르는 건도 있다 — 전에는 금액이 없으면 이 글을 만들다 오류로 멈췄다(2026-11-16 검수)
            when = f"사용일 {item.used:%m-%d}" if item.used else "사용일"
            much = f"{item.amount:,}원" if item.amount is not None else "금액을 모르는"
            # 영수증이 그림이라 금액을 못 읽었으면 어디를 보면 되는지 — 그 쪽의 영수증과 같은 줄을 고르면 된다
            where = (f" 영수증은 {', '.join(item.picture_pages)} 의 그림일 수 있습니다(앱이 금액을 못 읽음)."
                     if item.picture_pages and (item.amount is None or item.amount_from in card.PLAN_SOURCES) else "")
            if not ask(f"{item.name}: 결제 건을 앱이 고르지 못했습니다 — {why}.{where} 미청구 카드내역에서 맞는 줄({when} · {much} 이 아니어도 됩니다)의 "
                       "라디오를 직접 고른 뒤 [계속] — 고르신 줄의 결제 금액으로 넣습니다."):
                return False, why + " — 멈춤"
    ok, why = _settle_choice(frame, item, key, why, ask, wait, result, log)
    if not ok:
        return False, why

    # 2. 비목 → 청구구분(비목을 먼저 골라야 청구구분이 살아난다).
    # (97) 학회참가인데 폴더의 지원명단 · 참가명단 … 에 참여인력이 없으면 (90) 기타로(담당자 2026-12-16 — conference_other)
    other = conference_other(item, members or [])
    if other:
        item.req_div, item.req_div_from = "90", other
        log("청구구분을 (90) 기타로 — " + other)
        result.review.append(other + " — 학회참가로 넣을 것이었으면 ERP 에서 청구구분 · 증빙을 고치세요")
    category = CATEGORY_CODES.get(sheet.code, "")
    done = _set(frame, "select", "PAY_EXP_CD", category)
    if not done.get("ok"):
        return False, f"비목 '{category}' 을 고르지 못함: {done.get('why', '')}"
    wait_until(lambda: frame.evaluate(REQ_DIV_JS).get("enabled"), wait, tries=12, step=0.5)
    done = frame.evaluate(REQ_DIV_CLICK_JS, item.req_div)
    if not done.get("ok"):
        if not ask(f"{item.name}: 청구구분 ({item.req_div})를 앱이 고르지 못했습니다 — {done.get('why', '')}. 직접 고른 뒤 [계속]."):
            return False, "청구구분을 고르지 못함 — 멈춤"
    wait(0.5)
    log("비목 %s · 청구구분 %s" % (category, item.req_div_name))

    # 3. 청구구분마다 증빙 · 청구내역
    needs_evidence = item.req_div in ("17", "85")
    if item.req_div == "17":
        ok, why = _minutes(page, frame, item, log, ask, wait, messages, result, members, goers=conference_goers(job, members))
        if not ok:
            return False, why
    elif item.req_div == "85":
        with _watching(watch, f"카드청구 (85) 소모성물품 [등록] 창 — {item.name}"):
            ok, why = _goods_by_person(frame, item, ask, wait)
        if not ok:
            return False, why
    elif item.req_div == "97":
        with _watching(watch, f"카드청구 (97) 학회참가 증빙 창 — {item.name}"):
            ok, why, needs_evidence, by_person = _conference(page, frame, item, log, ask, wait, messages, result, members)
        if not ok:
            return False, why
        if needs_evidence and by_person:
            result.review.append("학회참가 증빙(학회 · 참여자)의 일부를 사람이 작성함 — 신청 전에 학회 · 참여자(참여인력만)를 확인")
    elif item.req_div != "90":
        with _watching(watch, f"카드청구 {item.req_div_name} 증빙 창 — {item.name}"):
            ok, why, needs_evidence = _evidence_by_person(frame, item, ask, wait)
        if not ok:
            return False, why
        if needs_evidence:
            result.review.append(f"{item.req_div_name} 증빙은 사람이 작성함 — 신청 전에 증빙 내용을 확인")
    filled = _state(frame, ["REQ_PTCL"])["REQ_PTCL"]
    if item.req_div in ("17", "85") or (needs_evidence and filled):
        wanted = item.prefixed(filled)
        if wanted and wanted != filled:
            done = _set(frame, "text", "REQ_PTCL", wanted)
            if not done.get("ok"):
                result.review.append(f"청구내역 앞에 {item.line_code}_ 를 붙이지 못함 — ERP 에서 고치세요")
        if item.notice_code and item.notice_code != sheet.code:
            result.review.append(f"공문의 비목({item.notice_code})이 이 청구서의 비목({sheet.code})과 다름")
    else:
        done = _set(frame, "text", "REQ_PTCL", item.summary)
        if not done.get("ok"):
            return False, "청구내역을 넣지 못함: " + str(done.get("why", ""))
    result.lines.append("청구내역: " + _state(frame, ["REQ_PTCL"])["REQ_PTCL"])

    # 4. 첨부 — 앱이 한 번만 올리고, 안 되면 사람이 마저(장학금과 같은 규칙)
    files = attachments(item)
    # 이름에 '회의록' 이 없는 학생 회의록 PDF(앱이 글자로 알아본 것 — item.minutes)도 첨부된다 — 그때도 '없음' 이라 알려 사람이 또 붙였다(2026-11-16 검수)
    if item.minutes and item.minutes not in files and not any(_is_minutes_pdf(p) for p in files):
        result.review.append("회의록 PDF 가 폴더에 없어 첨부하지 않음 — 한글에서 PDF 로 저장해 넣거나 ERP 에서 직접 첨부")
    if files:
        before = attach.file_count(frame)
        sent = attach.upload(page, frame, files, log, wait, messages)
        result.lines.extend(sent.lines())
        if sent.renamed:
            result.review.append(sent.review())
        if not sent.ok:
            ok, why = _ask_until(lambda: (attach.file_count(frame) - before >= len(files), f"첨부 {attach.file_count(frame) - before}/{len(files)}개"),
                                 ask, lambda w: f"{item.name}: 첨부를 마치지 못했습니다({sent.note}). '첨부' 로 마저 올린 뒤 [계속].", wait)
            if not ok:
                return False, "첨부: " + why

    # 5. 대표적요 — 첫 저장 전에는 칸이 숨어 있다(①). 넣어 두고, 저장 뒤 다시 본다
    current = _state(frame, ["APPL_CONT"])["APPL_CONT"]
    if _squash(current) != _squash(summary):
        done = _set(frame, "text", "APPL_CONT", summary)
        if not done.get("ok"):
            log("대표적요를 넣지 못함: " + str(done.get("why", "")))

    # 6. 저장 전 검사
    def ready() -> tuple[bool, str]:
        s = _state(frame, ["REQ_PTCL", "REQ_AMT", "EXP_DT"])
        bad = []
        if _text_of(frame, "PAY_EXP_CD").replace(" ", "") != category.replace(" ", ""):
            bad.append(f"비목이 '{_text_of(frame, 'PAY_EXP_CD')}'")
        div = str(frame.evaluate(REQ_DIV_JS).get("value", ""))
        if div and div != item.req_div:
            bad.append(f"청구구분이 ({div})")
        if not s["REQ_PTCL"]:
            bad.append("청구내역이 빔")
        if not parse_amount(s["REQ_AMT"]):
            bad.append("청구액이 빔")
        if needs_evidence and not _link(frame, "REQ_DIV_LNK"):
            bad.append("증빙이 붙지 않음")
        return not bad, " · ".join(bad)

    ok, why = _ask_until(ready, ask, lambda w: f"{item.name}: 저장 전 검사 — {w}. ERP 에서 고친 뒤 [계속].", wait)
    if not ok:
        return False, "저장 전 검사: " + why

    # 7. [저장]
    rows_before = _sheet_rows(frame)
    messages.clear()
    saved = save_draft(frame, log, messages, wait=wait)
    line = _state(frame, ["REQ_PTCL"])["REQ_PTCL"]
    for again in range(1, SAVE_AGAIN + 1):
        # ERP 가 Database 오류로 거절했으면 같은 화면에서 다시 — 청구내역 칸이 그대로일 때만(2026-12-14 실제: 결제 건 5 의 [저장] 이 거절됐다)
        if saved.ok or not any(DB_ERROR.search(m) for m in saved.messages) or _state(frame, ["REQ_PTCL"])["REQ_PTCL"] != line:
            break
        pause = SAVE_AGAIN_WAIT * again
        log(f"  [저장] 을 ERP 가 Database 오류로 거절해 {pause:.0f}초 뒤 같은 화면에서 다시 누릅니다({again}/{SAVE_AGAIN})")
        wait(pause)
        messages.clear()
        saved = save_draft(frame, log, messages, wait=wait)
        if saved.ok:
            result.lines.append(f"[저장] 을 {again + 1}번째 눌러 저장됨 — 앞의 [저장] 은 ERP 가 Database 오류로 거절")
    if not saved.ok:
        return False, "임시저장 안 됨: " + (saved.note or " / ".join(saved.messages) or "화면이 바뀌지 않음")
    req_cnt = saved.after.get("REQ_CNT") or _state(frame, ["REQ_CNT"])["REQ_CNT"]
    if req_cnt:
        sheet.req_cnt = req_cnt
    rows_after = _sheet_rows(frame)
    result.lines.append(f"임시저장 — 결의번호 {req_cnt or '?'} · 청구내역 {rows_before} → {rows_after}줄")
    if rows_after <= rows_before:
        result.review.append("저장했는데 청구내역 줄이 늘지 않음 — ERP 에서 확인")
    result.appl_saved = _state(frame, ["APPL_CONT"])["APPL_CONT"]
    if _squash(result.appl_saved) != _squash(summary):
        # 첫 저장 뒤에야 대표적요 칸이 보인다(④) — 다음 결제 건의 [저장] 때 함께 저장되게 넣어 둔다. 마지막 건 뒤에는 run 이 알린다
        _set(frame, "text", "APPL_CONT", summary)
    return True, "임시저장 됨"


def _is_minutes_pdf(path: str) -> bool:
    name = os.path.basename(path)
    return name.lower().endswith(".pdf") and ("회의록" in name or bool(re.match(r"^\d{4}-\d{2}-\d{2}\s+\S+\s+.+", name)))


SHEET_ROWS_JS = """() => Array.from(document.querySelectorAll('input[name=CUR_REQ]')).filter(r => {
  const tr = r.closest('tr'); const text = tr ? (tr.innerText || tr.textContent || '') : '';
  return /[가-힣A-Za-z]/.test(text) && !/조회된.*없|내역이 없|데이터가 없/.test(text); }).length"""


def _sheet_rows(frame) -> int:
    try:
        return int(frame.evaluate(SHEET_ROWS_JS) or 0)
    except Exception:  # noqa: BLE001
        return 0


def _evidence_by_person(frame, item: card.CardItem, ask: Ask, wait) -> tuple[bool, str, bool]:
    """(17) · (85) · (90) 밖의 청구구분(폴더 이름의 청구종류 번호, 담당자 2026-11-11) — 앱은 라디오만 골랐다. 증빙 단추가 보이면 그 창은
    미실측이라 사람이 작성하고([계속] 뒤 #REQ_DIV_LNK 로 본다), 안 보이면 (90) 처럼 증빙 없이 간다. 돌려주는 셋째 값 = 증빙이 필요한지."""
    wait(0.3)
    try:
        shown = bool(frame.evaluate(EVIDENCE_BUTTONS_JS))
    except Exception:  # noqa: BLE001
        shown = False
    if not shown:
        return True, "", False
    ok, why = _ask_until(lambda: (bool(_link(frame, "REQ_DIV_LNK")), "증빙이 아직 없음"), ask,
                         lambda w: (f"{item.name}: 청구구분 {item.req_div_name} — {w}. 증빙 [신규등록] (또는 [등록]) 창을 작성하고 "
                                    "그 창의 [저장] 을 누른 뒤 [계속]. " + WATCH_NOTE), wait)
    return ok, why, True


@contextmanager
def _watching(watch: Callable[[str], None] | None, label: str):
    """미실측 증빙 창을 사람에게 넘기는 동안 — 앱이 그 창들의 화면 구조를 저절로 남긴다(session.watch_screens, 읽기만).
    담당자 2026-12-14 "화면저장코드가 없으면은 브라우저 로그인해줄테니깐 알아서 탐색해주세요" — 사람이 한 번 작성하는 동안 실측이 모인다."""
    if watch is not None:
        try:
            watch(label)
        except Exception:  # noqa: BLE001 — 실측을 못 해도 넣기는 이어 간다
            pass
    try:
        yield
    finally:
        if watch is not None:
            try:
                watch("")
            except Exception:  # noqa: BLE001
                pass


def _conference(page, frame, item: card.CardItem, log, ask: Ask, wait, messages: list[str], result, members) -> tuple[bool, str, bool, bool]:
    """(97) 학회참가 — 증빙 [등록] 의 학술행사참가 창을 앱이 작성한다(conference.fill, 실측 2026-12-15). 그 창을 못 열면 전처럼 사람에게
    (_conference_by_person). 돌려주는 것: (됐는지, 까닭, 증빙이 필요한 청구구분인지, 사람이 작성한 단계가 있었는지)."""
    wait(0.3)
    try:
        shown = bool(frame.evaluate(EVIDENCE_BUTTONS_JS))
    except Exception:  # noqa: BLE001
        shown = False
    if not shown:
        return True, "", False, False
    people, _how = conference_people(item, members or [])
    shop = _state(frame, ["BUY_WHERE"])["BUY_WHERE"]
    done = conference.fill(page, frame, item, people, log, ask, wait, messages, shop=shop)
    result.lines.extend(done.lines)
    result.review.extend(done.review)
    if done.fallback:
        log("  " + done.why + " — 사람에게 넘깁니다")
        ok, why, needs = _conference_by_person(frame, item, ask, wait, members, log)
        return ok, why, needs, True
    if not done.ok:
        if "멈춤" not in done.why and _switched_to_other(frame, item, log):     # [멈추기] 를 눌렀으면 그대로 멈춘다
            return True, "", False, True
        return False, done.why, True, done.by_person
    wait_until(lambda: bool(_link(frame, "REQ_DIV_LNK")), wait, tries=12, step=0.5)
    ok, why = _ask_until(lambda: (bool(_link(frame, "REQ_DIV_LNK")) or _switched_to_other(frame, item, log), "증빙이 아직 없음"), ask,
                         lambda w: f"{item.name}: 학술행사참가를 저장했는데 작성 화면에 {w}. 확인한 뒤 [계속]"
                                   "(참여인력이 없는 건이면 청구구분을 (90) 기타로 바꾸고 [계속]).", wait)
    return ok, why, item.req_div != "90", done.by_person


def _switched_to_other(frame, item: card.CardItem, log) -> bool:
    """사람이 노란 띠에서 청구구분을 (90) 기타로 바꿨는지 — 참여인력이 없는 학회참가는 기타로 넣는다(담당자 2026-12-16). 2026-12-16 실제: 담당자가
    (90) 으로 바꿔 저장했는데 앱은 학회참가 증빙만 기다려 '증빙이 아직 없음' 으로 멈췄다. 바꿨으면 이 결제 건을 (90) 으로 보고 이어 간다."""
    try:
        now = str(frame.evaluate(REQ_DIV_JS).get("value", ""))
    except Exception:  # noqa: BLE001
        return False
    if now != "90" or item.req_div == "90":
        return item.req_div == "90" and now == "90"
    item.req_div, item.req_div_from = "90", "노란 띠에서 사람이 (90) 기타로 바꿈"
    log("  청구구분이 (90) 기타로 바뀌어 있어 학회참가 증빙 없이 이어 갑니다")
    return True


def _conference_by_person(frame, item: card.CardItem, ask: Ask, wait, members, log=lambda _m: None) -> tuple[bool, str, bool]:
    """(97) 학회참가 — 앱은 청구구분을 골랐다. 증빙 [등록] 창(학회 검색 · 학회 등록 · 참여자)은 미실측이라 사람이 넣는다 — 넣을 값(학회명 · 기간 · 장소 ·
    참여인력)을 노란 띠에 보인다. 증빙 단추가 안 보이면 (90) 처럼 증빙 없이 간다. 다 됐는지는 #REQ_DIV_LNK(붙은 증빙)로 본다."""
    wait(0.3)
    try:
        shown = bool(frame.evaluate(EVIDENCE_BUTTONS_JS))
    except Exception:  # noqa: BLE001
        shown = False
    if not shown:
        return True, "", False
    conf = item.conference or card.Conference()
    people, _how = conference_people(item, members or [])
    who = (", ".join(p.name + (f"({p.emp_no})" if p.emp_no else "") for p in people) if people else
           "폴더에서 참여인력 이름을 못 찾음 — 참여인력만 직접" if members else "참여인력 명단이 없어 못 정함 — 참여인력만 직접")
    info = " · ".join(x for x in (f"학회명 '{conf.name}'" if conf.name else "", f"기간 {conf.period}" if conf.period else "",
                                  f"장소 {conf.place}" if conf.place else "") if x)
    ok, why = _ask_until(lambda: (bool(_link(frame, "REQ_DIV_LNK")) or _switched_to_other(frame, item, log), "증빙이 아직 없음"), ask,
                         lambda w: (f"{item.name}: 학회참가 — {w}. 증빙 [등록] 을 눌러 학회를 검색해 있으면 고르고, 없으면 [등록] 으로 학회 정보"
                                    f"({info or '공문 · 참가확인서를 보고'})를 넣어 등록한 뒤 고르세요. 참여자는 참여인력만: {who}. "
                                    "그 창을 저장한 뒤 [계속](참여인력이 없는 건이면 청구구분을 (90) 기타로 바꾸고 [계속]). " + WATCH_NOTE),
                         wait)
    return ok, why, item.req_div != "90"


def _goods_by_person(frame, item: card.CardItem, ask: Ask, wait) -> tuple[bool, str]:
    """(85) 소모성물품 — [등록] 창이 미실측이라 사람이 물품 내역 · 물품검수 정보를 넣는다. 다 됐는지는 앱이 본다."""
    rows = item.goods.rows if item.goods else []
    goods = ", ".join(f"{r['name']}×{r.get('qty') or '?'}" for r in rows[:6]) + (" 외" if len(rows) > 6 else "")

    def done() -> tuple[bool, str]:
        s = _state(frame, ["CHECKDATE", "CHECKUSER", "RCVR_USER_NM"])
        bad = [] if _link(frame, "REQ_DIV_LNK") else ["[등록] 증빙이 없음"]
        bad += [label for key, label in (("CHECKDATE", "검수일자"), ("CHECKUSER", "검수자"), ("RCVR_USER_NM", "인수자")) if not s[key]]
        return not bad, " · ".join(bad)

    return _ask_until(done, ask, lambda w: (f"{item.name}: 소모성물품 — {w}. [등록] 으로 물품 내역({goods or '물품 표 없음'})을 넣고 그 창의 [저장], "
                                            "물품검수 정보(검수일자 · 검수자 · 인수자)를 넣은 뒤 [계속]. " + WATCH_NOTE), wait)


POPUP_IDS = ("CFRC_DT", "WEEKEND", "CARD_ADDR", "CARD_USE_SITE", "MEAL_COST", "SNACK_COST", "CFRC_LIMITED_AMT")
SHEET_PICK_IDS = ("EXP_DT", "REQ_AMT", "BUY_WHERE", "USED_TIME")


def popup_mismatch(popup: dict, sheet: dict) -> str:
    """열려 있던 회의록등록 창이 지금 카드청구 화면에서 고른 결제 건의 것인지 — 다르면 무엇이 다른지(같으면 '').
    ERP 는 창을 열 때 고른 결제 건의 사용일(#CFRC_DT) · 금액(#MEAL_COST) · '가맹점(사용일:… 시각)(주소)'(#CARD_USE_SITE)를 넣어 둔다(실측 ②) —
    앞 결제 건에서 연 창이 남아 있으면 그 결제 건의 값이라, 그대로 쓰면 이 결제 건의 회의록이 앞 결제 건으로 저장된다(2026-11-16 검수).
    값을 모르는 칸은 견주지 않는다. 다과로 옮겨 식비가 0 인 창도 식비 + 다과로 본다."""
    bad = []
    p_day, s_day = _day(popup.get("CFRC_DT", "")), _day(sheet.get("EXP_DT", ""))
    if p_day and s_day and p_day != s_day:
        bad.append(f"회의일자 {p_day:%m-%d} · 사용일 {s_day:%m-%d}")
    cost = (parse_amount(popup.get("MEAL_COST")) or 0) + (parse_amount(popup.get("SNACK_COST")) or 0)
    amount = parse_amount(sheet.get("REQ_AMT"))
    if cost and amount and cost != amount:
        bad.append(f"회의비 {cost:,}원 · 청구액 {amount:,}원")
    site, shop = _squash(popup.get("CARD_USE_SITE")), _squash(sheet.get("BUY_WHERE"))
    if site and shop and shop not in site:
        bad.append("가맹점이 다름")
    when = re.search(r"사용일\s*:\s*\d{4}-\d{1,2}-\d{1,2}\s+(\d{1,2}):(\d{2})", str(popup.get("CARD_USE_SITE") or ""))
    digits = re.sub(r"\D", "", str(sheet.get("USED_TIME") or ""))
    digits = digits.zfill(6) if len(digits) == 5 else digits
    if when and len(digits) >= 4 and (int(when.group(1)), int(when.group(2))) != (int(digits[:2]), int(digits[2:4])):
        bad.append("사용 시각이 다름")
    return " · ".join(bad)


def _open_minutes(page, frame, log, wait):
    """(17) 회의록등록 창을 연다 — (창 · 창의 값 · 못 연 까닭). 앞 결제 건에서 연 창이 남아 있으면(이 화면에서 연 것이어도) 지금 고른 결제 건의
    값(popup_mismatch)이 아니면 닫고 새로 연다 — open_popup 은 '이 화면에서 연 창' 이면 다시 쓰는데, 카드청구 화면은 결제 건마다 같은 화면이다."""
    existing = find_popup(page.context, MINUTES_PROBE_JS)
    for attempt in range(2):
        popup, why = open_popup(page, frame, MINUTES_BUTTON_ID, MINUTES_PROBE_JS, log)
        if popup is None:
            return None, {}, why
        if not wait_until(lambda: popup.evaluate(MINUTES_PROBE_JS) is True, wait, tries=40):
            return None, {}, "회의록등록 창이 아닙니다"
        s = _state(popup, POPUP_IDS)
        if attempt or existing is None or popup is not existing:
            return popup, s, ""
        stale = popup_mismatch(s, _state(frame, SHEET_PICK_IDS))
        if not stale:
            return popup, s, ""
        log(f"열려 있던 회의록등록 창은 다른 결제 건의 것입니다({stale}) — 닫고 이 결제 건으로 새로 엽니다")
        close_stale(popup, lambda _m: None)
        existing = None
        wait(0.3)
    return None, {}, "회의록등록 창을 새로 열지 못했습니다"


class _OnTrip(Exception):
    """회의록등록 [저장] 때 ERP 가 '… 외 N명이 회의일자에 출장중' 을 물어 앱이 '취소' 했다 — 그 사람을 빼고 창을 새로 열어 다시."""

    def __init__(self, name: str, more: int) -> None:
        super().__init__(name)
        self.name, self.more = name, more


def conference_goers(job, members) -> list[tuple[dt.date, dt.date, list[str]]]:
    """같은 카드 폴더의 (97) 학회참가 결제 건마다 (학회 시작, 끝, 참여인력 이름) — 학회 기간을 아는 것만. 회의비에 참여인력을 임의로 채울 때
    그날 학회에 간 사람은 피한다(2026-12-15 실제 기록 18:26: 임의로 고른 참여인력 넷이 차례로 '회의일자에 출장중' 이라 회의록등록 창을 네 번
    새로 열었고, 그때마다 내부참석자 39명을 다시 넣어 한 건에 14분이 걸렸다 — 같은 날 학회 결제 건이 같은 폴더에 있었다)."""
    out = []
    for other in getattr(job, "items", None) or []:
        conf = getattr(other, "conference", None)
        if getattr(other, "req_div", "") != "97" or conf is None or not conf.start:
            continue
        people, _how = conference_people(other, members or [])
        if people:
            out.append((conf.start, conf.end or conf.start, [p.name for p in people]))
    return out


def busy_on(goers, day: dt.date | None) -> list[str]:
    """그날 학회 기간에 든 참여인력 이름(conference_goers)."""
    if not day:
        return []
    return [name for start, end, names in goers if start <= day <= end for name in names]


def _minutes(page, frame, item: card.CardItem, log, ask: Ask, wait, messages: list[str], result: ItemResult,
             members, goers=()) -> tuple[bool, str]:
    """(17) 회의비 — 증빙 [신규등록] → 회의록등록 창(실측 ②)에 회의록 값 · 외부참석자를 넣고 그 창의 [저장].
    [저장] 때 ERP 가 회의일자에 출장중인 사람을 알리면 그 사람을 빼고 창을 새로 열어 다시 넣는다(빠진 자리는 참여인력 임의로 — 담당자 2026-12-14)."""
    away: list[str] = []
    stuck = False
    for round_no in range(TRIP_ROUNDS + 1):
        keep = len(result.lines), len(result.review)
        try:
            return _minutes_once(page, frame, item, log, ask, wait, messages, result, members, away=away,
                                 swap=round_no < TRIP_ROUNDS and not stuck, goers=goers)
        except _OnTrip as trip:
            del result.lines[keep[0]:]
            del result.review[keep[1]:]
            if _squash(trip.name) in {_squash(n) for n in away}:
                stuck = True                    # 뺐는데 또 나온다 — 다음에는 묻는 대로 [확인] 하고 저장
                log("  출장중으로 나온 사람이 뺀 뒤에도 또 나와 — 다음에는 그대로 저장하고 확인할 것으로 남깁니다")
            else:
                away.append(trip.name)
                log(f"  회의일자에 출장중인 사람{f' (외 {trip.more}명 더)' if trip.more else ''} — 빼고 참여인력을 임의로 넣어 회의록등록 창을 새로 엽니다"
                    f"({len(away)}/{TRIP_ROUNDS})")
    return False, "회의록등록: 출장중인 사람을 바꿔 가며 다시 해도 저장하지 못함"


def _minutes_once(page, frame, item: card.CardItem, log, ask: Ask, wait, messages: list[str], result: ItemResult,
                  members, away: list[str] | None = None, swap: bool = False, goers=()) -> tuple[bool, str]:
    """_minutes 의 한 번 — away 는 출장중이라 뺄 사람. swap 이면 [저장] 때 출장중 확인 창을 '취소' 하고 _OnTrip 을 던진다."""
    values, people, missing = meeting_plan(item, members)
    away = list(away or [])
    gone = {_squash(n) for n in away}
    dropped = [p for p in people if _squash(p.name) in gone]
    people = [p for p in people if _squash(p.name) not in gone]
    for key, full, put in cut_fields(item, values):
        result.review.append(limit_note(key, full, put))
        log(f"  {key}: ERP 한도로 {len(full):,}자 → {len(put):,}자")
    popup, s, why = _open_minutes(page, frame, log, wait)
    if popup is None and why == "회의록등록 창이 아닙니다":
        return False, why
    if popup is None:
        ok, why2 = _ask_until(lambda: (bool(_link(frame, "REQ_DIV_LNK")), "증빙이 없음"), ask,
                              lambda w: f"{item.name}: 회의록등록 창을 열지 못했습니다({why}). 증빙 [신규등록] 으로 직접 등록한 뒤 [계속].", wait)
        return ok, why2
    log("회의록등록 창: 회의일자 %s %s · 회의비 %s원" % (s["CFRC_DT"], s["WEEKEND"], s["MEAL_COST"]))

    # 회의 장소와 가맹점 주소의 시 · 군이 같아야 한다(담당자 2026-10-20 — 영수증이 없으면 카드매출전표로 갈음하는 규칙)
    shop = card.address_region(s["CARD_ADDR"]) if s["CARD_ADDR"] else card.address_region(item.shop_address)
    conflict = card.region_conflict(item.meeting_region, s["CARD_ADDR"] or item.shop_address)
    if conflict:
        log("지역 확인: " + conflict)
        if not ask(f"{item.name}: {conflict}. 그래도 넣으려면(타지역 사유가 있는 경우) 회의록등록 창의 '타지역사유' 칸(보이면 — 없으면 비고)에 사유를 넣고 [계속], 아니면 [멈추기]."):
            return False, conflict + " — 멈춤"
        result.review.append(conflict)
    elif shop:
        result.lines.append(f"지역: 회의 {item.meeting_region or '?'} · 가맹점 {shop}")

    with _collect(popup, messages, log):
        for key, value in values.items():
            if not value:
                continue
            heard = len(messages)
            done = _set(popup, "text", key, value)
            # 한도 알림이 오면(이 칸의 한도를 몰랐거나 ERP 가 바꿨다) 그 글의 한도로 잘라 다시 넣는다
            told = next((limit_from(t) for t in messages[heard:] if limit_from(t)), None)
            if told and done.get("ok"):
                FIELD_LIMITS[key] = told
                shorter, cut = fit_erp(value, *told)
                if cut:
                    done = _set(popup, "text", key, shorter)
                    result.review.append(limit_note(key, value, shorter))
                    log(f"  {key}: ERP 알림의 한도(영문 {told[0]:,}자)로 {len(value):,}자 → {len(shorter):,}자 — 다시 넣음")
                    value = shorter
            log("  %s %s: %s%s" % ("✓" if done.get("ok") else "✗", key, value[:40], "" if done.get("ok") else " — " + str(done.get("why", ""))))
            if not done.get("ok"):
                missing.append(f"{key} 를 넣지 못함")
        # 참여인력인지는 ERP 의 참여인력선택 목록으로도 — 참여연구원 명단 파일이 없으면 참여인력이 내부 · 외부참석자로 갔다(담당자 2026-11-12
        # "지금 참여인력을 내부참석자로 입력했습니다"). 그 목록에 이름이 있는 사람은 참여인력으로 넣는다(2026-12-18 "이름에서 참여인력과 동일하면
        # 참여인력으로 등록" — 이름과 학번 · 사번만 본다, 소속으로 거르지 않는다)
        on_tables = {_squash(x.get("name")) for x in _inside_names(popup)} | {_squash(n) for n in _external_names(popup)}
        if any(p.kind != "part" and _squash(p.name) not in on_tables for p in people):
            rows = attendees.part_rows(popup, log, wait)
            if rows is not None:
                result.part_list = rows
                people, moved, notes = attendees.regroup(rows, people, skip=on_tables)
                for note in notes:
                    log("  " + note)
                log(f"  참여인력선택 목록 {len(rows)}줄 — 참여인력이 아닌 사람 중 {moved}명이 목록에 이름이 있어 참여인력으로 넣습니다")
                if moved:
                    result.lines.append(f"ERP 참여인력 목록에 이름이 있는 {moved}명은 참여인력으로")

        # 다과비 — 식비청구 '아니오' · 회의비(식비)(A) 0 · 회의비(다과)(B) 에 금액(담당자 2026-11-11). 사람 수를 셈하기 전에(합계가 바뀐다)
        snack_amount, snack_trouble = 0, ""
        if item.snack:
            snack_amount, snack_trouble = _snack(popup, item, log, wait)
            if not snack_trouble:
                result.lines.append(f"다과비({item.snack_from}) — 식비청구 '아니오' · 회의비(다과) {snack_amount:,}원")

        # 담당자 2026-12-18 차례 — ① 참여인력 먼저 ② 내부참석자(학번 · 사번으로만) ③ 외부참석자(건너뛴 내부참석자도). 두 표에 아직 없는 사람만,
        # 그 [행 추가] 의 사람 찾기 창에서 하나로 확실할 때만 앱이 고른다(attendees, 실측 2026-11-11).
        inside = [p for p in people if p.kind in ("part", "internal")]
        reasons: dict[str, str] = {}
        left = _missing_inside(inside, _inside_names(popup))
        day = _day(s["CFRC_DT"]) or item.used
        if left:
            picked = attendees.add(popup, left, log, wait, lambda: [x["name"] for x in _inside_names(popup)])
            result.lines += picked.lines
            result.review += picked.review
            reasons = picked.left
            left = _missing_inside(inside, _inside_names(popup))
        # 학번으로 못 찾았거나 찾은 사람의 이름이 다른 내부참석자는 건너뛰고 외부참석자로 — 소속에 그 학번, 성명에 이름, 검토필요
        # (담당자 2026-12-18 "학번이 검색되지 않은 학생, 학번 검색이 되었는데 같은행의 이름과 검색했을 때 나온 이름이 다른 경우: 해당 학번을 소속으로
        # 이름을 성명란에 입력하고 검토필요 표시" · "건너뛴 사람만큼 외부참석자에 입력")
        skipped = [p for p in left if p.kind == "internal"]
        left = [p for p in left if p.kind != "internal"]
        externals = [p for p in people if p.kind == "external"]
        for p in skipped:
            why = reasons.get(p.name) or "인적정보조회에서 찾지 못함"
            if p.emp_no:
                externals.append(replace(p, kind="external", org=p.emp_no, note="", hint="", by_name=False))
                result.review.append(f"{p.name}(학번 · 사번 {p.emp_no}): {why} — 내부참석자로 넣지 않고 외부참석자(소속에 그 학번)로 넣었습니다. "
                                     "검토필요: 회의록등록에서 실제 소속 · 성명으로 고치거나 내부참석자로 바꾸세요")
            else:                               # 회의록 없는 회의비에서 이름으로 찾다 못 찾은 사람 — 소속은 명단 그대로
                org = p.org.strip() or part_mod.NO_ORG
                externals.append(replace(p, kind="external", org=org, note="", hint="", by_name=False))
                result.review.append(f"{p.name}: 이름으로 찾지 못함({why}) — 내부참석자로 넣지 않고 외부참석자(소속 '{org}')로 넣었습니다. "
                                     "검토필요: 회의록등록에서 실제 소속 · 성명으로 고치거나 내부참석자로 바꾸세요")
        if skipped:
            log(f"  인적정보조회에서 못 찾은(또는 이름이 다른) 내부참석자 {len(skipped)}명 — 외부참석자(소속 = 학번 · 번호가 없으면 명단의 소속)로 넣고 검토필요")
            result.lines.append(f"내부참석자로 못 넣은 {len(skipped)}명은 외부참석자(소속 = 학번)로 — 검토필요")
        added = _add_externals(popup, externals, log, wait)
        if added < len(externals):
            missing.append(f"외부참석자 {len(externals) - added}명을 넣지 못함")
        result.review += [f"{p.name}: {p.hint}" for p in people if p.kind == "external" and p.hint]
        out_count = _state(popup, ["OUT_COUNT"])["OUT_COUNT"]
        total_out = len(_external_names(popup))
        if total_out and parse_amount(out_count) != total_out:
            _set(popup, "text", "OUT_COUNT", str(total_out))

        # 사람 수 — 회의비 · 다과비는 1인 한도(#CFRC_LIMITED_AMT 5만원)로 나눈 수 이상이어야 저장된다(담당자 2026-11-11: 16만원이면 4명 이상).
        # 회의록의 사람을 다 못 넣었거나 그 수에 모자라면 참여인력선택에서 아무나 골라 채우고 일단 저장 — 못 정한 사람 · 임의로 넣은 사람은 확인할 것으로
        cost, limit = _meeting_cost(popup, item)
        need = need_heads(cost, limit)
        heads = before = _heads(popup)
        # 출장중이라 뺀 사람(dropped)의 자리는 참여인력 임의로 채운다(담당자 2026-12-14 "가능한 참여인력 중 아무나 선택해서 넣고 검토필요로 표시하기")
        target = max(need, heads + len(left) + len(dropped), 1)      # 아무도 없으면 저장되지 않는다
        arbitrary: list[str] = []
        busy = [n for n in busy_on(goers, day) if _squash(n) not in {_squash(p.name) for p in people}]
        if busy:
            log(f"  그날 학회에 간 참여인력 {len(busy)}명은 임의로 고르지 않습니다(같은 폴더의 학회참가 결제 건)")
        avoid = [p.name for p in left] + list(_external_names(popup)) + away + busy
        no_part = not any(x.get("kind") == "part" for x in _inside_names(popup))
        if no_part:
            # ERP 는 참여인력이 한 명도 없으면 회의록을 저장하지 않는다(담당자 PC 2026-11-12 14:47 — '참여인력은 필수입력값 입니다. 추가해주시기 바랍니다.'
            # 뒤 창이 그대로 열려 멈췄다). 회의록의 사람 가운데 참여인력이 없으면 참여인력선택에서 한 명을 임의로 넣고 확인할 것으로(담당자 2026-11-11 규칙)
            one = attendees.fill_up(popup, 1, log, wait, lambda: [x["name"] for x in _inside_names(popup)],
                                    avoid=avoid, taken_nos=[x.get("no", "") for x in _inside_names(popup)], day=day)
            arbitrary += one.added
            result.lines += one.lines
            heads = _heads(popup)
        if target > heads:
            filled = attendees.fill_up(popup, target - heads, log, wait, lambda: [x["name"] for x in _inside_names(popup)],
                                       avoid=avoid, taken_nos=[x.get("no", "") for x in _inside_names(popup)], day=day)
            arbitrary += filled.added
            result.lines += filled.lines
            heads = _heads(popup)
            if heads and "참석자 이름" in missing:          # 회의록에 참석자가 없었다 — 임의로 채우고 확인할 것으로(묻지 않는다)
                missing.remove("참석자 이름")
        if left:
            why = ", ".join(p.label() + (f" ({reasons.get(p.name) or p.note})" if reasons.get(p.name) or p.note else "") for p in left)
            result.review.append(f"회의록에서 못 정한 사람(확인 필요): {why} — 회의록등록에서 실제 참석자로 고치세요")
            log(f"  회의록에서 못 정한 사람 {len(left)}명 — 확인 필요로 남김")
        if away:
            result.review.append(f"회의일자에 출장중인 사람(ERP 알림): {', '.join(away)} — 회의록등록에서 빼고 그 자리에 참여인력을 임의로 넣었습니다"
                                 "(아래 '임의로 넣은 참여인력'). 출장 중에 회의에 참석했으면 출장 기록을 확인하고 회의록등록을 고치세요")
            result.lines.append(f"출장중이라 뺀 사람 {len(away)}명 — 확인 필요")
        if arbitrary:
            because = " · ".join(x for x in (f"회의일자에 출장중이라 뺀 사람 {len(away)}명" if away else "",
                                             f"회의록에서 못 정한 사람 {len(left)}명" if left else "",
                                             "회의록에 참석자가 없음" if not people else "",
                                             "ERP 는 참여인력이 한 명 이상이어야 저장되는데 회의록의 사람 가운데 참여인력이 없음" if no_part else "",
                                             f"1인 {limit:,}원 한도로 {need}명 이상 필요" if need > before else "") if x)
            result.review.append(f"임의로 넣은 참여인력(확인 필요): {', '.join(arbitrary)} — {because or '사람이 모자라서'}. "
                                 "회의에 없었으면 회의록등록에서 빼고 실제 참석자로 바꾸세요")
            result.lines.append(f"참여인력 임의로 {len(arbitrary)}명 넣음 — 확인 필요")

    weekend = s["WEEKEND"] in WEEKEND_WORDS
    asks = [snack_trouble] if snack_trouble else []
    if weekend:
        asks.append(f"회의일이 {s['WEEKEND']} — 비고에 휴일 집행 사유")
    if missing:
        asks.append("회의록에서 못 넣은 것: " + " · ".join(missing))

    def inside_ok() -> tuple[bool, str]:
        if popup.is_closed():
            return True, ""                # 사람이 창의 [저장] 까지 눌렀다 — 아래에서 작성 화면을 본다
        c = _state(popup, ["RMK", "CFRC_CONT", "CFRC_ST_DTM", "CFRC_END_DTM", "CFRC_PLCE", "CFRC_PURS"])
        bad = []
        now_cost, now_limit = _meeting_cost(popup, item)
        now_need, now_heads = need_heads(now_cost, now_limit), _heads(popup)
        if not now_heads:
            bad.append("참석자가 없음")
        elif now_heads < now_need:
            bad.append(f"참석자 {now_heads}명 — 회의비 {now_cost:,}원은 {now_need}명 이상(1인 {now_limit:,}원)")
        if item.snack and snack_amount:
            snack_ok, snack_why = _snack_ok(popup, snack_amount)
            if not snack_ok:
                bad.append(snack_why)
        if weekend and not c["RMK"].strip():
            bad.append("휴일 사유가 빔")
        if len(_squash(c["CFRC_CONT"])) < MIN_CONTENT:
            bad.append(f"회의내용 {MIN_CONTENT}자 미만")
        bad += [label for key, label in (("CFRC_ST_DTM", "회의 시작 시각"), ("CFRC_END_DTM", "끝 시각"), ("CFRC_PLCE", "회의장소"),
                                         ("CFRC_PURS", "회의목적")) if not c[key].strip()]
        return not bad, " · ".join(bad)

    if asks or not inside_ok()[0]:
        ok, why = _ask_until(inside_ok, ask, lambda w: (f"{item.name} 회의록등록 창: " + " / ".join(a for a in asks if a)
                                                         + f" — 지금: {w}. 넣은 뒤 [계속] (창의 [저장] 은 앱이 누릅니다)."), wait)
        if not ok:
            if popup.is_closed():
                return False, "회의록등록 창이 닫힘 — 멈춤"
            return False, "회의록등록: " + why
    if popup.is_closed():
        # 사람이 창의 [저장] 까지 눌렀다 — 작성 화면에 증빙이 붙었는지만 본다
        return _evidence_attached(frame, item, ask, wait)

    cost, limit = _meeting_cost(popup, item)
    heads = _heads(popup)
    if heads and limit and cost / heads > limit:
        result.review.append(f"1인당 회의비 {cost // heads:,}원 — 한도 {limit:,}원을 넘음")
    known = {_squash(p.name) for p in people} | {_squash(n) for n in arbitrary}
    for extra in _inside_names(popup):
        if _squash(extra["name"]) not in known:            # ERP 가 넣어 둔 사람(작성자 등) · 사람이 잘못 고른 사람
            kind = part_mod.Attendee("", kind=extra["kind"]).kind_name
            result.review.append(f"회의록에 없는 {kind}: {extra['name']} — 회의에 없었으면 회의록등록에서 빼세요")
    result.lines.append("참석자: " + ", ".join(f"{p.kind_name} {p.name}" for p in people) if people else "참석자: 회의록에 없음")

    # 창의 [저장] — 확인 창은 앱이 [확인](담당자 허락). 창이 닫히면 작성 화면에 증빙이 붙는다.
    # 출장중 확인 창(TRIP_RE)은 swap 이면 '취소' 하고 그 사람을 빼 다시(_minutes), 아니면 [확인] 하고 확인할 것으로
    trip: dict = {}

    def decide(text: str) -> bool:
        hit = TRIP_RE.search(text)
        if not hit:
            return True
        if swap:
            trip.setdefault("name", hit.group(1))
            trip.setdefault("more", int(hit.group(2)))
            return False
        result.review.append(f"ERP 가 회의일자에 출장중이라고 알린 사람을 빼고 다시 해도 또 나와 그대로 저장했습니다({hit.group(1)} 외 {hit.group(2)}명) "
                             "— 회의록등록의 참석자를 확인하세요")
        return True

    closed = False
    first_heard = len(messages)
    with _collect(popup, messages, log, decide=decide):
        for again in range(SAVE_AGAIN + 1):
            if again and popup.is_closed():
                closed = True                          # 거절 알림 뒤에 창이 닫혔다(저장됨)
                break
            heard = len(messages)
            clicked = _click(popup, MINUTES_SAVE_ID)
            if not clicked.get("ok"):
                return False, "회의록등록 [저장] 을 누르지 못함: " + str(clicked.get("why", ""))
            log("회의록등록 [저장] 누름" + (f" ({again + 1}번째)" if again else ""))
            wait_until(lambda: popup.is_closed() or bool(trip) or any(DB_ERROR.search(t) for t in messages[heard:]), wait, tries=40, step=0.5)
            closed = popup.is_closed()
            if closed or trip:
                break
            # ERP 가 [저장] 을 Database 오류로 거절했으면 같은 창에서 다시 눌러 본다(첨부만 다시 올리기와 같은 일시 오류일 수 있다 — form.DB_ERROR)
            if not any(DB_ERROR.search(t) for t in messages[heard:]) or again >= SAVE_AGAIN:
                break
            pause = SAVE_AGAIN_WAIT * (again + 1)
            log(f"  회의록등록 [저장] 을 ERP 가 Database 오류로 거절해 {pause:.0f}초 뒤 같은 창에서 다시 누릅니다({again + 1}/{SAVE_AGAIN})")
            wait(pause)
    if trip and not closed:
        close_stale(popup, lambda _m: None)
        raise _OnTrip(trip["name"], trip.get("more", 0))
    if closed and any(SAME_TIME_RE.search(t) for t in messages[first_heard:]):
        # 2026-12-15 실제(담당자 기록 18:26): 담당자가 먼저 회의록등록만 저장해 둔 회의(카드청구 줄은 저장 전)가 있어 ERP 가 물었고 앱이 [확인] 했다
        result.review.append("ERP 가 '동일 시간에 등록되어있는 회의 내역이 있습니다' 라고 알려 그대로 등록했습니다 — 같은 회의를 두 번 넣지 않았는지 "
                             "회의록등록 · 결의서내역을 확인하세요")
    if trip and closed:
        # '취소' 했는데도 ERP 가 저장했다 — 그 사람이 그대로 들어갔다
        result.review.append(f"ERP 가 회의일자에 출장중이라고 알린 사람({trip['name']} 외 {trip.get('more', 0)}명)이 회의록등록에 그대로 들어갔습니다 "
                             "— 회의록등록의 참석자를 확인하세요")
    if not closed:
        shown = " / ".join(messages[-3:]) or "알림 없음"
        ok, why = _ask_until(lambda: (popup.is_closed(), "창이 아직 열려 있음"), ask,
                             lambda w: f"{item.name}: 회의록등록 창이 닫히지 않았습니다(ERP: {shown}). 창에서 고치고 [저장] 한 뒤 [계속].", wait)
        if not ok:
            return False, "회의록등록 저장: " + why
    return _evidence_attached(frame, item, ask, wait)


def _evidence_attached(frame, item: card.CardItem, ask: Ask, wait) -> tuple[bool, str]:
    def check() -> tuple[bool, str]:
        link = _link(frame, "REQ_DIV_LNK")
        text = _state(frame, ["REQ_PTCL"])["REQ_PTCL"]
        return bool(link and text), ("" if link else "증빙이 붙지 않음") + ("" if text else " 청구내역이 빔")

    wait_until(lambda: check()[0], wait, tries=12, step=0.5)
    return _ask_until(check, ask, lambda w: f"{item.name}: 회의록을 저장했는데 작성 화면에 {w.strip()}. 확인한 뒤 [계속].", wait)


def _external_names(popup) -> list[str]:
    try:
        return [str(x) for x in popup.evaluate(EXTERNAL_NAMES_JS) or []]
    except Exception:  # noqa: BLE001
        return []


def _inside_names(popup) -> list[dict]:
    try:
        return [x for x in popup.evaluate(INSIDE_NAMES_JS) or [] if isinstance(x, dict) and x.get("name")]
    except Exception:  # noqa: BLE001
        return []


def _missing_inside(inside: list[part_mod.Attendee], on: list[dict]) -> list[part_mod.Attendee]:
    """회의록의 참여인력 · 내부참석자 가운데 창의 두 표 어디에도 이름이 없는 사람(어느 표에 넣었든 든 것으로 본다)."""
    names = {_squash(x.get("name")) for x in on}
    return [p for p in inside if _squash(p.name) not in names]


def _heads(popup) -> int:
    """회의록등록 창의 참석자 수 — 참여인력 · 내부참석자는 수 칸(IN_COUNT · EMP_COUNT)과 표의 이름 수 중 큰 것, 외부참석자는 이름이 든 줄 수."""
    c = _state(popup, ["IN_COUNT", "EMP_COUNT", "OUT_COUNT"])
    inside = max((parse_amount(c["IN_COUNT"]) or 0) + (parse_amount(c["EMP_COUNT"]) or 0), len(_inside_names(popup)))
    try:
        rows = int(popup.evaluate(EXTERNAL_COUNT_JS) or 0)
    except Exception:  # noqa: BLE001
        rows = 0
    # 외부참석자는 이름이 든 줄만 — 빈 줄 하나를 두고 열리는 창이 있어(OUT_COUNT 1) 수 칸은 표를 못 읽을 때만 본다
    outside = len(_external_names(popup)) if rows else (parse_amount(c["OUT_COUNT"]) or 0)
    return inside + outside


def _meeting_cost(popup, item: card.CardItem) -> tuple[int, int]:
    """(회의비 — 식비(A) + 다과(B), 1인 한도). 한도는 숨은 #CFRC_LIMITED_AMT(실측 50000), #CFRC_LIMITED_YN 이 'N' 이면 한도 없음(0)."""
    c = _state(popup, ["MEAL_COST", "SNACK_COST", "MEAL_SNACK_COST", "CFRC_LIMITED_YN", "CFRC_LIMITED_AMT"])
    cost = (parse_amount(c["MEAL_COST"]) or 0) + (parse_amount(c["SNACK_COST"]) or 0) or parse_amount(c["MEAL_SNACK_COST"]) \
        or item.amount or 0
    if item.amount and cost > item.amount:           # 다과로 옮기다 식비 칸이 남은 때 — 결제 금액보다 클 수는 없다
        cost = item.amount
    flag = str(c["CFRC_LIMITED_YN"]).strip().upper()
    limit = 0 if flag == "N" else (parse_amount(c["CFRC_LIMITED_AMT"]) or (DEFAULT_LIMIT if flag == "Y" else 0))
    return cost, limit


def need_heads(cost: int, limit: int) -> int:
    """1인 한도를 넘지 않으려면 있어야 할 사람 수 — 16만원 · 5만원이면 4명."""
    return -(-int(cost) // int(limit)) if cost and limit else 0


def _snack(popup, item: card.CardItem, log, wait) -> tuple[int, str]:
    """다과비 — 식비청구 '아니오' → 회의비(식비)(A) 0 → 회의비(다과)(B) 금액. (금액, 못 한 까닭 — 되면 '')."""
    before = _state(popup, ["MEAL_COST", "SNACK_COST"])
    amount = parse_amount(before["MEAL_COST"]) or parse_amount(before["SNACK_COST"]) or item.amount or 0
    if not amount:
        return 0, "다과비 금액을 모름 — 회의비(다과)(B) 에 금액"
    try:
        picked = popup.evaluate(MEAL_NO_JS)
    except Exception as error:  # noqa: BLE001
        picked = {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}
    if not picked.get("ok"):
        log("  ✗ 다과비: " + str(picked.get("why", "")))
        return amount, f"다과비 — 식비청구 '아니오' 를 고르지 못함({picked.get('why', '')}). '아니오' · 회의비(다과)(B) {amount:,}원"
    wait(0.4)
    if parse_amount(_state(popup, ["MEAL_COST"])["MEAL_COST"]):
        _set(popup, "text", "MEAL_COST", "0")
    _set(popup, "text", "SNACK_COST", str(amount))
    wait(0.3)
    ok, why = _snack_ok(popup, amount)
    log("  %s 다과비: 식비청구 '아니오' · 회의비(다과) %s원%s" % ("✓" if ok else "✗", f"{amount:,}", "" if ok else " — " + why))
    return amount, "" if ok else f"다과비 — {why}. 식비청구 '아니오' · 회의비(식비)(A) 0 · 회의비(다과)(B) {amount:,}원"


def _snack_ok(popup, amount: int) -> tuple[bool, str]:
    c = _state(popup, ["MEAL_COST", "SNACK_COST"])
    bad = []
    if parse_amount(c["MEAL_COST"]):
        bad.append(f"회의비(식비)(A) 가 {c['MEAL_COST']}")
    if parse_amount(c["SNACK_COST"]) != amount:
        bad.append(f"회의비(다과)(B) 가 {c['SNACK_COST'] or '빔'}")
    return not bad, " · ".join(bad)


def _add_externals(popup, externals: list[part_mod.Attendee], log, wait) -> int:
    """외부참석자 줄에 성명 · 소속 — 빈 줄이 있으면 그 줄부터, 없으면 [행 추가]. 이미 같은 이름이 있으면 건너뛴다(다시 이을 때). 넣은 수."""
    have = {_squash(n) for n in _external_names(popup)}
    added = 0
    for person in externals:
        if _squash(person.name) in have:
            added += 1
            continue
        try:
            before = int(popup.evaluate(EXTERNAL_COUNT_JS))
            empty = int(popup.evaluate(EXTERNAL_EMPTY_JS))
        except Exception:  # noqa: BLE001
            before, empty = 0, 0
        if not empty:
            clicked = _click(popup, EXTERNAL_ADD_ID)
            if not clicked.get("ok") or not wait_until(lambda: int(popup.evaluate(EXTERNAL_COUNT_JS)) > before, wait, tries=10):
                log("  ✗ 외부참석자 줄을 더하지 못함: " + str(clicked.get("why", "") or "줄이 생기지 않음"))
                break
        done = popup.evaluate(EXTERNAL_FILL_JS, [person.name, person.org])
        log("  %s 외부참석자: %s · %s%s" % ("✓" if done.get("ok") else "✗", person.name, person.org,
                                         "" if done.get("ok") else " — " + str(done.get("why", ""))))
        if done.get("ok"):
            added += 1
            have.add(_squash(person.name))
    return added


def record_sheet(job: card.CardJob, sheet: card.CardSheet, report: CardReport) -> None:
    """넣은 기록 — 폴더#비목 마다 결의번호와 임시저장한 결제 건. 앱을 다시 켜도 이어 넣을 수 있게."""
    from . import record
    saved = [{"name": r.name, "no": "", "course": ""} for r in report.results if r.status == "saved"]
    if not saved:
        return
    record.remember(sheet_key(job, sheet), {"summary": report.summary, "req_cnt": report.req_cnt,
                                            "amount": sum(i.amount or 0 for i in sheet.items if i.status == "saved")},
                    kind="card", people=saved)


def record_warning(job: card.CardJob, sheet: card.CardSheet) -> str:
    """결의서내역을 못 읽을 때 묻는 글 — 이 폴더 · 비목을 전에 넣은 앱 기록(18절과 같은 쓰임)."""
    from . import record
    entry = record.previous(sheet_key(job, sheet))
    if not entry:
        return ""
    saved = len(entry.get("saved") or [])
    return ("이 청구서를 전에 넣은 기록이 있습니다 — " + " / ".join(record.history_lines(entry))
            + (f" · 저장한 결제 건 {saved}건" if saved else ""))


def sheet_key(job: card.CardJob, sheet: card.CardSheet) -> str:
    """기록 열쇠 — 청구서 폴더가 있으면 그 폴더(한 기간 폴더에 같은 비목의 청구서 폴더가 둘일 수 있다), 없으면 옛 '폴더#비목'."""
    if getattr(sheet, "folder", ""):
        return f"{sheet.folder}#{sheet.code}"
    return f"{job.folder}#{sheet.code}"


def forget_sheet(job: card.CardJob, sheet: card.CardSheet) -> int:
    """이 청구서를 임시저장했다는 앱 기록을 지우고 결제 건을 다시 넣을 것으로 — ERP 에서 그 청구서를 지운 뒤 처음부터 다시 넣을 때.
    ERP 의 청구서는 앱이 지우지 않는다. 지우지 않고 다시 넣으면 그 결제 건은 미청구 카드내역에 없어(ERP 가 뺀다) 넣지 못하고 묻는다. 다시 넣을 결제 건 수."""
    from . import record
    record.forget_saved(sheet_key(job, sheet))
    sheet.req_cnt = ""
    count = 0
    for item in sheet.items:
        if item.status == "saved":
            item.status = ""
            count += 1
    return count


def restore(job: card.CardJob) -> None:
    """기록에서 결의번호 · 저장한 결제 건을 되살린다(폴더를 다시 읽은 뒤)."""
    from . import record
    for sheet in job.sheets:
        entry = record.previous(sheet_key(job, sheet)) or {}
        if entry.get("req_cnt"):
            sheet.req_cnt = str(entry["req_cnt"])
        names = {str(s.get("name", "")) for s in entry.get("saved") or [] if isinstance(s, dict)}
        for item in sheet.items:
            if item.name in names:
                item.status = "saved"
