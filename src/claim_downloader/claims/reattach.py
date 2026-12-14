"""첨부만 다시 올리기 — ERP 에 이미 있는 청구서(임시저장 · 보완요청)의 청구내역 줄마다 첨부문서를 지우고 폴더의 지금 파일을 다시 붙여 [저장].

담당자 요청(2026-10-23): "일반청구 기능과 똑같은데 이미 청구서가 있고 청구내역은 입력하지 않고 첨부문서만 첨부" — "이미 업로드 된 문서 삭제 후 현재
기준 문서로 재첨부 후 저장". 첨부문서 목록(#fileList)의 파일 이름은 기록할 것 없고 넣어야 하는 문서를 넣는다. 첨부문서 목록 옆의 '삭제' 는 앱이
눌러도 된다("네 삭제 눌러도 됩니다") — 여러 개를 한 번에 골라 한 번에 지운다("첨부문서가 여러개인 경우 여러개를 한번에 선택해서 한번에 삭제").

흐름(session.reattach_files): 그 과제의 결의서내역에서 대표적요가 같고 진행구분이 임시저장 · 보완요청인 청구서 하나 → 줄을 골라 [상세조회/변경]
(navigate.open_saved_sheet — 받기와 같은 #btnDetail) → 작성 화면(결의번호가 그것) → 청구내역 줄(○ CUR_REQ)마다 ① 줄을 다시 열어 입력 칸에 그 줄의
적요 · 청구액이 들어오면 ② 보이는 #fileList 의 보기를 모두 골라 그 옆 '삭제' → 목록이 빌 때까지 ③ attach.upload(폴더 파일) ④ [저장](form.save_draft)
⑤ 청구내역 줄 수 · 결의번호가 그대로인지(늘었으면 고친 것이 아니라 새 줄 — 멈추고 사람이 지운다).

**한 줄이 안 되면 그 줄만 다시 해 보고, 그래도 안 되면 그 줄만 '실패' 로 두고 다음 줄로 간다**(담당자 2026-12-14: 26줄 중 셋째 줄에서 멈춰
"간단한 파일 올리기 하는데 계속 멈췄다가 다시 했다가" · "사이트에서 오류가 뜰수도 있는거고" · "내가 잘못해서 오류가 뜬게 아니라면 다시 시도해보면되지" ·
"처음부터 다시해야하고"). [저장] 을 ERP 가 Database 오류로 거절하면 먼저 같은 화면에서 [저장] 을 다시 누르고(SAVE_AGAIN — 담당자가 손으로 다시 눌러
그대로 저장된 것을 따름), 그래도 안 되거나 다른 단계가 안 되면 줄마다 ROW_ATTEMPTS 번까지 줄을 새로 열어(ERP 가 저장된 값을 다시 넣는다) 처음부터.
그래도 실패한 줄은 끝에서 잠시 쉬고 한 번 더 해 본다(LAST_PASS_WAIT). 노란 띠로 묻고 기다리지 않는다(전에는 줄 다시 열기 · '삭제' · 첨부 · 청구액마다 물었다).
멈추는 것은 멈추기 · 청구내역 줄 수나 결의번호가 바뀜(새 줄로 저장 — 다른 청구서) · 작성 화면이 사라짐 · FAIL_STREAK 줄이 잇달아 실패(ERP 쪽 문제)뿐.
**저장한 줄은 기억한다**(_첨부다시올림기록.json — 결의번호 · 적요 · 이름과 파일 서명의 해시만, 사람 이름은 남기지 않는다): 다시 누르면 폴더 파일이
그대로인 줄은 '이미 올림' 으로 건너뛰고 실패한 줄 · 남은 줄만 한다. 모두 다시 올리려면 패널의 [올린 줄도 다시 올리기](Plan.redo). 값 넣기(form.fill) · 파일 넣기(set_input_files)는
여기 없다 — 첨부는 attach.py, [저장] 은 form.py 가 한다. 누르는 것: 청구내역 줄의 ○(OPEN_ROW_JS) · 첨부문서 목록 옆 '삭제'(CLICK_FILE_DELETE_JS —
#fileList 와 같은 칸 안의 글자 '삭제' 하나, 청구내역 줄의 '[삭제]'(btn_del_N) · 결의서 목록의 [삭제](btnDelete) 가 아니다) · 그리고 attach 의 '첨부' ·
[업로드], form 의 [저장]. [신청] · 줄 [삭제] · 전체 체크는 없다(tests/test_safety.py).

계획은 두 가지다. ① 명단(장학금 · 혁신인재지원금 폴더의 Job) — 넣기 전 중복 확인 띠의 [첨부만 다시 올리기] 가 쓴다(plan_for_job).
② 폴더(FOLDER, 담당자 2026-12-11 — 일반청구 ① 의 '첨부만 다시 올리기' 카드: "공통증빙, 개별증빙으로 폴더에 서류 정리" · "개별증빙은 이름,
사번or학번 등으로 구별") — 명단 엑셀 없이 공통증빙(모든 줄) · 개별증빙(사람마다) 파일만 있고, 청구서는 결의번호나 대표적요로 찾는다(plan_for_folder).
누구의 줄인지는 ERP 가 안다 — 청구내역 줄을 차례로 열어 입력 칸의 소득자(입금처) 이름 · 학번/사번(#RCV_CD) · 적요를 읽고(read_rows, 읽기만)
개별증빙 파일을 장학금과 같은 규칙(scholarship.assign_person_files — 긴 이름 먼저 · 이름이 둘이면 맨 앞 · 동명이인은 번호 · 한 사람의 여러 줄은 적요의 다른 부분(교과목))
으로 나눈다(folder_rows). 개별증빙이 없는 사람의 줄도 첨부를 지우고 공통증빙만 다시 올린다(담당자 같은 날 "첨부된게 있으면 삭제 후 새로 첨부") —
그대로 두는 줄은 누구의 줄인지 못 읽은 줄과 올릴 파일이 하나도 없는 줄뿐이다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from .. import settings
from . import attach, kinds
from .form import DB_ERROR, PICK_EL_JS, PROBE_JS, read_state, save_draft
from .payee import wait_until
from ..share_log import _DOC_WORD as DOC_WORD
from .scholarship import _LEAD_SKIP, Ask, _read_sheet

STATE_WORDS = ("임시저장", "보완")      # 결의서내역 진행구분 — 이 상태의 청구서만(담당자 2026-10-23: "임시저장이거나 보완요청이 온 상태")
# 넣기 전 중복 확인 띠(session._duplicate_check)의 셋째 단추 글 — 물음에 이 글이 들어 있으면 일반청구 화면이 그 단추를 보인다(ui/pages/claim.py)
REATTACH_CHOICE = "[첨부만 다시 올리기]"
ROW_RADIO_NAME = "CUR_REQ"             # 청구내역 줄의 ○(실측 ⑤ — '다시 열어 고치기' 로 본 라디오)
DELETE_TEXT = "삭제"                   # 첨부문서 목록(#fileList) 옆의 링크 글자(실측 14절 표: select + 링크 '첨부' '삭제' '순서변경')
FILE_LIST_ID = "fileList"
PREFIX_MIN = 20                        # 입력 칸의 적요가 청구내역 줄 글자(잘렸을 수 있음)와 같은지 볼 앞 글자 수 — sheet_check.PREFIX_MIN 과 같다
ROW_TRIES = 32                         # 줄을 열고 입력 칸이 채워지기까지 기다리는 횟수(0.25초씩 — 8초)
ROW_ATTEMPTS = 3                       # 한 줄을 해 보는 횟수 — ERP 가 [저장] 을 거절하거나 단계가 안 되면 줄을 새로 열어 다시
RETRY_WAIT = 5.0                       # 줄을 새로 열어 다시 하기 전 쉬는 초(두 번째는 두 배) — ERP 쪽 일시 오류가 풀릴 틈
# [저장] 을 ERP 가 Database 오류로 거절하면 같은 화면에서 [저장] 을 다시 누르는 횟수 · 그 전에 쉬는 초(두 번째는 두 배) — 2026-12-14 실제: 거절된 뒤
# 담당자가 손으로 [저장] 을 다시 누르자 같은 첨부 그대로 저장됐고(13:54 → 14:05 · 14:57 → 14:59), 거절된 [저장] 은 아무것도 남기지 않았다
# (다시 연 줄의 첨부가 겹치거나 비지 않았다). 줄을 새로 열어 다시 올리면 파일등록 창의 '첨부파일 저장 중 오류' 를 또 만날 수 있어 이것이 먼저다
SAVE_AGAIN = 2
SAVE_AGAIN_WAIT = 5.0
LAST_PASS_WAIT = 20                    # 끝에서 실패한 줄을 한 번 더 해 보기 전 쉬는 초 — 같은 날 26줄 중 둘이 세 번 다 안 됐다(ERP 쪽 일시 오류)
FAIL_STREAK = 4                        # 이만큼 줄이 잇달아(줄마다 ROW_ATTEMPTS 번 해 보고도) 안 되면 멈춘다 — 로그인 풀림 · 서버 오류처럼 줄 탓이 아닌 것
STOP_NOTE = "멈춤 요청"
DONE_NAME = "_첨부다시올림기록.json"    # 저장한 줄의 기억 — 다시 누르면 그 줄은 건너뛴다(해시만, 사람 이름 없음)
DONE_KEEP = 4000                       # 기억하는 줄 수(오래된 것부터 버림)

# 청구내역의 저장된 줄(글자가 있는 줄 — SHEET_ROWS_JS 와 같은 규칙) 중 n 번째의 ○ 를 누른다. 읽기만 하는 SHEET_ROWS_JS 와 줄 번호가 맞아야 한다.
OPEN_ROW_JS = """(n) => {
  const txt = e => (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').trim();
  const rows = Array.from(document.querySelectorAll('input[name=CUR_REQ]')).filter(r => {
    const t = r.closest('tr') ? txt(r.closest('tr')) : '';
    return /[가-힣A-Za-z]/.test(t) && !/조회된.*없|내역이 없|데이터가 없/.test(t); });
  const r = rows[n];
  if (!r) return {ok: false, why: '청구내역의 저장된 줄이 ' + rows.length + '개뿐'};
  if (r.disabled) return {ok: false, why: '줄의 선택 칸이 비활성'};
  r.click();
  if (!r.checked) { r.checked = true; r.dispatchEvent(new Event('change', {bubbles: true})); }
  return {ok: true, text: txt(r.closest('tr'))};
}"""

# 보이는 첨부문서 목록(#fileList)의 보기를 모두 고른다 — 담당자: 여러 개를 한 번에 골라 한 번에 지울 수 있다. 목록이 multiple 이 아니면 하나만 골라진다(selected 로 안다)
SELECT_ALL_FILES_JS = """() => {
  """ + PICK_EL_JS + """
  const el = pickEl('fileList');
  if (!el || el.tagName !== 'SELECT') return {ok: false, why: '첨부문서 목록(#fileList)이 없음', count: 0, selected: 0};
  const opts = Array.from(el.options);
  for (const o of opts) o.selected = true;
  el.dispatchEvent(new Event('change', {bubbles: true}));
  return {ok: true, count: opts.length, selected: opts.filter(o => o.selected).length,
          names: opts.map(o => (o.textContent || '').replace(/\\s+/g, ' ').trim())};
}"""

# 첨부문서 목록 옆의 '삭제' 하나 — #fileList 와 같은 칸(td · 그 위 tr · div, 다섯 단계까지)에서 글자가 정확히 '삭제' 인 보이는 것 하나일 때만.
# 청구내역 줄의 '[삭제]'(id btn_del_N, 글자도 괄호가 있다) · 결의서 목록의 [삭제](다른 프레임) · 파일등록 창의 삭제(다른 창)는 아니다.
CLICK_FILE_DELETE_JS = """() => {
  """ + PICK_EL_JS + """
  const list = pickEl('fileList');
  if (!list) return {ok: false, why: '첨부문서 목록(#fileList)이 없음'};
  const norm = s => (s || '').replace(/\\s+/g, '');
  const vis = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e);
                     return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden'; };
  let scope = list.parentElement, hits = [], seen = 0;
  for (let depth = 0; scope && depth < 5; depth++, scope = scope.parentElement) {
    const all = Array.from(scope.querySelectorAll('a, button, input[type=button], span[onclick]')).filter(e => {
      if (norm(e.textContent || e.value) !== '삭제') return false;
      if (/^btn_del/.test(e.id || '')) return false;
      const tr = e.closest('tr');
      return !(tr && tr.querySelector('input[name=CUR_REQ]'));
    });
    seen += all.length;
    const shown = all.filter(vis);
    hits = shown.filter(h => !shown.some(o => o !== h && h.contains(o)));
    if (hits.length) break;
  }
  if (hits.length !== 1) return {ok: false, why: hits.length ? "첨부문서 목록 옆에 보이는 '삭제' 가 여럿(" + hits.length + ")"
                                                              : "첨부문서 목록 옆에 보이는 '삭제' 가 없음(숨은 것 " + seen + "개)"};
  hits[0].click();
  return {ok: true};
}"""


def _squash(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


NAME_KEY = re.compile(r"[가-힣]{2,4}|\d{6,}")      # 미리 보기 묶음 이름이 사람(이름 · 학번 · 사번)으로 보이는지


# ── 계획 ───────────────────────────────────────────────────────────────
@dataclass
class RowPlan:
    index: int                 # 명단 index(일반은 0) — 화면의 학생 표 · 결과와 맞춘다
    label: str                 # 이름(강좌) · 폴더 이름
    summary: str               # 이 줄의 적요 — 청구내역 표에서 줄을 찾는 데
    files: list[str] = field(default_factory=list)
    note: str = ""
    others: tuple = ()         # 같은 명단의 다른 줄 적요 — 줄을 연 뒤 다른 사람 · 교과목 줄이 열렸는지 가린다(row_loaded)

    @property
    def names(self) -> list[str]:
        return [os.path.basename(f) for f in self.files]


ROSTER, FOLDER = "roster", "folder"


@dataclass
class Plan:
    folder: str
    kind: str
    summary: str               # 대표적요 — 결의서내역에서 청구서를 찾는 데
    project_no: str = ""
    rows: list[RowPlan] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)      # 넣기를 막는 것
    job: object = None         # 명단 청구의 Job — 청구내역 줄을 사람에게 붙일 때(sheet_check.match_rows)
    mode: str = ROSTER         # ROSTER(명단 Job) · FOLDER(공통 · 개별증빙만 — 줄은 ERP 에서 읽어 정한다)
    seq: str = ""              # 결의번호 — 적혀 있으면 대표적요 대신 이것으로 찾는다(FOLDER)
    common: list[str] = field(default_factory=list)        # FOLDER: 공통증빙(모든 줄에)
    person: list[str] = field(default_factory=list)        # FOLDER: 개별증빙(이름 · 학번 · 사번으로 그 사람의 줄에)
    person_base: str = ""      # FOLDER: 개별증빙 파일 경로를 견줄 때 뗄 앞부분(개별증빙 폴더)
    unmatched: list[str] = field(default_factory=list)     # FOLDER: ERP 를 읽은 뒤 어느 줄에도 붙지 않는 개별증빙(folder_rows)
    unmatched_why: dict = field(default_factory=dict)      # FOLDER: 그중 교과목을 몰라 붙이지 않은 파일 → 까닭(노란 띠 · 결과 창에만 — 이름이 든다)
    known_courses: list[str] = field(default_factory=list) # FOLDER: 폴더의 명단 엑셀에 적힌 교과목 — 교과목 증빙인지 가리는 데
    notes: list[str] = field(default_factory=list)         # 넣기를 막지 않는 확인할 것(미리 보기 · 확인 창)
    redo: bool = False         # 이미 올린 줄(같은 파일)도 다시 올린다 — 보통은 건너뛴다(load_done)

    @property
    def name(self) -> str:
        return os.path.basename(os.path.normpath(self.folder))

    @property
    def kind_name(self) -> str:
        return kinds.name_of(self.kind)

    def files_total(self) -> int:
        return sum(len(r.files) for r in self.rows)

    def target_text(self) -> str:
        return f"결의번호 {self.seq}" if self.seq else f"대표적요 '{self.summary}'" if self.summary else "—"

    def summary_lines(self) -> list[str]:
        project = f"ERP 과제: {self.project_no or '— (비어 있음: 마지막에 고른 과제부터, 오늘이 기간에 든 과제를 차례로 찾습니다)'}"
        if self.mode == FOLDER:
            return [f"폴더: {self.name} (첨부만 다시 올리기)",
                    f"ERP 청구서: {self.target_text()} — 진행구분이 임시저장 · 보완요청인 것", project,
                    f"공통증빙 {len(self.common)}개 → 청구내역의 모든 줄 · 개별증빙 {len(self.person)}개 → 이름 · 학번 · 사번이 맞는 줄",
                    "줄마다 첨부문서를 모두 지우고 다시 올린 뒤 [저장] — 개별증빙이 없는 사람의 줄도 지우고 공통증빙만 올립니다"
                    if self.person else "개별증빙이 없어 모든 줄의 첨부를 지우고 공통증빙만 다시 올립니다"]
        return [f"폴더: {self.name} ({self.kind_name})",
                f"대표적요: {self.summary or '—'}", project,
                f"줄 {len(self.rows)}개 · 붙일 파일 {self.files_total()}개 — 줄마다 첨부문서를 모두 지우고 다시 올린 뒤 [저장]"]


def plan_for_job(job) -> Plan:
    """명단 청구(장학금 · 혁신인재지원금) — 체크한 사람마다 공통 + 개별 파일(Job.files_for)."""
    rows = []
    summaries = [job.row_summary(i) for i in range(len(job.people))]
    for i in job.chosen():
        p = job.people[i]
        files = attach.attachable(job.files_for(i))
        label = p.name + (f" ({p.course})" if getattr(p, "course", "") else "")
        others = tuple(t for k, t in enumerate(summaries) if k != i and t and t != summaries[i])
        rows.append(RowPlan(i, label, summaries[i], files, "" if files else "올릴 파일 없음 — 건너뜀", others))
    problems = []
    same = sorted({t for t in (r.summary for r in rows) if t and sum(1 for r in rows if r.summary == t) > 1})
    if same:
        # 같은 적요의 두 줄(같은 이름 두 학생)은 청구내역에서 어느 줄이 누구 것인지 몰라, 한 사람 서류를 두 줄 모두에 붙이고 다른 사람 첨부는 지웠다(2026-11-16 검수)
        problems.append("개별 적요가 같은 줄이 둘 이상이라 어느 줄이 누구 것인지 모릅니다: " + " · ".join(same)
                        + " — 규칙 파일의 행적요에 {학번} 을 넣어 구분하거나 한 사람씩 체크해 올리세요")
    if not job.main_summary:
        problems.append("대표적요가 비어 있습니다")
    if not rows:
        problems.append("체크한 사람이 없습니다")
    elif not any(r.files for r in rows):
        problems.append("올릴 파일이 없습니다(공통 · 개별 폴더)")
    return Plan(job.folder, job.kind, job.main_summary, getattr(job, "project_no", ""), rows, problems, job=job)


def plan_for(kind: str, folder: str, job=None, project_no: str = "", folder_set=None) -> Plan:
    """명단 청구(Job) · 첨부만 다시 올리기 카드(폴더) — 카드 청구서는 결제 건마다 증빙 창이 달라 아직 없다. 일반 · 세금계산서 종류는 2026-10-28 걷어냈다."""
    if kind == kinds.REATTACH:
        return plan_for_folder(folder_set if folder_set is not None else load_folder(folder), project_no)
    if kind == kinds.CARD:
        return Plan(folder, kind, "", project_no, [], ["카드 청구서는 아직 — 결제 건마다 증빙 창이 달라 다음에 만듭니다"])
    if not kinds.uses_roster(kind) or job is None:
        return Plan(folder, kind, "", project_no, [], ["명단을 읽지 못한 폴더입니다"])
    return plan_for_job(job)


# ── 폴더(공통증빙 · 개별증빙)로 — 일반청구 ① 의 '첨부만 다시 올리기' 카드(2026-12-11) ─────────────────
SEQ_RE = re.compile(r"\s*(?:결의\s*번호\s*)?(\d{1,7})\s*번?\s*")


def split_target(target: str) -> tuple[str, str]:
    """적은 청구서 — 숫자뿐이면(앞에 '결의번호' · 뒤에 '번' 은 봐 줌) 결의번호, 아니면 대표적요. (결의번호, 대표적요)."""
    text = str(target or "").strip()
    m = SEQ_RE.fullmatch(text)
    return (m.group(1), "") if m else ("", text)


@dataclass
class FolderSet:
    """첨부만 다시 올리기 폴더 — 공통증빙 · 개별증빙 파일과 ERP 의 그 청구서(결의번호 · 대표적요)."""
    folder: str
    common: list[str] = field(default_factory=list)
    person: list[str] = field(default_factory=list)
    person_base: str = ""
    target: str = ""           # 결의번호(예: 223) 또는 대표적요 — 화면에서 고친다
    guessed: str = ""          # 짐작한 곳 — '폴더 이름' · '명단 엑셀 제목(장학금 규칙)'(비면 짐작 못 함)
    problems: list[str] = field(default_factory=list)
    known: list = field(default_factory=list)       # 폴더의 명단 엑셀에서 읽은 사람(roster.Person) — 미리 보기 묶음에만 쓴다(실제는 ERP 의 소득자)

    @property
    def name(self) -> str:
        return os.path.basename(os.path.normpath(self.folder))

    def groups(self) -> list[tuple[str, list[str]]]:
        """개별증빙을 미리 보기용으로 사람마다(TA 처럼 교과목 줄이 여럿인 학생은 교과목마다) 묶는다 — (이름표, 파일)."""
        return [(label, files) for label, files, _note in self._split()]

    def notes(self) -> list[str]:
        """넣기를 막지 않는 확인할 것 — 교과목 줄이 여럿인 학생의 개별증빙인데 어느 교과목인지 모르는 파일(붙이기 전에 묻는다)."""
        return [note for _label, _files, note in self._split() if note]

    def _split(self) -> list[tuple[str, list[str], str]]:
        """실제로 어느 줄에 붙는지는 ERP 청구내역을 읽은 뒤 정하는데(folder_rows → scholarship.assign_person_files), 미리 보기가 그와 어긋나지
        않게 같은 함수로 나눈다(담당자 2026-12-11 "미리보기랑 실제 첨부된 파일이 다릅니다").
        사람은 ERP 를 읽기 전이라 ① 폴더의 명단 엑셀(이름 · 학번 · 강좌 — known) ② 명단에 없으면 파일 이름에서 짐작한다(_file_people — '이름_학번' 짝 ·
        맨 앞의 이름 · 맨 앞의 번호, '[지원신청]' 같은 대괄호 머리말은 이름이 아님 — 담당자 2026-12-14 그림: '2026-133 [지원신청] 근로장학금
        지출자료(과목)_(이름_학번).pdf' 51개가 '지원신청]' · '지원금' 두 묶음으로만 보였다).
        명단에서 교과목 줄이 여럿인 학생은 교과목마다 — 교과목이 없는 서류는 '모든 교과목 줄', 교과목을 모르는 증빙은 따로(담당자 2026-12-14
        "ta 근로장학금은 한사람이 여러개의 교과목을 맡는 경우도 있습니다 … erp에서 교과목별로도 따로 입력하기 때문에 구분해서 증빙 업로드").
        누구 것인지 못 정한 파일은 맨 끝 한 묶음. (이름표, 파일, 확인할 것)."""
        from . import scholarship
        base = self.person_base or self.folder
        known = list(self.known)
        why: dict[str, str] = {}
        assigned, left = scholarship.assign_person_files(self.person, base, known, why=why) if known else ({}, list(self.person))
        rows_of: dict[str, set[int]] = {}
        for i, files in assigned.items():
            for path in files:
                rows_of.setdefault(path, set()).add(i)
        owner: dict[str, tuple] = {}          # 파일 → (이름, 번호, 교과목 이름표, 차례)
        for path, rows in rows_of.items():
            me = known[min(rows)]
            mine = scholarship.course_rows_of(min(rows), known)
            course, rank = "", 0
            if len(mine) > 1:
                if set(mine) <= rows:
                    course, rank = "모든 교과목 줄", len(known)
                else:
                    course, rank = " · ".join(known[i].course or f"{i + 1}번째 줄" for i in sorted(rows)), min(rows)
            owner[path] = (me.name, me.student_no, course, rank)
        for path in why:                       # 교과목 증빙인데 어느 교과목인지 모름 — 붙이기 전에 묻는다
            rel = _squash(os.path.relpath(path, base))
            hits = [p for p in known if _squash(p.name) and _squash(p.name) in rel]
            hits = [p for p in hits if p.student_no and p.student_no in rel] or hits
            if hits:
                me = max(hits, key=lambda p: len(_squash(p.name)))
                owner[path] = (me.name, me.student_no, "어느 교과목인지 모름", len(known) + 1)
        guess = [p for p in left if p not in owner]
        if guess:
            guessed = _file_people(guess, base)
            more, _left = scholarship.assign_person_files(guess, base, guessed) if guessed else ({}, guess)
            for i, files in more.items():
                for path in files:
                    owner.setdefault(path, (guessed[i].name, guessed[i].student_no, "", 0))
        first: dict[tuple, int] = {}
        out: dict[tuple, list[str]] = {}
        for n, path in enumerate(self.person):            # 폴더 차례 그대로 — 한 사람의 묶음은 붙여서, 한 파일은 한 번만
            if path not in owner:
                continue
            name, no, course, rank = owner[path]
            who = (_squash(name), no)
            first.setdefault(who, n)
            out.setdefault((who, rank, course), []).append(path)
        names = [who[0] for who in first]
        groups = []
        for (who, _rank, course), files in sorted(out.items(), key=lambda kv: (first[kv[0][0]], kv[0][1])):
            name, no = owner[files[0]][0], owner[files[0]][1]
            label = name or no
            if name and no and names.count(who[0]) > 1:   # 같은 이름이 둘이면 번호로 가른다
                label = f"{label} ({no})"
            note = ""
            if course == "어느 교과목인지 모름":
                note = (f"{label} 의 개별증빙 {len(files)}개는 교과목 이름이 명단 · ERP 적요의 교과목과 달라 어느 교과목 줄의 것인지 모릅니다 — "
                        "붙이기 전에 묻습니다(파일 이름의 교과목을 명단의 강좌명과 같게 고치고 [다시 읽기])")
            groups.append((f"{label} · {course}" if course else label, files, note))
        unknown = [p for p in self.person if p not in owner]
        if unknown:
            groups.append((UNKNOWN_GROUP, unknown, ""))
        return groups


UNKNOWN_GROUP = "누구 것인지 모름"
# 파일 이름에서 사람 짐작(미리 보기 묶음) — '[지원신청]' 같은 대괄호 머리말은 지우고, 이름 바로 옆에 학번 · 사번이 붙은 짝을 먼저 본다
_BRACKET = re.compile(r"[\[［【][^\]］】]*[\]］】]")
_NAME_NO = re.compile(r"(?<![가-힣])([가-힣]{2,}(?: [가-힣]{2,}){0,2})\s*[_\s(（]\s*(\d{6,13})(?!\d)")     # '(김성빈_202630307)' · '김철수(202400002)'
_NO_NAME = re.compile(r"(?<![\d\-])(\d{6,13})\s*[_\s)）]\s*([가-힣]{2,4})(?![가-힣])")                     # '202630307_김성빈'
_LEAD_NO = re.compile(r"\s*(\d{6,13})(?=[_\s\-(.)]|$)")                                                  # 맨 앞의 번호만('202400003_통장사본')
# 서류 낱말이 낱말 안 어디에 있어도('통장사본' · '근무일지모음') 사람 이름으로 보지 않는다 — share_log 의 _DOC_WORD 는 낱말 끝만 본다
_DOC_PART = re.compile(DOC_WORD.pattern[:-1] if DOC_WORD.pattern.endswith("$") else DOC_WORD.pattern)


def _date_like(number: str) -> bool:
    """맨 앞의 6 · 8자리 숫자가 날짜(YYMMDD · YYYYMMDD)면 사번 · 학번으로 보지 않는다 — 학번 202400003 · 사번 952130 은 날짜가 아니다."""
    import datetime
    fmt = {6: "%y%m%d", 8: "%Y%m%d"}.get(len(number))
    if not fmt:
        return False
    try:
        datetime.datetime.strptime(number, fmt)
    except ValueError:
        return False
    return True


def _clean_name(phrase: str) -> str:
    """'이름_학번' 짝의 이름 쪽 — 서류 낱말로 끝나면 이름이 아니다('신청서 202400001'), 앞에 붙은 서류 낱말은 뗀다."""
    from ..share_log import _NOT_NAMES
    words = phrase.split()
    while words and (_DOC_PART.search(words[0]) or words[0] in _NOT_NAMES):
        words = words[1:]
    if not words or _DOC_PART.search(words[-1]) or words[-1] in _NOT_NAMES:
        return ""
    return " ".join(words)


def _file_people(files: list[str], base: str) -> list:
    """명단 없이 파일 이름에서 사람을 짐작한다 — ① '이름_학번' · '학번_이름' 짝 ② 짝이 없는 파일은 경로 칸(하위 폴더 · 파일 이름) 맨 앞의 이름
    (차례 번호 '01_' 는 건너뜀 · 서류 낱말 아님) ③ 맨 앞의 학번 · 사번(날짜 꼴 아님). 짐작일 뿐이라 미리 보기 묶음에만 쓴다."""
    from ..share_log import _NOT_NAMES
    from .roster import Person
    paired: dict[str, str] = {}       # 번호 → 이름
    leads: list[str] = []
    numbers: list[str] = []
    for path in files:
        text = _BRACKET.sub(" ", os.path.splitext(os.path.relpath(path, base).replace("\\", "/"))[0])
        found = [(_clean_name(m.group(1)), m.group(2)) for m in _NAME_NO.finditer(text)]
        found += [(_clean_name(m.group(2)), m.group(1)) for m in _NO_NAME.finditer(text)]
        pairs = [(name, no) for name, no in found if name]
        if pairs:
            for name, no in pairs:
                paired.setdefault(no, name)
            continue
        loose = [no for _name, no in found if not _date_like(no)]      # 서류 낱말 옆의 번호('신청서 202400009')는 번호만으로
        if loose:
            numbers.extend(loose)
            continue
        for part in text.split("/"):
            m = _LEAD_NO.match(part)
            if m and not _date_like(m.group(1)):
                numbers.append(m.group(1))
                break
            head = _LEAD_SKIP.sub("", part.strip())
            key = re.split(r"[_\s\-(（·,]+", head)[0] if head else ""
            if NAME_KEY.fullmatch(key) and not key.isdigit() and not _DOC_PART.search(key) and key not in _NOT_NAMES:
                leads.append(key)
                break
    named = {_squash(name) for name in paired.values()}
    people = [Person(name=name, student_no=no) for no, name in paired.items()]
    people += [Person(name=name) for name in dict.fromkeys(leads) if _squash(name) not in named]
    people += [Person(name="", student_no=no) for no in dict.fromkeys(numbers) if no not in paired]
    return people


def _roster_job(folder: str):
    """폴더 바로 아래 명단 엑셀을 장학금(이름이 혁신인재면 그 규칙)으로 읽는다 — 없거나 못 읽으면 None."""
    try:
        has_excel = any(n.lower().endswith(kinds.EXCEL_SUFFIXES) and not n.startswith(("~$", ".")) for n in os.listdir(folder))
    except OSError:
        has_excel = False
    if not has_excel:
        return None
    from . import scholarship
    try:
        return scholarship.load_job(folder, kind=kinds.named_kind(folder) or kinds.SCHOLARSHIP)
    except Exception:  # noqa: BLE001 — 명단을 못 읽으면 짐작하지 않는다(사람이 적는다)
        return None


def guess_target(folder: str, job=None) -> tuple[str, str]:
    """ERP 청구서를 짐작 — 폴더 이름이 '02_…' 처럼 대표적요 꼴이면 그것, 명단 엑셀이 있으면 그 제목으로 만든 대표적요(장학금 · 혁신인재지원금 규칙).
    못 하면 ('', '') — 사람이 결의번호나 대표적요를 적는다."""
    name = os.path.basename(os.path.normpath(folder))
    if re.match(r"\d{2}_\S", name):
        return name, "폴더 이름"
    job = job if job is not None else _roster_job(folder)
    if job is not None and job.main_summary:
        return job.main_summary, f"명단 엑셀 제목({kinds.name_of(job.kind)} 규칙)"
    return "", ""


def load_folder(folder: str, target: str | None = None) -> FolderSet:
    """폴더를 읽는다 — 이름에 '공통' 이 든 하위 폴더는 공통증빙, '개별' 이 든 하위 폴더는 개별증빙(장학금 폴더와 같은 규칙 ·
    '기타' · '사용안함' 같은 폴더 · 숨은 파일은 빼고). target 을 안 주면 짐작한다(guess_target)."""
    from . import scholarship
    folder = str(folder)
    fs = FolderSet(folder)
    for d in scholarship._subdirs_with(folder, kinds.COMMON_WORD):
        fs.common.extend(scholarship._files_under(d))
    person_dirs = scholarship._subdirs_with(folder, kinds.PERSON_WORD)
    for d in person_dirs:
        fs.person.extend(scholarship._files_under(d))
    fs.person_base = person_dirs[0] if len(person_dirs) == 1 else folder
    job = _roster_job(folder)
    if job is not None:
        fs.known = [p for p in job.roster.people if p.name]
    if target is None:
        fs.target, fs.guessed = guess_target(folder, job)
    else:
        fs.target = str(target).strip()
    if not fs.common and not fs.person:
        fs.problems.append("올릴 파일이 없습니다 — 폴더 안에 이름에 '공통' 이 든 폴더(모든 줄에 붙일 서류)와 '개별' 이 든 폴더(사람마다 — 파일 이름에 "
                           "이름이나 학번 · 사번)를 만들어 서류를 넣고 [다시 읽기]")
    return fs


def plan_for_folder(fs: FolderSet, project_no: str = "") -> Plan:
    """폴더 계획 — 줄은 아직 모른다(ERP 청구내역을 읽은 뒤 folder_rows). 미리 보기 줄은 개별증빙 묶음마다(없으면 '모든 줄' 하나)."""
    seq, summary = split_target(fs.target)
    split = fs._split()
    rows = [RowPlan(i, label, "", list(fs.common) + files, note) for i, (label, files, note) in enumerate(split)]
    if not rows and fs.common:
        rows = [RowPlan(0, "청구내역의 모든 줄", "", list(fs.common))]
    problems = list(fs.problems)
    if not seq and not summary:
        problems.append("ERP 의 그 청구서를 적으세요 — 결의번호(예: 223)나 대표적요(결의서내역의 내용 그대로)")
    return Plan(fs.folder, kinds.REATTACH, summary, project_no, rows, problems, mode=FOLDER, seq=seq,
                common=list(fs.common), person=list(fs.person), person_base=fs.person_base or fs.folder,
                known_courses=[p.course for p in fs.known if getattr(p, "course", "")],
                notes=[note for _label, _files, note in split if note])


INFO_IDS = ("REQ_PTCL", "REQ_AMT", "RCV_NM", "RCV_CD", "OWNR")
FILES_MARK = " — 파일: "     # 확인할 것 글에서 파일 이름(사람 이름이 든)이 시작하는 곳 — 실행 기록에는 그 앞까지만 남긴다


@dataclass
class RowInfo:
    """청구내역 한 줄을 열어 읽은 입력 칸 — 적요 · 청구액 · 소득자(입금처) 이름 · 학번/사번(#RCV_CD) · 예금주."""
    index: int
    text: str                  # 청구내역 표의 그 줄 글자(잘렸을 수 있음)
    ok: bool = False
    why: str = ""
    ptcl: str = ""
    amount: str = ""
    name: str = ""
    number: str = ""
    owner: str = ""


def read_rows(frame, sheet_rows: list[str], wait: Callable[[float], None], log: Callable[[str], None],
              should_stop: Callable[[], bool] = lambda: False) -> list[RowInfo]:
    """청구내역 줄을 차례로 열어(○) 입력 칸을 읽는다 — 읽기만 하고 아무것도 바꾸거나 저장하지 않는다. 앞 줄이 아직 입력 칸에 남아 있으면 기다린다.
    기록에는 이름 · 번호를 남기지 않는다(줄 수만)."""
    out: list[RowInfo] = []
    prev: tuple[dict, str] | None = None
    for n, text in enumerate(sheet_rows):
        info = RowInfo(n, text)
        out.append(info)
        if should_stop():
            info.why = "멈춤 요청"
            continue
        try:
            result = frame.evaluate(OPEN_ROW_JS, n) or {}
        except Exception as error:  # noqa: BLE001
            result = {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}
        if not result.get("ok"):
            info.why = "줄의 ○ 를 누르지 못함: " + str(result.get("why", ""))
            continue
        last = prev

        def loaded(text=text, last=last) -> bool:
            if not row_loaded(frame, "", text)[0]:
                return False
            state = _state(frame, INFO_IDS)
            return last is None or state != last[0] or _squash(text) == _squash(last[1])
        if not wait_until(loaded, wait, tries=ROW_TRIES):
            info.why = row_loaded(frame, "", text)[1] or "입력 칸이 앞 줄 그대로"
            continue
        state = _state(frame, INFO_IDS)
        info.ok = True
        info.ptcl, info.amount = state["REQ_PTCL"].strip(), state["REQ_AMT"].strip()
        info.name, info.owner = state["RCV_NM"].strip(), state["OWNR"].strip()
        info.number = re.sub(r"\D", "", state["RCV_CD"])
        prev = (state, text)
    log("청구내역 %d줄을 차례로 열어 소득자(입금처) · 적요를 읽었습니다 — 읽은 줄 %d · 못 읽은 줄 %d (아무것도 바꾸지 않음)"
        % (len(sheet_rows), sum(1 for i in out if i.ok), sum(1 for i in out if not i.ok)))
    return out


def _word_cut(text: str) -> int:
    """앞부분을 낱말 가운데서 자르지 않게 — 마지막 구분 글자(밑줄 · 괄호 · 공백 …) 바로 뒤."""
    cut = 0
    for i, ch in enumerate(text):
        if re.match(r"[\W_]", ch):
            cut = i + 1
    return cut


def distinct_parts(texts: list[str]) -> list[str]:
    """한 사람의 줄 여럿 — 적요에서 줄마다 다른 부분(TA 의 교과목 등). '02_…근로장학금(홍길동_자료구조)' · '…(홍길동_자료구조실습)' →
    '자료구조' · '자료구조실습'. 줄이 하나면 ''."""
    if len(texts) < 2 or len(set(texts)) == 1:          # 줄이 하나거나 적요가 모두 같으면 가를 것이 없다
        return [""] * len(texts)
    pre = os.path.commonprefix(texts)
    cut = len(pre) if pre and re.match(r"[\W_]", pre[-1]) else _word_cut(pre)
    rev = os.path.commonprefix([t[::-1] for t in texts])[::-1]
    keep = rev
    for i, ch in enumerate(rev):                     # 뒷부분은 구분 글자부터 — '구조)' 가 같아도 ')' 만 뗀다
        if re.match(r"[\W_]", ch):
            keep = rev[i:]
            break
    else:
        keep = ""
    out = []
    for t in texts:
        end = len(t) - len(keep) if keep and len(t) - len(keep) >= cut else len(t)
        out.append(re.sub(r"^[\W_]+|[\W_]+$", "", t[cut:end]))
    return out


def folder_rows(plan: Plan, infos: list[RowInfo]) -> tuple[Plan, list[str]]:
    """ERP 에서 읽은 줄(RowInfo)로 줄마다 붙일 파일을 정한다 — 공통증빙은 모든 줄, 개별증빙은 scholarship.assign_person_files 의 규칙
    (이름이 든 파일 → 그 사람, '이은' · '이은지' 는 긴 이름, 동명이인은 파일 경로의 학번 · 사번, 이름이 없으면 학번 · 사번만으로도,
    한 사람의 여러 줄은 경로에 그 줄의 다른 부분(교과목)이 적힌 줄만 — 없으면 그 사람의 모든 줄). 개별증빙이 없는 사람의 줄은 공통증빙만.
    (줄이 정해진 계획, 확인할 것)."""
    from . import roster as roster_mod
    from . import scholarship
    keys = [(_squash(i.name or i.owner), i.number or f"#{i.index}") for i in infos]
    courses = [""] * len(infos)
    by_person: dict[tuple, list[int]] = {}
    for k, key in enumerate(keys):
        if infos[k].ok and key[0]:
            by_person.setdefault(key, []).append(k)
    for rows in by_person.values():
        for k, part in zip(rows, distinct_parts([infos[k].ptcl for k in rows])):
            courses[k] = part
    people = [roster_mod.Person(name=(i.name or i.owner) if i.ok else "", student_no=i.number if i.ok else "", course=courses[k])
              for k, i in enumerate(infos)]
    why: dict[str, str] = {}
    assigned, unmatched = (scholarship.assign_person_files(plan.person, plan.person_base or plan.folder, people, plan.known_courses, why=why)
                           if plan.person else ({}, []))
    texts = [i.ptcl for i in infos]
    labels = [(p.name or f"{k + 1}번째 줄") + (f" ({courses[k]})" if courses[k] else "") for k, p in enumerate(people)]
    labels = [label + (f" · {k + 1}번째 줄" if labels.count(label) > 1 and "번째 줄" not in label else "") for k, label in enumerate(labels)]
    rows: list[RowPlan] = []
    for k, info in enumerate(infos):
        label = labels[k]
        others = tuple(t for j, t in enumerate(texts) if j != k and t and t != info.ptcl)
        if not info.ok:
            rows.append(RowPlan(k, f"{k + 1}번째 줄", "", [], "줄을 열지 못해 누구의 줄인지 모름 — 그대로 둠(" + info.why + ")", others))
            continue
        mine = assigned.get(k, [])
        files = list(plan.common) + list(mine)
        if not files:                                # 올릴 것이 하나도 없으면 지우기만 하게 되므로 그 줄은 그대로
            rows.append(RowPlan(k, label, info.ptcl, [], "공통증빙도 이 줄의 개별증빙도 없어 그대로 둠", others))
            continue
        # 개별증빙이 없는 사람의 줄도 첨부를 지우고 공통증빙만 다시 올린다(담당자 2026-12-11 "첨부된게 있으면 삭제 후 새로 첨부")
        note = "개별증빙에 이 줄(이름 · 학번 · 사번)의 서류가 없어 공통증빙만 다시 올림" if plan.person and not mine else ""
        rows.append(RowPlan(k, label, info.ptcl, files, note, others))
    notes = []
    base = plan.person_base or plan.folder
    courseless = [f for f in unmatched if f in why]
    nobody = [f for f in unmatched if f not in why]
    if courseless:
        # 교과목 줄이 여럿인 사람(TA)의 교과목 증빙인데 어느 교과목인지 모름 — 아무 줄에나 붙이면 다른 과목 줄에 들어간다(담당자 2026-12-14)
        names = ", ".join(f"{os.path.relpath(f, base)} ({why[f]})" for f in courseless[:8]) + (" …" if len(courseless) > 8 else "")
        notes.append(f"교과목 줄이 여럿인 사람의 개별증빙 {len(courseless)}개는 어느 교과목 줄의 것인지 몰라 붙이지 않았습니다"
                     "(파일 이름의 교과목을 ERP 적요의 교과목과 같게 고치세요)" + FILES_MARK + names)
    if nobody:
        names = ", ".join(os.path.relpath(f, base) for f in nobody[:8]) + (" …" if len(nobody) > 8 else "")
        notes.append(f"어느 줄의 것인지 모르는 개별증빙 {len(nobody)}개는 붙이지 않았습니다(파일 이름에 그 사람의 이름이나 학번 · 사번을 넣으세요)"
                     + FILES_MARK + names)
    common_only = [r for r in rows if r.files and r.note.startswith("개별증빙에")]
    if common_only:
        notes.append(f"개별증빙에 서류가 없는 줄 {len(common_only)}개는 첨부를 지우고 공통증빙만 다시 올렸습니다"
                     "(그 사람의 서류가 있으면 파일 이름에 이름이나 학번 · 사번을 넣고 다시 하세요)")
    left = [r for r in rows if not r.files and r.note.startswith("공통증빙도")]
    if left:
        notes.append(f"공통증빙도 개별증빙도 없는 줄 {len(left)}개는 첨부를 지우지 않고 그대로 두었습니다")
    return replace(plan, rows=rows, unmatched=list(unmatched), unmatched_why=dict(why)), notes


# ── 결과 ───────────────────────────────────────────────────────────────
@dataclass
class RowResult:
    index: int
    label: str
    status: str = "planned"            # planned · saved · done(이미 올림) · skipped · failed · stopped · waiting
    note: str = ""
    sheet_row: int = -1                # 청구내역 줄 번호(0부터)
    removed: int = 0
    uploaded: int = 0
    files: list[str] = field(default_factory=list)
    detail: list[str] = field(default_factory=list)
    review: list[str] = field(default_factory=list)   # [신청] 전에 확인할 것(사람이 대신 한 단계)

    @property
    def label_text(self) -> str:
        return {"planned": "할 것", "saved": "저장", "done": "이미 올림", "skipped": "건너뜀", "failed": "실패", "stopped": "멈춤",
                "waiting": "대기", "erp": "넣는 중"}.get(self.status, self.status)


@dataclass
class ReattachReport:
    dry_run: bool
    plan: Plan | None = None
    results: list[RowResult] = field(default_factory=list)
    blocked: str = ""
    stopped: bool = False
    req_cnt: str = ""
    state: str = ""
    messages: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)      # 줄에 붙지 않은 확인할 것(어느 줄 것인지 모르는 개별증빙 등 — FOLDER)

    @property
    def saved(self) -> int:
        return sum(1 for r in self.results if r.status == "saved")

    @property
    def already(self) -> int:
        """전에 올려 이번에는 건너뛴 줄(폴더 파일이 그대로)."""
        return sum(1 for r in self.results if r.status == "done")

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if r.status == "failed")

    def review_items(self) -> list[str]:
        return [f"{r.label}: {item}" for r in self.results for item in r.review]

    def lines(self) -> list[str]:
        name = self.plan.name if self.plan is not None else "?"
        if self.dry_run:
            out = [f"첨부만 다시 올리기 — 미리 보기 (ERP 에 넣지 않음): {name}"]
        else:
            out = [f"첨부만 다시 올리기 결과: {name} — 저장 {self.saved}/{len(self.results)}줄"
                   + (f" · 이미 올림 {self.already}줄" if self.already else "") + (f" · 실패 {self.failed}줄" if self.failed else "")
                   + (f" · 결의번호 {self.req_cnt}" if self.req_cnt else "") + (f" ({self.state})" if self.state else "")
                   + (" · 멈춤" if self.stopped else "")]
        if self.blocked:
            out.append("✗ " + self.blocked)
        for r in self.results:
            out.append(f"{r.label_text} {r.label}" + (f" — 청구내역 {r.sheet_row + 1}번째 줄" if r.sheet_row >= 0 else "")
                       + f" · 파일 {len(r.files)}개" + (f" · 지움 {r.removed} · 올림 {r.uploaded}" if r.status == "saved" else "")
                       + (f" — {r.note}" if r.note else ""))
        review = self.review_items()
        if review:
            out.append("신청 전 확인할 것:")
            out.extend("  · " + item for item in review)
        for note in self.notes:
            out.append("확인: " + note)
        if not self.dry_run and (self.failed or self.stopped):
            out.append(RERUN_NOTE)
        if not self.dry_run:
            out.append("ERP 에서 청구내역의 첨부를 검토하고 [신청] 은 직접 누르세요 — 앱은 누르지 않습니다")
        return out


RERUN_NOTE = ("[첨부만 다시 올리기] 를 다시 누르면 이미 올린 줄(폴더 파일이 그대로)은 건너뛰고 실패한 줄 · 남은 줄만 합니다 — "
              "처음부터 다시 할 것 없습니다")


# ── 저장한 줄의 기억 — 다시 누르면 건너뛴다 ────────────────────────────
def _digest(*parts) -> str:
    return hashlib.sha1("\x1f".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:24]


def _done_path():
    return settings.data_dir() / DONE_NAME


def _done_all() -> dict:
    try:
        data = json.loads(_done_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _folder_key(folder) -> str:
    return _digest(os.path.normcase(os.path.abspath(str(folder or ""))))


def row_key(req_cnt: str, rp: RowPlan) -> str:
    """청구서(결의번호) · 줄(적요 · 이름)마다 하나 — 적요 · 이름에 사람 이름이 들어 해시로만 둔다."""
    return _digest(_squash(req_cnt), _squash(rp.summary), _squash(rp.label))


def files_sig(files) -> str:
    """올릴 파일들(차례 · 이름 · 크기 · 고친 때) — 폴더 파일을 바꾸면 달라져 그 줄을 다시 올린다."""
    parts = []
    for path in files:
        try:
            st = os.stat(path)
            parts.append(f"{os.path.basename(path)}|{st.st_size}|{int(st.st_mtime)}")
        except OSError:
            parts.append(f"{os.path.basename(path)}|?")
    return _digest(*parts)


def load_done(folder) -> dict:
    """이 폴더에서 저장한 줄 {row_key: {sig, when}}."""
    entry = _done_all().get(_folder_key(folder))
    return entry if isinstance(entry, dict) else {}


def remember_done(folder, key: str, sig: str) -> None:
    data = _done_all()
    entry = data.get(_folder_key(folder))
    entry = entry if isinstance(entry, dict) else {}
    entry[key] = {"sig": sig, "when": time.strftime("%m-%d %H:%M")}
    data[_folder_key(folder)] = entry
    # 오래된 것부터 버린다 — 폴더마다 몇십 줄이라 작다
    total = sum(len(v) for v in data.values() if isinstance(v, dict))
    while total > DONE_KEEP and len(data) > 1:
        oldest = next(k for k in data if k != _folder_key(folder))
        total -= len(data.pop(oldest) or {})
    path = _done_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(temp, path)
    except OSError:
        pass              # 기억을 못 남겨도 올리기는 된 것 — 다음에 그 줄을 한 번 더 올릴 뿐


# ── 실행 ───────────────────────────────────────────────────────────────
def match_rows(plan: Plan, sheet_rows: list[str]) -> dict[int, list[int]]:
    """계획의 줄(index 가 아니라 rows 의 차례 k)마다 청구내역 줄 번호들 — sheet_check 의 맞추기(개별 적요 · 잘렸으면 이름).
    계획은 명단 청구뿐이다(일반 · 세금계산서 한 줄 계획은 2026-10-28 그 종류와 함께 걷어냈다)."""
    if plan.job is None:
        return {k: [] for k in range(len(plan.rows))}
    from . import sheet_check
    hits, _strangers, _named = sheet_check.match_rows(plan.job, sheet_rows)
    return {k: list(hits.get(rp.index, [])) for k, rp in enumerate(plan.rows)}


def _state(frame, ids) -> dict:
    state = read_state(frame, list(ids))
    return {k: str((state.get(k) or {}).get("value", "") or "") for k in ids}


def row_loaded(frame, summary: str, sheet_text: str, others: tuple = ()) -> tuple[bool, str]:
    """줄을 다시 연 뒤 — 입력 칸의 적요가 계획의 적요(또는 그 줄의 글자)와 같고 청구액이 있으면 열린 것.
    입력 칸의 적요가 같은 명단의 **다른** 줄 적요와 같으면 다른 줄이 열린 것 — 잘린 표 글자의 앞부분과 이어진다고 통과시키면 TA 교과목 줄끼리
    증빙이 엇갈려 붙었다(2026-11-16 검수, 2026-10-26 보완요청과 같은 사고)."""
    st = _state(frame, ["REQ_PTCL", "REQ_AMT"])
    ptcl = _squash(st["REQ_PTCL"])
    if not ptcl:
        return False, "입력 칸의 적요가 비어 있음"
    want = _squash(summary)
    same = want == ptcl or (bool(want) and (want in ptcl or ptcl in want))
    if not want == ptcl and any(_squash(o) == ptcl for o in others):
        return False, f"입력 칸에 다른 줄이 열림('{st['REQ_PTCL'][:40]}')"
    # 계획의 적요와 다르면 그 줄의 글자와 이어지는지 — 통째로 있거나 '앞부분 + …' 으로 잘린 채라도 있어야 한다(sheet_check.visible_prefix).
    # 앞 글자 몇 개만 견주면 같은 청구서의 모든 줄이 대표적요를 나눠 가져 어느 줄을 열었어도 통과했다(담당자 실제 2026-10-26: TA 교과목 줄이 섞임)
    from .sheet_check import visible_prefix
    shown = visible_prefix(_squash(sheet_text), ptcl)
    if not same and not (shown == len(ptcl) or shown >= PREFIX_MIN):
        return False, f"입력 칸의 적요 '{st['REQ_PTCL'][:40]}' 가 이 줄과 다름"
    if not _squash(st["REQ_AMT"]).strip("0,"):
        return False, "입력 칸의 청구액이 비어 있음"
    return True, ""


def open_row(frame, n: int, summary: str, sheet_text: str, wait: Callable[[float], None], log: Callable[[str], None],
             others: tuple = ()) -> tuple[bool, str]:
    """청구내역 n 번째 줄의 ○ 를 눌러 입력 칸에 그 줄이 들어올 때까지(실측 전 — 안 되면 부르는 쪽이 사람에게 묻는다)."""
    try:
        result = frame.evaluate(OPEN_ROW_JS, n) or {}
    except Exception as error:  # noqa: BLE001
        result = {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}
    if not result.get("ok"):
        return False, "줄의 ○ 를 누르지 못함: " + str(result.get("why", ""))
    log("청구내역 %d번째 줄의 ○ 를 눌렀습니다" % (n + 1))
    wait_until(lambda: row_loaded(frame, summary, sheet_text, others)[0], wait, tries=ROW_TRIES)
    return row_loaded(frame, summary, sheet_text, others)


def clear_files(frame, wait: Callable[[float], None], log: Callable[[str], None]) -> tuple[bool, int, str]:
    """보이는 첨부문서 목록을 비운다 — 보기를 모두 골라 '삭제'(확인 창은 부르는 쪽의 처리기가 [확인]). 목록이 한 개씩만 골라지면 되풀이한다.
    (됐는지, 지운 수, 까닭)."""
    removed = 0
    for _ in range(40):
        count = attach.file_count(frame)
        if count == 0:
            return True, removed, ""
        try:
            picked = frame.evaluate(SELECT_ALL_FILES_JS) or {}
        except Exception as error:  # noqa: BLE001
            return False, removed, str(error).splitlines()[0][:80] if str(error) else "목록을 읽지 못함"
        if not picked.get("ok"):
            return False, removed, str(picked.get("why", ""))
        chosen = int(picked.get("selected") or 0)
        if chosen <= 0:
            return False, removed, "첨부문서 목록의 보기를 고르지 못함"
        try:
            clicked = frame.evaluate(CLICK_FILE_DELETE_JS) or {}
        except Exception as error:  # noqa: BLE001
            clicked = {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}
        if not clicked.get("ok"):
            return False, removed, str(clicked.get("why", ""))
        log("첨부문서 %d개(목록 %d개)를 골라 '삭제' 를 눌렀습니다" % (chosen, count))
        if not wait_until(lambda: attach.file_count(frame) < count, wait, tries=ROW_TRIES):
            return False, removed, "'삭제' 를 눌렀지만 첨부문서 목록이 줄지 않음(%d개)" % count
        removed += count - attach.file_count(frame)
    return False, removed, "첨부문서 목록이 다 비지 않음"


def _reattach_row(page, frame, rp: RowPlan, res: RowResult, sheet_index: int, sheet_text: str, log, wait,
                  messages: list[str]) -> tuple[bool, str]:
    """한 줄을 한 번 — ① 줄 다시 열기 ② 첨부문서 지우기 ③ 올리기 ④ [저장]. 안 되면 (False, 까닭) — 다시 할지는 부르는 쪽(_try_row)이 정한다.
    사람에게 묻지 않는다(담당자 2026-12-14 "그걸또 멈췄다가"). 청구내역 값은 넣지 않는다."""
    res.sheet_row = sheet_index
    res.removed = res.uploaded = 0
    # ① 줄 다시 열기 — ERP 가 저장된 그 줄의 값 · 첨부를 입력 칸에 넣는다(다시 할 때도 이것으로 앞 시도의 저장 안 된 입력을 버린다)
    ok, why = open_row(frame, sheet_index, rp.summary, sheet_text, wait, log, rp.others)
    if not ok:
        return False, "줄 다시 열기: " + why
    res.detail.append("✓ 청구내역 %d번째 줄 다시 열림" % (sheet_index + 1))
    loaded = _state(frame, ["REQ_AMT", "REQ_PTCL"])
    loaded_amt = loaded.get("REQ_AMT", "")
    # ② 첨부문서 비우기
    if attach.file_count(frame):
        ok, removed, why = clear_files(frame, wait, log)
        res.removed = removed
        if not ok:
            return False, "첨부문서 지우기: " + why
        res.detail.append("✓ 첨부문서 %d개 지움" % res.removed)
    else:
        res.detail.append("첨부문서 없음 — 지울 것 없음")
    # ③ 올리기 — attach.py(한 개씩 넣고 [업로드])
    up = attach.upload(page, frame, rp.files, log, wait, messages)
    res.detail.extend(up.lines())
    if up.renamed:
        res.review.append(up.review())
    if not up.ok:
        return False, "첨부 올리기: " + (up.note or "올리지 못함")
    res.uploaded = up.uploaded
    # 담당자 그림(2026-10-23): 첨부문서를 '삭제' 한 뒤 청구액 칸이 비어 보였다. 이 기능은 청구내역 값을 넣지 않으므로(담당자 "청구내역은 입력하지 않고
    # 첨부문서만") 앱이 채우지 않는다 — 비었으면 이 시도는 안 된 것으로 보고 줄을 새로 열어 다시 한다
    now_amt = _state(frame, ["REQ_AMT"]).get("REQ_AMT", "")
    if loaded_amt.strip("0, ") and not now_amt.strip("0, "):
        return False, f"첨부를 다시 올린 뒤 청구액 칸이 비어 있음(줄을 열 때는 {loaded_amt})"
    # ④ [저장] — 수정 저장. 앞 줄의 알림이 남아 있으면 이 줄 저장이 끝난 것으로 보이므로 비운다(scholarship 과 같다)
    messages.clear()
    save = save_draft(frame, log, messages, wait)
    for again in range(1, SAVE_AGAIN + 1):
        if save.ok or not any(DB_ERROR.search(m) for m in save.messages):
            break
        # 같은 화면에서 다시 누른다 — 입력 칸이 아직 이 줄(적요)이고 올린 첨부가 그대로일 때만. 화면이 바뀌었으면 줄을 새로 연다(_try_row)
        now = _state(frame, ["REQ_PTCL"]).get("REQ_PTCL", "")
        if _squash(now) != _squash(loaded.get("REQ_PTCL", "")) or attach.file_count(frame) != res.uploaded:
            log("  [저장] 이 Database 오류로 거절된 뒤 입력 칸이 바뀌어 같은 화면에서 다시 누르지 않습니다")
            break
        pause = SAVE_AGAIN_WAIT * again
        log("  [저장] 을 ERP 가 Database 오류로 거절해 %d초 뒤 같은 화면에서 [저장] 을 다시 누릅니다(%d/%d)" % (pause, again, SAVE_AGAIN))
        wait(pause)
        messages.clear()
        save = save_draft(frame, log, messages, wait)
        if save.ok:
            res.detail.append(f"[저장] 을 {again + 1}번째 눌러 저장됨 — 앞의 [저장] 은 ERP 가 Database 오류로 거절")
    res.detail.extend(save.lines()[:3])
    if not save.ok:
        return False, "[저장]: " + (save.note or " / ".join(save.messages) or "화면이 바뀌지 않음")
    return True, ""


def _sheet_changed(frame, count_before: int, first_cnt: str) -> tuple[str, list[str]]:
    """청구내역 줄 수 · 결의번호가 그대로인지 — 늘었으면 고친 것이 아니라 새 줄로 저장된 것(사람이 지운다, 앱은 줄의 [삭제] 를 누르지 않는다).
    (바뀐 까닭 — 그대로면 빈 글, 지금 줄들)."""
    now_cnt, rows_now, _a = _read_sheet(frame)
    if len(rows_now) != count_before:
        return ("청구내역 줄이 %d → %d 로 바뀌었습니다 — 고친 것이 아니라 새 줄로 저장된 듯합니다. ERP 에서 늘어난 줄을 지우세요"
                "(앱은 줄의 [삭제] 를 누르지 않습니다)" % (count_before, len(rows_now))), rows_now
    if first_cnt and now_cnt and now_cnt != first_cnt:
        return f"결의번호가 {first_cnt} → {now_cnt} 로 바뀌었습니다 — 다른 청구서에 저장된 듯합니다", rows_now
    return "", rows_now


def _try_row(page, frame, rp: RowPlan, res: RowResult, target: int, sheet_rows: list[str], count_before: int, first_cnt: str,
             log, wait, messages: list[str], should_stop) -> tuple[bool, str, bool, list[str]]:
    """한 줄을 ROW_ATTEMPTS 번까지 — (됐는지, 까닭, 여기서 멈춰야 하는지, 지금 청구내역 줄).
    다시 할 때는 남은 파일등록 창을 닫고 잠시 쉰 뒤 줄을 새로 연다(같은 화면의 [저장] 다시 누르기는 _reattach_row 안에서 먼저 한다).
    멈춰야 하는 것: 멈추기 · 작성 화면이 사라짐 · 줄 수 · 결의번호가 바뀜 — 계속하면 다른 줄 · 다른 청구서를 건드릴 수 있다."""
    why, first_why = "", ""
    base_review = list(res.review)
    for attempt in range(1, ROW_ATTEMPTS + 1):
        if attempt > 1:
            if should_stop():
                return False, STOP_NOTE, True, sheet_rows
            res.review[:] = base_review          # 앞 시도의 확인할 것(줄인 이름 등)은 버리고 이번 시도의 것만
            res.detail.append(f"— 다시 해 봄 ({attempt}/{ROW_ATTEMPTS}번째)")
            attach.close_popup(page, log)
            wait(RETRY_WAIT * (attempt - 1))
        if not wait_until(lambda: frame.evaluate(PROBE_JS) is True, wait, tries=40):
            return False, "작성 화면이 다시 뜨지 않음 — ERP 화면이 바뀐 듯합니다(로그인 풀림 등)", True, sheet_rows
        if attempt > 1:
            # 앞 시도의 [저장] 이 거절됐어도 새 줄이 생겼거나 다른 청구서가 됐으면 다시 하지 않는다
            changed, rows_now = _sheet_changed(frame, count_before, first_cnt)
            if changed:
                return False, changed, True, sheet_rows
            sheet_rows = rows_now
        ok, why = _reattach_row(page, frame, rp, res, target, sheet_rows[target], log, wait, messages)
        if ok:
            wait_until(lambda: frame.evaluate(PROBE_JS) is True, wait, tries=40)
            changed, rows_now = _sheet_changed(frame, count_before, first_cnt)
            if changed:
                return False, changed, True, sheet_rows
            if attempt > 1:
                res.review.append(f"{attempt}번째 시도에서 저장됨 — 앞 시도: {first_why}")
            return True, "", False, rows_now
        if attempt == 1:
            first_why = why
        last = attempt == ROW_ATTEMPTS
        log("  %s — %d번째 시도 안 됨: %s%s" % (rp.label, attempt, why, "" if last else " — 줄을 새로 열어 다시 합니다"))
    return False, f"{why} ({ROW_ATTEMPTS}번 해 봄)", False, sheet_rows


def _row_targets(page, frame, rp: RowPlan, res: RowResult, targets: list[int], sheet_rows: list[str], count_before: int, first_cnt: str,
                 log, wait, messages: list[str], should_stop) -> tuple[bool, str, bool, list[str]]:
    """계획의 한 줄을 청구내역의 맞는 줄마다(보통 하나) — 하나라도 안 되면 거기서. (됐는지, 까닭, 멈춰야 하는지, 지금 청구내역 줄)."""
    ok, why, halt = True, "", False
    for target in targets:
        ok, why, halt, sheet_rows = _try_row(page, frame, rp, res, target, sheet_rows, count_before, first_cnt, log, wait, messages,
                                             should_stop)
        if not ok:
            break
    return ok, why, halt, sheet_rows


def _go_without(plan: Plan, ask: Ask, log: Callable[[str], None]) -> bool:
    """어느 줄에도 붙지 않는 개별증빙이 있으면 지우기 전에 묻는다 — 이어 가면 그 사람 줄의 옛 첨부가 지워지고 이 파일 없이 올라간다
    (담당자 2026-12-11: 이름이 둘 든 출장신청서가 붙지 않은 채 옛 첨부가 지워졌다). 파일 이름(사람 이름이 든)은 노란 띠에만, 기록에는 수만."""
    base = plan.person_base or plan.folder
    why = plan.unmatched_why or {}
    names = "\n".join("  · " + os.path.relpath(f, base) + (f" — {why[f]}" if f in why else "") for f in plan.unmatched[:10]) \
        + ("\n  …" if len(plan.unmatched) > 10 else "")
    courseless = sum(1 for f in plan.unmatched if f in why)
    log(f"개별증빙 {len(plan.unmatched)}개가 어느 줄의 것인지 몰라 묻습니다(그중 교과목을 몰라서 {courseless}개) — 아직 ERP 에서 아무것도 바꾸지 않았습니다")
    cause = ("파일 이름에 청구내역 소득자의 이름 · 학번 · 사번이 없거나, 두 사람이 들어 있거나, 교과목 줄이 여럿인 사람(TA)의 증빙인데 "
             "파일의 교과목이 ERP 적요의 교과목과 다릅니다" if courseless else
             "파일 이름에 청구내역 소득자의 이름 · 학번 · 사번이 없거나, 두 사람이 들어 있습니다")
    fix = ("파일 이름 맨 앞에 그 사람의 이름(또는 학번 · 사번)을 두거나 교과목을 ERP 적요와 같게 고치고" if courseless else
           "파일 이름 맨 앞에 그 사람의 이름(또는 학번 · 사번)을 두고")
    return bool(ask(f"개별증빙 {len(plan.unmatched)}개가 어느 청구내역 줄의 것인지 모릅니다 — {cause}:\n{names}\n\n"
                    "아직 ERP 에서 아무것도 바꾸지 않았습니다. 이어 가면 줄마다 옛 첨부를 지우고 이 파일 없이 올립니다.\n"
                    f"[멈추기] 뒤 {fix} 다시 하거나, 이 파일 없이 올리려면 [계속]."))


def run(page, frame, plan: Plan, log: Callable[[str], None], ask: Ask | None = None, wait: Callable[[float], None] = time.sleep,
        messages: list[str] | None = None, should_stop: Callable[[], bool] = lambda: False, on_row=None,
        dry_run: bool = True, req_cnt: str = "", state: str = "") -> ReattachReport:
    """계획의 줄마다 첨부를 지우고 다시 올려 [저장]. page · frame 은 그 청구서의 작성 화면(navigate.open_saved_sheet). dry_run 이면 계획만.
    on_row(index, status, note) 는 줄마다 화면에. 한 줄이 안 되면 다시 해 보고(_try_row) 그래도 안 되면 그 줄만 '실패' 로 두고 다음 줄로.
    ask 는 시작 전 한 번 — 어느 줄에도 붙지 않는 개별증빙이 있을 때(_go_without, 아직 아무것도 바꾸지 않았을 때). False 면 [멈추기]."""
    ask = ask or (lambda _m: False)
    on_row = on_row or (lambda _i, _s, _n: None)
    messages = messages if messages is not None else []
    report = ReattachReport(dry_run=dry_run, plan=plan, req_cnt=req_cnt, state=state, messages=messages)
    report.results = [RowResult(rp.index, rp.label, files=list(rp.files), note=rp.note,
                                status="skipped" if not rp.files else "planned") for rp in plan.rows]
    if dry_run or page is None or frame is None:
        return report
    log("첨부만 다시 올리기 시작: %s — %d줄 · 파일 %d개%s" % (plan.name, len(plan.rows), plan.files_total(),
                                                        f" · 결의번호 {req_cnt}({state})" if req_cnt else ""))
    if not wait_until(lambda: frame.evaluate(PROBE_JS) is True, wait, tries=40):
        report.blocked = "작성 화면이 뜨지 않았습니다"
        log(report.blocked)
        return report
    first_cnt, sheet_rows, _appr = _read_sheet(frame)
    if not sheet_rows:
        report.blocked = "작성 화면의 청구내역에 저장된 줄이 없습니다 — 첨부를 다시 올릴 줄이 없습니다"
        log(report.blocked)
        return report
    if plan.mode == FOLDER:
        # 공통 · 개별증빙 폴더 — 줄마다 누구의 것인지는 청구내역 줄을 열어 읽은 소득자로 정한다(읽기만, 저장 없음)
        infos = read_rows(frame, sheet_rows, wait, log, should_stop)
        if should_stop():
            report.stopped = True
            report.blocked = "멈춤 요청 — 청구내역을 읽는 중에 멈췄습니다(아무것도 바꾸지 않았습니다)"
            log(report.blocked)
            return report
        plan, notes = folder_rows(plan, infos)
        report.plan, report.notes = plan, notes
        for note in notes:
            log("확인: " + note.split(FILES_MARK)[0])         # 파일 이름은 결과 창에만 — 기록에 사람 이름이 남지 않게
        report.results = [RowResult(rp.index, rp.label, files=list(rp.files), note=rp.note,
                                    status="skipped" if not rp.files else "planned") for rp in plan.rows]
        # 바꿀 줄이 있을 때만 묻는다 — 줄을 하나도 못 읽었으면 어차피 아무것도 지우지 않는다
        if plan.unmatched and any(rp.files for rp in plan.rows) and not _go_without(plan, ask, log):
            report.stopped = True
            report.blocked = (f"멈춤 — 개별증빙 {len(plan.unmatched)}개가 어느 줄의 것인지 몰라 ERP 에서 아무것도 바꾸지 않았습니다. "
                              "파일 이름 맨 앞에 그 사람의 이름(또는 학번 · 사번)을 두고"
                              + (" · TA 교과목 증빙이면 파일의 교과목을 ERP 적요의 교과목과 같게 고치고" if plan.unmatched_why else "")
                              + " 다시 하세요")
            for res in report.results:
                if res.status == "planned":
                    res.status = "waiting"
            log(report.blocked)
            return report
        hits = {k: [rp.index] for k, rp in enumerate(plan.rows) if rp.files}
    else:
        hits = match_rows(plan, sheet_rows)
    log("청구내역 %d줄 — 계획 %d줄 중 맞춘 것 %d줄" % (len(sheet_rows), len(plan.rows), sum(1 for k in hits if hits[k])))
    count_before = len(sheet_rows)
    cnt = req_cnt or first_cnt
    done = {} if plan.redo else load_done(plan.folder)
    streak = 0
    later: list[tuple[int, list[int], str, str]] = []     # 끝에서 한 번 더 해 볼 줄 — (줄, 청구내역 줄들, 기억 열쇠, 파일 서명)
    review_at: dict[int, list[str]] = {}                   # 줄마다 처음 해 보기 전의 확인할 것 — 한 번 더 할 때 앞 시도의 것을 버린다
    for k, (rp, res) in enumerate(zip(plan.rows, report.results)):
        if should_stop():
            res.status, res.note = "stopped", STOP_NOTE
            report.stopped = True
            on_row(rp.index, "stopped", res.note)
            break
        if not rp.files:
            on_row(rp.index, "skipped", res.note)
            if plan.mode == FOLDER:                  # 이름 없이 줄 번호만 — 그 줄의 첨부는 그대로 둔다
                log("청구내역 %d번째 줄 — %s" % (rp.index + 1, res.note))
            continue
        targets = hits.get(k, [])
        if not targets:
            res.status, res.note = "skipped", "청구내역에 이 줄(적요)이 없음"
            on_row(rp.index, "skipped", res.note)
            log("%s — %s" % (rp.label, res.note))
            continue
        key, sig = row_key(cnt, rp), files_sig(rp.files)
        before = done.get(key) if isinstance(done.get(key), dict) else None
        if before and before.get("sig") == sig:
            # 앞에서 이 줄을 이 파일들로 저장했다 — 다시 누를 때 처음부터 하지 않게(담당자 2026-12-14 "처음부터 다시해야하고")
            res.status, res.note = "done", f"이미 올림({before.get('when', '')}) — 폴더 파일이 그대로라 건너뜀"
            res.sheet_row = targets[0]
            on_row(rp.index, "done", res.note)
            log("%s — 이미 올린 줄이라 건너뜁니다(%s · 폴더 파일 그대로)" % (rp.label, before.get("when", "")))
            continue
        if len(targets) > 1:
            res.note = "청구내역에 같은 적요 줄이 %d개 — 모두에 붙임" % len(targets)
        on_row(rp.index, "erp", "")
        log("── %s (청구내역 %s번째 줄 · 파일 %d개)" % (rp.label, " · ".join(str(t + 1) for t in targets), len(rp.files)))
        review_at[k] = list(res.review)
        ok, why, halt, sheet_rows = _row_targets(page, frame, rp, res, targets, sheet_rows, count_before, first_cnt, log, wait, messages,
                                                 should_stop)
        if ok:
            res.status = "saved"
            streak = 0
            remember_done(plan.folder, key, sig)
            on_row(rp.index, "saved", res.note)
            log("✓ %s — 지움 %d · 올림 %d · [저장]" % (rp.label, res.removed, res.uploaded))
            continue
        res.status = "stopped" if why == STOP_NOTE else "failed"
        res.note = why
        on_row(rp.index, res.status, why)
        log("✗ %s — %s" % (rp.label, why))
        if halt:
            report.stopped = True
            break
        later.append((k, targets, key, sig))
        streak += 1
        if streak >= FAIL_STREAK:
            report.stopped = True
            report.notes.append(f"줄 {streak}개가 잇달아 안 돼 멈췄습니다 — 줄 탓이 아니라 ERP 쪽 문제(로그인 풀림 · 서버 오류)로 보입니다. "
                                "ERP 화면을 확인하고 잠시 뒤 다시 누르면 올린 줄은 건너뛰고 남은 줄만 합니다")
            log("줄 %d개가 잇달아 안 돼 멈춥니다 — ERP 쪽 문제로 보입니다" % streak)
            break
        log("  이 줄은 '실패' 로 두고 다음 줄로 갑니다 — 끝에서 한 번 더 해 봅니다")
    # 끝에서 실패한 줄만 한 번 더 — 2026-12-14 실제: 26줄 중 둘이 세 번 다 안 됐다(파일등록 창의 '첨부파일 저장 중 오류' · [저장] 의 Database 오류 —
    # ERP 쪽 일시 오류). 담당자가 [첨부만 다시 올리기] 를 다시 누르지 않아도 되게, 잠시 쉬고 그 줄들만 다시 해 본다
    if later and not report.stopped and not should_stop():
        log("실패한 줄 %d개를 %d초 쉬고 한 번 더 해 봅니다 — ERP 쪽 일시 오류였으면 이번에 됩니다" % (len(later), LAST_PASS_WAIT))
        for _ in range(LAST_PASS_WAIT):
            if should_stop():
                break
            wait(1)
        streak = 0
        for k, targets, key, sig in later:
            rp, res = plan.rows[k], report.results[k]
            if should_stop():
                report.stopped = True
                break
            res.review[:] = review_at[k]
            res.detail.append("— 끝에서 한 번 더")
            on_row(rp.index, "erp", "")
            log("── %s 한 번 더 (청구내역 %s번째 줄 · 파일 %d개)" % (rp.label, " · ".join(str(t + 1) for t in targets), len(rp.files)))
            ok, why, halt, sheet_rows = _row_targets(page, frame, rp, res, targets, sheet_rows, count_before, first_cnt, log, wait,
                                                     messages, should_stop)
            if ok:
                res.status, res.note = "saved", "끝에서 한 번 더 해 저장됨"
                streak = 0
                remember_done(plan.folder, key, sig)
                on_row(rp.index, "saved", res.note)
                log("✓ %s — 한 번 더 해 저장됨 · 지움 %d · 올림 %d" % (rp.label, res.removed, res.uploaded))
                continue
            res.status = "stopped" if why == STOP_NOTE else "failed"
            res.note = why if why == STOP_NOTE else why + " · 끝에서 한 번 더 해도 안 됨"
            on_row(rp.index, res.status, res.note)
            log("✗ %s — 한 번 더 해도 안 됨: %s" % (rp.label, why))
            if halt:
                report.stopped = True
                break
            streak += 1
            if streak >= FAIL_STREAK:
                report.stopped = True
                log("줄 %d개가 잇달아 안 돼 멈춥니다 — ERP 쪽 문제로 보입니다" % streak)
                break
    for res in report.results:                       # 멈춘 뒤의 줄 — 손대지 않았다
        if res.status == "planned":
            res.status = "waiting"
            on_row(res.index, "waiting", "")
    return report
