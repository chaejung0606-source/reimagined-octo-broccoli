"""장학금 청구 — 지출 1건 폴더(명단 엑셀 + 공통증빙\\ + 개별증빙\\)를 읽어 ERP 작성 화면의 인건비(소득성 경비) 탭에 학생 한 명씩 넣고 [저장].

설계는 docs/roadmap.md 2-1절(담당자 확인 2026-10-14), 실측은 CLAUDE.md 14절 '장학금'. 학생 한 명마다:

    인건비 탭(#20) → 비목 '장학금' → 소득구분 '장학금' → 소득자 돋보기(person.py: 인적정보 탭, 학번이 맞는 행 하나) →
    계좌 대조 · 예금주조회 결과 확인 → 청구액 · 지급예정년월 · 적요(행 적요) → 첨부(attach.py: 공통 + 개별) → 저장 전 검사 → [저장](form.save_draft)
    → 청구내역에 한 줄 늘고 공제합계 0 인지 → 다음 사람

어느 단계에서든 앱이 확신을 못 하면(소득자 후보가 여럿 · 예금주조회 결과 없음 · 첨부 실패 · 계좌 불일치) 그 자리에서 멈추고 **사람에게 묻는다**
(ask: 받기 화면의 재로그인 띠처럼 [계속]/[멈추기]). 사람이 ERP 에서 그 단계를 마치고 [계속] 을 누르면 다시 확인하고 이어 간다. [멈추기] 면 거기서 끝 —
몇 번째 사람까지 저장됐는지 보고한다. 기본은 미리 보기(dry_run). [신청] · [삭제] · [초기화] · '복사하기' 는 절대 누르지 않는다.
인건비구분 라디오(PSNL_EXPN_DIV_CD)는 건드리지 않는다 — 장학금도 (90) 기타 그대로(담당자 확정 2026-10-14).

누르는 것: 탭 `#20` · [예금주조회](CLICK_ID_JS) · 저장(form.save_draft) · 그 밖은 person.py · attach.py 가 누른다. Playwright 를 들여오지 않는다.
"""
from __future__ import annotations

import os
from pathlib import Path
import re
import time
import traceback
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field

from .. import settings
from ..minutes.logbook import log as file_log
from ..minutes.textfile import _read_text
from . import attach, idnums, kinds, nation as nation_mod, person, roster as roster_mod, skip
from .checks import CHECK, FIX, INFO, Note
from .schema import CATEGORY_CODES
from .nation import same_country  # noqa: F401 — 테스트 · 화면이 scholarship.same_country 로 부른다
from .form import PROBE_JS, SET_SELECT_JS, SET_TEXT_JS, read_state, save_draft
from .payee import CLICK_ID_JS, wait_until

TAB_ID = "20"                         # 작성 화면 서브탭 '인건비(소득성 경비)' — <a id="20">
TAB_VALUE = "20"                      # 숨은 #TAB_GB 가 이 값이면 인건비 탭
CATEGORY = "장학금"                    # 비목 보기 글자 (장학금)
INCOME_KIND = "장학금"                 # 소득구분 보기 글자 — 비목이 장학금이면 소득구분도 장학금(담당자 확정 2026-10-14). 혁신인재지원금도 장학금(공제 0)
# [예금주조회] — 담당자 결정(2026-10-14): 앱이 누르고, 새 결과가 '성공:학생이름' 이 아니면 사람에게 맡긴다.
# 계좌 예금주를 확인만 하는 조회다(돈이 나가지 않는다). '일괄예금주조회' 는 누르지 않는다.
OWNER_CHECK_ID = "btn_ownrInq"
# 외국인 학생 — 외국인등록번호는 뒷자리 첫 숫자가 5~8 이다(내국인 1~4). 작성 화면 #VW_SSN 은 '######-3******' 처럼 그 숫자만 보인다(실측 ②).
# 국적(#NATION_CD, 읽기전용 · 기본 KR)은 #btnNationCd 돋보기 → 국적조회 팝업에서 고른다(nation.py, 실측 2026-10-14 18:45). 나라는
# 명단 엑셀의 '국적' 열에서 온다 — 없거나 앱이 못 고르면 사람이 신분증을 보고 고른다. 끝나면 #NATION_CD 가 KR 이 아닌지 본다.
FOREIGN_SSN_DIGITS = "5678"
HOME_NATION = "KR"
# 보이는 단추가 있는지만 — 같은 id 가 안 쓰는 탭에도 숨어 있다(14절 ① 함정). 숨은 쪽을 누르면 다른 탭의 빈 계좌를 조회한다.
VISIBLE_ID_JS = """(id) => Array.from(document.querySelectorAll('[id="' + String(id).replace(/"/g, '\\"') + '"]'))
  .some(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; })"""
COMMON_DIR_WORD = kinds.COMMON_WORD    # 폴더 이름에 이 글자가 들면 공통증빙
PERSON_DIR_WORD = kinds.PERSON_WORD    # 폴더 이름에 이 글자가 들면 개별증빙
EXCEL_SUFFIXES = kinds.EXCEL_SUFFIXES
MAX_ASKS = 3                          # 한 단계에서 사람에게 묻는 횟수

# 적요 규칙 — 담당자가 고칠 수 있다(~/.claim-downloader/장학금규칙.txt). {제목}=명단 B2 제목, {대표적요}, {이름}, {학번}, {강좌명}, {금액}
# TA 근로장학금은 한 학생이 여러 교과목을 맡으면 줄이 교과목마다 하나라, 개별 적요에 교과목을 넣어 줄을 구분한다.
# 담당자 지정(2026-10-14): 대표적요에서 명단 제목 끝의 '지급내역' 을 빼고(…근로장학금), TA 줄은 '대표적요(이름_교과목명)'.
# 예: 02_2026년도 9월 (나)형 근로장학금(홍길동_자료구조). 그 전 기본값 '행적요(나): {대표적요}({이름}_{학번}_{강좌명})' 은 지난 청구서 PDF 에서 읽은 꼴이었다.
RULES_HEADER = (
    "# 장학금 청구 적요 규칙\n"
    "# 대표적요·행 적요를 어떻게 만들지 정합니다. 저장만 하면 다음 [폴더 읽기] 부터 반영됩니다.\n"
    "# 쓸 수 있는 자리표: {제목} {대표적요} {이름} {학번} {강좌명} {금액}   ({강좌명} = 명단의 강좌명 · 교과목 열)\n"
    "# '제목에서 뺄 말' 은 {제목}(명단 B2 제목)에서 지울 말입니다. 쉼표로 여럿. 비우면 제목 그대로 씁니다.\n"
    "# '행적요(강좌)' 는 명단에 강좌명(교과목) 이 적힌 줄(TA 근로장학금)에 쓰입니다.\n"
    "# '행적요(나)' 처럼 괄호 안이 한 글자면 명단 제목의 '(나)형' 유형에만 쓰입니다(있으면 가장 먼저). 둘 다 아니면 '행적요' 를 씁니다.\n"
    "# 기본값으로 되돌리려면 이 파일을 지우고 프로그램을 다시 켜세요.\n\n"
)
RULES_DEFAULT = """대표적요: 02_{제목}
제목에서 뺄 말: 지급내역, 지급 내역
행적요: {대표적요}_{이름}
행적요(강좌): {대표적요}({이름}_{강좌명})"""

# 저장 뒤 '청구내역' 표 — 줄 수(행 라디오 CUR_REQ)와 '합계' 줄의 숫자(청구액 · 실지급액 · 공제합계 순, 실측 ⑤)
SUMMARY_JS = """() => {
  const txt = e => (e.innerText || e.textContent || '').replace(/\\s+/g, ' ').trim();
  // 저장된 줄만 센다 — 새 청구서의 빈 줄(선택 칸만, 글자 없음)은 빼고(SHEET_ROWS_JS 와 같은 규칙, 2026-10-19)
  const rows = Array.from(document.querySelectorAll('input[name=CUR_REQ]')).filter(r => {
    const t = r.closest('tr') ? txt(r.closest('tr')) : '';
    return /[가-힣A-Za-z]/.test(t) && !/조회된.*없|내역이 없|데이터가 없/.test(t); }).length;
  // 청구내역 표(CUR_REQ 가 든 표)의 합계 줄을 먼저 본다 — 숨은 탭의 다른 '합계' 줄을 읽지 않게. 거기 없으면 문서 전체에서.
  const radio = document.querySelector('input[name=CUR_REQ]');
  const own = radio && radio.closest('table');
  const find = scope => {
    for (const tr of Array.from(scope.querySelectorAll('tr'))) {
      const cells = Array.from(tr.children).map(txt);
      const i = cells.findIndex(c => c.replace(/\\s/g, '') === '합계');
      if (i < 0) continue;
      const nums = cells.slice(i + 1).map(c => c.replace(/[^\\d-]/g, '')).filter(c => c !== '' && c !== '-').map(Number);
      if (nums.length >= 2) return nums;
    }
    return [];
  };
  let totals = own ? find(own) : [];
  if (!totals.length) totals = find(document);
  return {rows, totals};
}"""


@dataclass(frozen=True)
class Spec:
    """명단으로 사람마다 넣는 청구 종류마다 다른 것 — 담당자(2026-10-14): 혁신인재지원금은 장학금과 ERP 쓰는 법이 같고 비목만 다르다.
    (청구서 PDF 로도 확인: 혁신인재지원금도 인건비 탭 · 소득구분 장학금 · 공제 0 — CLAUDE.md 14절 '장학금 밖의 청구')
    일반청구 탭에서 넣던 개인 지급(2026-10-19)은 2026-10-28 담당자 요청으로 걷어냈다("일반청구에서는 장학금, 혁신인재지원금, 카드만")."""
    kind: str
    name: str                    # 화면 · 로그에 보이는 이름
    category: str                # ERP 비목(#PAY_EXP_CD) 보기 글자 — 실측 그대로
    code: str                    # 대표적요 앞의 비목 번호(8절)
    rules_path: Callable[[], object]
    rules_base_path: Callable[[], object]
    income: str = INCOME_KIND    # 소득구분(#INCM_DIV_CD)

    @property
    def rules_file(self) -> str:
        return os.path.basename(str(self.rules_path()))

    @property
    def rules_default(self) -> str:
        return RULES_DEFAULT.replace("02_", f"{self.code}_", 1)


SPECS = {
    kinds.SCHOLARSHIP: Spec(kinds.SCHOLARSHIP, "장학금", CATEGORY, "02",
                            settings.scholarship_rules_path, settings.scholarship_rules_base_path),
    kinds.INNOVATION: Spec(kinds.INNOVATION, "혁신인재지원금", "교육·연구프로그램개발·운영비", "03",
                           settings.innovation_rules_path, settings.innovation_rules_base_path),
}


def spec_for(kind: str) -> Spec:
    return SPECS.get(kind, SPECS[kinds.SCHOLARSHIP])


# ── 규칙 ─────────────────────────────────────────────────────────────────
def parse_rules(text: str) -> dict[str, str]:
    rules: dict[str, str] = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, value = line.split(":", 1)
        rules[key.strip().replace(" ", "")] = value.strip()
    return rules


def load_rules(spec: Spec | None = None) -> dict[str, str]:
    """장학금규칙.txt(담당자) · 장학금규칙.기본값.txt(기준) 쌍 — 회의록·일반청구 규칙과 같은 방식. 혁신인재지원금은 그 이름의 파일 쌍."""
    spec = spec or SPECS[kinds.SCHOLARSHIP]
    default = spec.rules_default
    header = RULES_HEADER.replace("# 장학금 청구 적요 규칙", f"# {spec.name} 청구 적요 규칙", 1)
    path, base = str(spec.rules_path()), str(spec.rules_base_path())
    try:
        if os.path.exists(path):
            cur = _read_text(path)
            was = _read_text(base) if os.path.exists(base) else ""
            if cur.strip() and cur.strip() != was.strip():
                parsed = parse_rules(cur)
                if parsed.get("대표적요") and parsed.get("행적요"):
                    return parsed
                # 담당자가 고친 파일인데 줄 하나를 못 읽었다 — 파일을 기본값으로 덮어쓰지 않는다(고친 것이 사라졌다, 2026-10-14 점검).
                # 못 읽은 줄만 기본값으로 채워 쓰고 알린다.
                file_log(f"{spec.name} 규칙 파일에서 '대표적요:' 또는 '행적요:' 줄을 읽지 못해 그 줄만 기본값으로 씁니다 — {path}")
                merged = parse_rules(default)
                merged.update({k: v for k, v in parsed.items() if v})
                return merged
        for p in (path, base):
            with open(p, "w", encoding="utf-8") as f:
                f.write(header + default + "\n")
    except Exception:  # noqa: BLE001
        file_log(f"{spec.name} 규칙 파일 처리 실패\n" + traceback.format_exc())
    return parse_rules(default)


def _render(template: str, values: dict) -> str:
    out = template
    for key, value in values.items():
        out = out.replace("{" + key + "}", str(value if value is not None else ""))
    return re.sub(r"\s+", " ", out).strip()


def clean_title(title: str, rules: dict[str, str] | None = None) -> str:
    """명단 B2 제목에서 '제목에서 뺄 말' 을 지운다 — '…근로장학금 지급내역' → '…근로장학금'."""
    rules = rules or parse_rules(RULES_DEFAULT)
    out = str(title or "")
    for word in (w.strip() for w in rules.get("제목에서뺄말", "").split(",")):
        if word:
            out = out.replace(word, " ")
    return re.sub(r"\s+", " ", out).strip()


TEST_PREFIX = "[시험] "


@contextmanager
def marked(job: "Job"):
    """시험이면 넣는 동안만 대표적요 앞에 [시험] 을 붙인다 — ERP 결의서내역에서 시험 청구서를 바로 알아보고 지우게, 그리고 이미 올린
    진짜 청구서와 대표적요가 같아지지 않게(담당자 요청 2026-10-19: 이미 올린 폴더로 시험). 화면의 대표적요 칸은 그대로 둔다.

    결의번호도 시험 것과 진짜 것을 따로 둔다 — 진짜로 넣은 청구서(job.req_cnt)가 작성 화면에 떠 있을 때 시험 줄이 그 청구서에
    '이어서' 들어가면 안 된다(sheet_owner 가 결의번호로 이 폴더의 청구서를 알아본다)."""
    original, real_req = job.main_summary, job.req_cnt
    test = job.test_mode
    if test:
        if not original.startswith(TEST_PREFIX.strip()):
            job.main_summary = TEST_PREFIX + original
        job.req_cnt = job.test_req_cnt
    try:
        yield job
    finally:
        if test:
            job.test_req_cnt, job.req_cnt = job.req_cnt, real_req
        job.main_summary = original


def main_summary(title: str, rules: dict[str, str] | None = None) -> str:
    rules = rules or parse_rules(RULES_DEFAULT)
    return _render(rules.get("대표적요", "02_{제목}"), {"제목": clean_title(title, rules)})


def row_summary(main: str, p: roster_mod.Person, kind: str, rules: dict[str, str] | None = None) -> str:
    rules = rules or parse_rules(RULES_DEFAULT)
    template = rules.get(f"행적요({kind})") if kind else None
    if not template and p.course:
        template = rules.get("행적요(강좌)")         # TA — 한 학생의 교과목마다 줄이 따로라 교과목으로 구분
    template = template or rules.get("행적요", "{대표적요}_{이름}")
    return _render(template, {"대표적요": main, "이름": p.name, "학번": p.student_no, "강좌명": p.course,
                              "금액": f"{p.amount:,}" if p.amount else ""})


# ── 폴더 ─────────────────────────────────────────────────────────────────
@dataclass
class Job:
    folder: str
    roster: roster_mod.Roster
    excel_candidates: list[str] = field(default_factory=list)
    common_files: list[str] = field(default_factory=list)
    person_files: dict[int, list[str]] = field(default_factory=dict)   # 명단 index → 그 학생의 개별 파일
    unmatched: list[str] = field(default_factory=list)                 # 어느 학생 것인지 못 정한 개별 파일
    unmatched_why: dict = field(default_factory=dict)                  # 그중 교과목 줄이 여럿인 학생인데 어느 교과목인지 몰라 못 붙인 파일 → 까닭
    main_summary: str = ""
    pay_ym: str = ""                                                    # 지급예정년월 YYYY-MM
    tab: str = person.TAB_STUDENT
    selected: list[bool] = field(default_factory=list)
    rules: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    kind: str = kinds.SCHOLARSHIP          # 장학금 · 혁신인재지원금 — 비목 · 규칙 파일이 갈린다(Spec)
    req_cnt: str = ""                       # 이 폴더를 넣은 ERP 청구서의 결의번호(#REQ_CNT) — 첫 [저장] 뒤에 생긴다
    project_no: str = ""                    # 이 폴더를 넣을 ERP 과제 — 일반청구 화면에서 폴더를 넣을 때 고른다(담당자 2026-10-19)
    test_mode: bool = False                 # 시험 — 이미 올린 폴더로 시험할 때(중복 확인 건너뜀 · 대표적요 앞 [시험] · 기록 안 남김)
    test_req_cnt: str = ""                  # 시험으로 넣은 청구서의 결의번호 — 진짜 것(req_cnt)과 섞지 않는다(marked)
    default_summary: str = ""               # 읽을 때 앱이 만든 대표적요 — 다시 읽을 때 사람이 고친 값인지 가려 남긴다(keep_edits)

    @property
    def spec(self) -> Spec:
        return spec_for(self.kind)

    @property
    def people(self) -> list[roster_mod.Person]:
        return self.roster.people

    @property
    def pay_category(self) -> str:
        """ERP 에 고를 비목 — 종류에 정해진 것(장학금 · 혁신인재지원금)."""
        return self.spec.category

    def chosen(self) -> list[int]:
        return [i for i, on in enumerate(self.selected) if on]

    def count_text(self, indexes: list[int] | None = None) -> str:
        """'3명', 또는 한 학생이 교과목 여럿이면 '4줄(3명)' — ERP 에는 줄 수만큼 [저장] 한다."""
        indexes = self.chosen() if indexes is None else indexes
        students = len({(_squash(self.people[i].name), self.people[i].student_no or f"#{i}") for i in indexes})
        return f"{len(indexes)}명" if students == len(indexes) else f"{len(indexes)}줄({students}명)"

    def files_for(self, index: int) -> list[str]:
        return list(self.common_files) + list(self.person_files.get(index, []))

    def shared_course_files(self, index: int) -> list[str]:
        """이 줄의 개별증빙 중 같은 학생의 다른 교과목 줄에도 붙는 것 — 경로에 교과목이 없어 개인 서류로 본 파일.
        한 학생이 교과목 여럿을 맡았을 때만 뜻이 있다(담당자 주의 2026-10-22 — 다른 과목 증빙이 섞이지 않았는지 담당자가 본다)."""
        rows = course_rows_of(index, self.people)
        if len(rows) < 2:
            return []
        others = [set(self.person_files.get(i, [])) for i in rows if i != index]
        return [f for f in self.person_files.get(index, []) if all(f in o for o in others)]

    def row_summary(self, index: int) -> str:
        return row_summary(self.main_summary, self.people[index], self.roster.kind, self.rules)

    def problems(self) -> list[str]:
        """넣기 전에 볼 것 — checks.Note(글은 옛 그대로 + 무엇 · 어디서 · 할 일 · 무게). 무게 fix 만 넣기를 막는다(claim._fill_scholarship)."""
        out = list(self.warnings) + self.roster.problems()
        if not self.main_summary:
            out.append(Note("대표적요가 비어 있습니다", level=FIX, where="③ 오른쪽 칸 '대표적요'",
                            todo="대표적요를 적으세요(명단 표 위에 제목이 있으면 앱이 채웁니다)"))
        if not re.fullmatch(r"\d{4}-\d{2}", self.pay_ym or ""):
            out.append(Note("지급예정년월은 YYYY-MM 꼴이어야 합니다", level=FIX, what=f"지급예정년월 '{self.pay_ym}' 이 YYYY-MM 꼴이 아닙니다",
                            where="③ 오른쪽 칸 '지급예정년월'", todo="2026-11 처럼 적으세요"))
        if self.pay_category not in CATEGORY_CODES.values():
            out.append(Note(f"비목 '{self.pay_category}' 은 ERP 보기에 없습니다", level=FIX, where="청구 종류의 비목",
                            todo="[로그 보내기] 로 알려 주세요(앱을 고쳐야 합니다)"))
        nobody = [f for f in self.unmatched if f not in self.unmatched_why]
        courseless = [f for f in self.unmatched if f in self.unmatched_why]
        if nobody:
            names = " · ".join(os.path.basename(f) for f in nobody[:5]) + (" …" if len(nobody) > 5 else "")
            out.append(Note("어느 학생 것인지 모르는 개별증빙 %d개 — 붙이지 않습니다. 파일 이름에 학생 이름(또는 명단의 소학회명)이 있어야 합니다: %s"
                            % (len(nobody), " · ".join(os.path.basename(f) for f in nobody[:5])),
                            what=f"어느 학생 것인지 모르는 개별증빙 {len(nobody)}개 — 어느 줄에도 붙이지 않습니다",
                            where="개별증빙 폴더의 파일: " + names,
                            todo="파일 이름(또는 하위 폴더 이름)에 학생 이름이나 명단의 소학회명을 넣고 [다시 읽기]"))
        if courseless:
            # TA 교과목 여럿인 학생 — 교과목 증빙인데 교과목 이름이 명단과 달라 어느 줄인지 모르면 아무 줄에도 붙이지 않는다(담당자 2026-12-14)
            names = " · ".join(f"{os.path.basename(f)} ({self.unmatched_why[f]})" for f in courseless[:5]) + (" …" if len(courseless) > 5 else "")
            out.append(Note("교과목 줄이 여럿인 학생의 개별증빙 %d개 — 어느 교과목인지 몰라 붙이지 않습니다: %s" % (len(courseless), names),
                            what=f"교과목 줄이 여럿인 학생의 개별증빙 {len(courseless)}개 — 어느 교과목 줄의 것인지 몰라 붙이지 않습니다",
                            where="개별증빙 폴더의 파일: " + names,
                            todo="파일 이름의 교과목을 명단 엑셀의 강좌명과 같게 고치고 [다시 읽기]"))
        # ERP 청구내역 표에서는 줄을 적요로 구분한다 — 같은 적요가 둘이면 어느 줄이 누구 것인지 모른다
        summaries = [self.row_summary(i) for i in range(len(self.people))]
        same = sorted({t for t in summaries if t and summaries.count(t) > 1})
        chosen = self.selected if len(self.selected) == len(summaries) else [True] * len(summaries)
        for text in same:
            # 넣을 사람 둘 이상이 같은 적요면 넣기를 막는다 — 같은 이름 두 학생(학번이 다름)이 한 줄로 보여, 신청 전 대조가 정상 줄을
            # '두 번 들어감' 으로 지우라 하고 첨부만 다시 올리기는 남의 서류를 붙였다(2026-11-16 검수). 한쪽만 넣으면 알리기만.
            both = sum(1 for t, on in zip(summaries, chosen) if t == text and on) > 1
            out.append(Note(f"개별 적요가 같은 줄이 둘 이상입니다: {text} — {self.spec.rules_file} 로 구분되게 고치세요",
                            level=FIX if both else CHECK,
                            what=f"개별 적요가 같은 줄이 둘 이상: {text} — ERP 청구내역에서 어느 줄이 누구 것인지 모릅니다",
                            where=f"적요 규칙 파일 「{self.spec.rules_file}」(사용자 폴더)",
                            todo="같은 이름이면 그 파일의 '행적요:' 줄을 '행적요: {대표적요}_{이름}({학번})' 처럼 학번이 들어가게 고친 뒤 [다시 읽기]"))
        return out

    def _project_text(self) -> str:
        if not self.project_no:
            return "—"
        from .. import navigate                 # 과제현황에서 읽어 둔 과제명 · 기간 (없으면 번호만)
        return navigate.label_of(self.project_no)

    def summary_lines(self) -> list[str]:
        chosen = self.chosen()
        total = sum(self.people[i].amount or 0 for i in chosen)
        spec = self.spec
        where = f"지급예정년월: {self.pay_ym} · 소득자 구분: {self.tab}"
        return [f"종류: {spec.name} (비목 {self.pay_category or '—'})" + (" · 시험(대표적요 앞에 [시험])" if self.test_mode else ""),
                f"ERP 과제: {self._project_text()}",
                f"폴더: {self.folder}", f"명단: {os.path.basename(self.roster.path)} — {self.roster.title or '제목 없음'}",
                f"대표적요: {self.main_summary}", where,
                f"넣을 사람 {self.count_text(chosen)} / 명단 {self.count_text(list(range(len(self.people))))} · 합계 {total:,}원",
                f"공통증빙 {len(self.common_files)}개 · 개별증빙 {sum(len(v) for v in self.person_files.values())}개"]


def _files_under(folder: str) -> list[str]:
    """공통 · 개별증빙 폴더의 파일 — '기타' · '사용안함' · '이전' 같은 폴더와 숨은 · 임시 파일은 붙이지 않는다(카드청구 · 출장증빙과 같은 규칙,
    2026-11-16 검수: '공통증빙/기타/지난달_명단_사용안함.pdf' 가 모든 학생 줄에 붙었다)."""
    from ..travel.model import skip_part
    out = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in sorted(dirs) if not skip_part(Path(d) / "x")]
        for fn in sorted(files):
            if not skip_part(Path(fn)):
                out.append(os.path.join(root, fn))
    return attach.attachable(out)


def _subdirs_with(folder: str, word: str) -> list[str]:
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names if word in n and os.path.isdir(os.path.join(folder, n))]


def _loose(text) -> str:
    """교과목 이름 비교용 — 공백 · 문장부호 · 밑줄을 모두 걷어내고 대소문자를 무시한다('자료구조(01분반)' 의 괄호, 'Data Structure' 의 띄어쓰기)."""
    return re.sub(r"[\W_]+", "", str(text or ""), flags=re.UNICODE).casefold()


def _course_keys(course: str) -> set[str]:
    """명단 교과목 이름이 파일 경로에 어떻게 적혀 있어도 알아보게 — 전체 · 괄호 안을 뺀 것 · 앞 괄호 안(영문 약칭 등). 두 글자 미만은 뺀다."""
    raw = str(course or "").strip()
    names = {raw, re.sub(r"[(（\[].*?[)）\]]", " ", raw, flags=re.S)}
    names.update(re.findall(r"[(（\[](.*?)[)）\]]", raw, flags=re.S))
    return {k for k in (_loose(n) for n in names) if len(k) >= 2}


def _rows_of_student(key: str, indexes: list[int], people: list[roster_mod.Person]) -> list[int]:
    """같은 이름 줄들 중 이 파일(경로 글자 key)의 줄 — _course_match 의 줄만."""
    return _course_match(key, indexes, people)[0]


def _course_match(key: str, indexes: list[int], people: list[roster_mod.Person]) -> tuple[list[int], bool]:
    """(이 파일의 줄, 교과목 글자로 골랐는지). 담당자 규칙(2026-10-14): 학번이 다르면 다른 학생, 학번까지 같으면
    한 학생이 교과목 여럿을 맡은 것. 그래서 학번으로 학생을 정하고(동명이인이면 경로에 학번이 있어야 한다), 그 학생의 줄이
    여럿이면 **경로에 교과목이 적힌 줄만** — 교과목이 하나도 없는 파일(개인 서류)만 그 학생의 모든 줄에 붙인다(그때 둘째 값이 False).
    담당자 주의(2026-10-22): 한 학생이 A · B · C 과목 TA 면 A 과목 줄에 B · C 과목 개별증빙이 붙어서는 안 된다. 그래서
    교과목은 띄어쓰기 · 괄호 · 대소문자를 무시하고 맞추고('자료구조(01분반)' ↔ '자료구조 근무일지'), '자료구조' 와 '자료구조실습' 처럼
    한 이름이 다른 이름에 들어 있으면 **더 긴 쪽이 맞는 줄**만 고른다. 두 교과목이 다 적힌 파일은 그 두 줄에만(셋째 줄 아님)."""
    if len({people[i].student_no for i in indexes}) > 1:
        indexes = [i for i in indexes if people[i].student_no and people[i].student_no in key]
        if len({people[i].student_no for i in indexes}) != 1:
            return [], False
    loose_key = _loose(key)
    matched: dict[int, str] = {}            # 줄 → 경로에 든 그 줄의 교과목 글자(가장 긴 것)
    for i in indexes:
        hits = [k for k in _course_keys(people[i].course) if k in loose_key]
        if hits:
            matched[i] = max(hits, key=len)
    if not matched:
        return indexes, False                # 교과목이 없는 개인 서류 — 교과목마다 같은 서류를 붙인다(_course_unknown 이 한 번 더 본다)
    # '자료구조' 줄은 '자료구조실습' 줄이 맞은 파일에서는 빠진다(그 글자가 더 긴 이름의 일부일 뿐). 서로 다른 두 과목이 다 적혔으면 둘 다 남는다
    return [i for i in indexes if i in matched
            and not any(j != i and matched[i] != matched[j] and matched[i] in matched[j] for j in matched)], True


def _plain(text) -> str:
    """교과목 자리 견주기용 — _loose 에서 숫자까지 뗀다(문서번호 '2026-133' · 학번이 파일마다 달라서)."""
    return re.sub(r"\d+", "", _loose(text))


def _without_name(rel: str, name: str) -> str:
    stem = os.path.splitext(str(rel))[0]
    text = _plain(stem)
    me = _plain(name)
    return text.replace(me, "") if len(me) >= 2 else text


def _course_templates(picked: list[tuple[str, str, set]], people: list[roster_mod.Person], keys: set[str]) -> dict[tuple[str, str], set[str]]:
    """폴더 파일 이름의 '교과목 자리' — 교과목이 적힌 파일에서 이름 · 숫자 · 교과목을 빼고 남은 앞 · 뒤 글자.
    (나)형 TA 개별증빙은 '2026-133 [지원신청] 근로장학금 지출자료(교과목)_(이름_학번).pdf' 처럼 한 꼴이라, 그 꼴에서 교과목 자리에
    서로 다른 교과목이 둘 이상 들어간 것만 자리로 본다(한 파일뿐인 꼴은 우연일 수 있다)."""
    plain_keys = sorted({_plain(k) for k in keys if len(_plain(k)) >= 2}, key=len, reverse=True)
    slots: dict[tuple[str, str], set[str]] = {}
    for _path, rel, hits in picked:
        if not hits:
            continue
        text = _without_name(rel, people[min(hits)].name)
        key = next((k for k in plain_keys if k in text), "")
        if not key:
            continue
        at = text.find(key)
        pair = (text[:at], text[at + len(key):])
        if len(pair[0]) + len(pair[1]) >= 2:
            slots.setdefault(pair, set()).add(key)
    return {pair: found for pair, found in slots.items() if len(found) >= 2}


def _course_unknown(rel: str, rows: list[int], people: list[roster_mod.Person], templates: dict, keys: set[str]) -> str:
    """교과목 줄이 여럿인 학생의 파일인데 그 학생의 교과목 글자가 없을 때 — 개인 서류(모든 교과목 줄에)인지, 교과목 증빙인데
    교과목 이름이 ERP · 명단과 달라 못 알아본 것인지. 뒤의 것이면 까닭(붙이지 않는다 — 담당자 2026-12-14 "erp에서 교과목별로도 따로
    입력하기 때문에 구분해서 증빙 업로드 해야 합니다": 전에는 모든 교과목 줄에 붙여 A 과목 줄에 B 과목 지출자료가 들어갈 수 있었다).
    교과목 증빙으로 보는 것: 다른 교과목 이름이 들어 있음 · 폴더 파일 이름의 교과목 자리(_course_templates)에 다른 글자가 있음."""
    me = people[rows[0]]
    text = _without_name(rel, me.name)
    own = {_plain(k) for i in rows for k in _course_keys(people[i].course)}
    other = sorted({_plain(k) for k in keys} - own - {""}, key=len, reverse=True)
    # 다른 교과목 이름 — 괄호 안 조각('01분반' → '분반')처럼 짧은 것은 서류 낱말과 헷갈려 세 글자부터
    seen = next((k for k in other if len(k) >= 3 and k in text), "")
    if not seen:
        for (head, tail), _found in templates.items():
            if text.startswith(head) and text.endswith(tail) and len(text) - len(head) - len(tail) >= 2:
                seen = text[len(head):len(text) - len(tail)]
                break
    if not seen:
        return ""
    courses = [people[i].course for i in rows if people[i].course]
    where = " · ".join(dict.fromkeys(courses)) if courses else "적요로 교과목을 가르지 못함"
    return f"{me.name or me.student_no}: 교과목 줄 {len(rows)}개({where}) 중 어느 줄의 것인지 모름 — 파일 이름의 교과목을 ERP 적요의 교과목과 같게 고치세요"


def course_rows_of(index: int, people: list[roster_mod.Person]) -> list[int]:
    """이 줄의 학생(이름 · 학번이 같은)이 맡은 교과목 줄 전부 — 한 학생이 TA 여럿일 때 줄이 둘 이상이다."""
    me = people[index]
    return [i for i, p in enumerate(people)
            if _squash(p.name) == _squash(me.name) and (p.student_no or f"#{i}") == (me.student_no or f"#{index}")]


def _group_aliases(text: str) -> set[str]:
    """소학회명 칸의 부르는 이름들 — 칸이 `BFS` + 줄바꿈 + `(BlockChain Fianacial Security)` 처럼 두 줄이면 칸 전체는 파일 이름
    (`BFS_9월 …`)에 없다(담당자 실제 시험 2026-10-19). 칸 전체 · 첫 줄 · 괄호 밖 · 괄호 안을 모두 본다(공백 무시 · 대소문자 무시)."""
    raw = str(text or "").strip()
    names = {raw, raw.splitlines()[0] if raw else "", re.sub(r"[(（\[].*?[)）\]]", " ", raw, flags=re.S)}
    names.update(re.findall(r"[(（\[](.*?)[)）\]]", raw, flags=re.S))
    return {a for a in (_squash(n).casefold() for n in names) if len(a) >= 2}


def _rows_of_group(key: str, people: list[roster_mod.Person]) -> list[int]:
    """경로에 이름이 없을 때 — 명단의 소학회명(동아리 · 팀)이 들어 있으면 그 소학회의 줄. 담당자 실제 시험(2026-10-19): 진행요원비 개별증빙이
    `BFS_9월 지원금 신청서.pdf` 처럼 소학회명으로만 돼 있어 하나도 붙지 않았다. 가장 긴 소학회명 하나만 본다('구름' 과 '구름자물쇠').
    그 소학회에 학생이 둘 이상이면 누구 것인지 모르므로 고르지 않는다."""
    folded = key.casefold()
    by_group: dict[str, list[int]] = {}
    aliases: dict[str, set[str]] = {}          # 부르는 이름 → 소학회
    for i, p in enumerate(people):
        group = _squash(p.group).casefold()
        if len(group) < 2:
            continue
        by_group.setdefault(group, []).append(i)
        for alias in _group_aliases(p.group):
            aliases.setdefault(alias, set()).add(group)
    hits = [(len(a), groups) for a, groups in aliases.items() if a in folded]
    if not hits:
        return []
    longest = max(n for n, _ in hits)
    best = set().union(*(groups for n, groups in hits if n == longest))
    if len(best) != 1:
        return []
    rows = by_group[best.pop()]
    students = {(_squash(people[i].name), people[i].student_no) for i in rows}
    return rows if len(students) == 1 else []


_LEAD_SKIP = re.compile(r"^[\s\d._\-()\[\]{}（）·,]+")     # 파일 이름 앞의 차례 번호 '01_' · '1. ' · '(2)' 는 건너뛴다


def lead_names(rel: str, names: list[str]) -> list[str]:
    """경로(개별증빙 폴더 기준)의 칸마다 — 하위 폴더 이름 · 파일 이름 — 맨 앞에 오는 이름. names 는 _squash 한 이름들.
    한 칸 맨 앞에 둘이 걸리면('이은' · '이은지') 긴 이름."""
    out: list[str] = []
    parts = [p for p in str(rel).replace("\\", "/").split("/") if p]
    for n, part in enumerate(parts):
        if n == len(parts) - 1:
            part = os.path.splitext(part)[0]
        head = _squash(_LEAD_SKIP.sub("", part))
        hits = [name for name in names if name and head.startswith(name)]
        if hits:
            best = max(hits, key=len)
            if best not in out:
                out.append(best)
    return out


def assign_person_files(files: list[str], base: str, people: list[roster_mod.Person], known_courses=(),
                        why: dict | None = None) -> tuple[dict[int, list[str]], list[str]]:
    """개별증빙 파일을 학생에게 — 파일명이나 상위 폴더 이름에 이름이 들어 있으면 그 학생. 같은 이름이 둘이면 학번으로 가린다.
    이름이 없으면 명단의 소학회명(동아리 · 팀)으로 찾는다(_rows_of_group). 교과목 줄이 여럿인 학생은 교과목마다(_course_match) —
    교과목 증빙인데 어느 교과목인지 모르는 파일은 붙이지 않는다(_course_unknown). known_courses 는 people 밖에서 아는 교과목(명단 엑셀),
    why 를 주면 붙이지 않은 파일마다 까닭(교과목을 몰라서일 때)을 적는다."""
    by_name: dict[str, list[int]] = {}
    for i, p in enumerate(people):
        by_name.setdefault(_squash(p.name), []).append(i)
    assigned: dict[int, list[str]] = {}
    unmatched: list[str] = []
    picked: list[tuple[str, str, set]] = []
    loose_rows: set[str] = set()            # 교과목 줄이 여럿인 학생인데 교과목 글자가 없어 모든 줄에 걸린 파일
    for path in files:
        rel = os.path.relpath(path, base).replace("\\", "/")
        key = _squash(rel)
        hits: set[int] = set()
        # '이은' 과 '이은지' 처럼 한 이름이 다른 이름에 들어 있으면 긴 이름만 — 둘 다 걸려 '어느 학생 것인지 모름' 이 되면 고칠 길이 없었다(2026-11-16 검수)
        found = [name for name in by_name if name and name in key]
        found = [name for name in found if not any(name != other and name in other for other in found)]
        if len(found) > 1:
            # 이름이 둘 이상이면 파일 이름(또는 하위 폴더 이름) 맨 앞의 이름이 그 사람 — '김민숙 국내 출장신청서(방주희 외,…).pdf' 는 김민숙 것.
            # 전에는 두 사람에 걸려 아무 줄에도 붙지 않았고, 첨부만 다시 올리기가 옛 첨부를 지운 뒤 이 파일 없이 올렸다(담당자 2026-12-11)
            leads = lead_names(rel, found)
            if len(leads) == 1:
                found = leads
        loose = False
        for name in found:
            rows, by_course = _course_match(key, by_name[name], people)
            hits.update(rows)
            loose = loose or (len(rows) > 1 and not by_course)
        if not hits:
            hits.update(_rows_of_group(key, people))
        if not hits:
            # 이름 없이 학번 · 사번만 적힌 파일(담당자 2026-12-11 "개별증빙은 이름, 사번or학번 등으로 구별") — 앞뒤가 다른 숫자가 아닌 번호가
            # 한 사람 것일 때만. 6자리 아래는 날짜 · 금액과 헷갈려 보지 않는다
            numbers = {no for no in {re.sub(r"\D", "", p.student_no or "") for p in people}
                       if len(no) >= 6 and re.search(rf"(?<!\d){no}(?!\d)", rel)}
            if len(numbers) == 1:
                no = numbers.pop()
                rows, by_course = _course_match(key, [i for i, p in enumerate(people) if re.sub(r"\D", "", p.student_no or "") == no], people)
                hits.update(rows)
                loose = len(rows) > 1 and not by_course
        # 한 학생의 줄만 맞았을 때만 붙인다 — 두 학생에 걸리면 사람이 정한다
        students = {(_squash(people[i].name), people[i].student_no) for i in hits}
        picked.append((path, rel, hits if hits and len(students) == 1 else set()))
        if loose and len(students) == 1:
            loose_rows.add(path)
    keys = {k for p in people for k in _course_keys(p.course)} | {k for c in known_courses for k in _course_keys(c)}
    templates = _course_templates(picked, people, keys) if loose_rows else {}
    for path, rel, hits in picked:
        if not hits:
            unmatched.append(path)
            continue
        reason = _course_unknown(rel, sorted(hits), people, templates, keys) if path in loose_rows else ""
        if reason:
            unmatched.append(path)
            if why is not None:
                why[path] = reason
            continue
        for i in sorted(hits):
            assigned.setdefault(i, []).append(path)
    return assigned, unmatched


def load_job(folder: str, excel: str | None = None, rules: dict[str, str] | None = None,
             kind: str = kinds.SCHOLARSHIP) -> Job:
    """폴더를 읽어 Job 을 만든다. 엑셀이 둘 이상이면 excel 로 고른다(없으면 warnings 에 알리고 첫째).
    kind 는 장학금 · 혁신인재지원금 — 규칙 파일과 비목이 갈린다."""
    spec = spec_for(kind)
    rules = rules or load_rules(spec)
    folder = str(folder)
    try:
        entries = sorted(os.listdir(folder))
    except OSError:
        entries = []
    candidates = [os.path.join(folder, n) for n in entries
                  if n.lower().endswith(EXCEL_SUFFIXES) and not n.startswith(("~$", "."))]
    chosen = excel if excel and os.path.isfile(excel) else (candidates[0] if candidates else "")
    roster = roster_mod.read(chosen) if chosen else roster_mod.Roster(path="", warnings=[Note(
        "폴더 바로 아래에 명단 엑셀(.xlsx)이 없습니다", level=FIX, where=f"폴더 「{os.path.basename(folder)}」 바로 아래",
        todo="명단 엑셀(.xlsx)을 폴더 바로 아래에 두고 [다시 읽기]")])
    job = Job(folder=folder, roster=roster, excel_candidates=candidates, rules=rules, kind=spec_for(kind).kind)
    if len(candidates) > 1 and not excel:
        job.warnings.append(Note("엑셀이 %d개 있어 첫 것을 읽었습니다: %s" % (len(candidates), os.path.basename(chosen)),
                                 what=f"엑셀이 {len(candidates)}개라 「{os.path.basename(chosen)}」 을 명단으로 읽었습니다",
                                 where=f"폴더 「{os.path.basename(folder)}」 바로 아래",
                                 todo="명단이 다른 엑셀이면 ③ 오른쪽 칸에서 명단 엑셀을 바꾸세요"))
    for d in _subdirs_with(folder, COMMON_DIR_WORD):
        job.common_files.extend(_files_under(d))
    person_dirs = _subdirs_with(folder, PERSON_DIR_WORD)
    files = [f for d in person_dirs for f in _files_under(d)]
    if person_dirs:
        job.person_files, job.unmatched = assign_person_files(files, person_dirs[0] if len(person_dirs) == 1 else folder, roster.people,
                                                              why=job.unmatched_why)
    if not job.common_files and not files:
        job.warnings.append(Note("공통증빙\\ · 개별증빙\\ 폴더가 비어 있거나 없습니다 — 첨부 없이 넣습니다",
                                 what="공통증빙 · 개별증빙 폴더가 비어 있거나 없어 첨부 없이 넣습니다",
                                 where=f"폴더 「{os.path.basename(folder)}」 — 이름에 '공통' · '개별' 이 든 하위 폴더",
                                 todo="첨부할 서류가 있으면 그 하위 폴더에 넣고 [다시 읽기]"))
    named = kinds.named_kind(folder)
    if named and named != spec.kind:
        job.warnings.append(Note(f"폴더 · 명단 이름으로는 {kinds.name_of(named)} 인데 {spec.name} 으로 넣습니다(비목 {spec.code}) — "
                                 "맞지 않으면 오른쪽 칸 위의 '종류' 를 바꾸세요",
                                 what=f"폴더 · 명단 이름은 {kinds.name_of(named)} 인데 {spec.name}(비목 {spec.code})으로 넣습니다",
                                 where="③ 오른쪽 칸 위 '종류'", todo=f"{kinds.name_of(named)} 이 맞으면 '종류' 를 바꾸세요"))
    job.main_summary = main_summary(roster.title, rules) if roster.title else ""
    job.pay_ym = time.strftime("%Y-%m")
    job.selected = [bool(p.name) and p.amount is not None and p.amount > 0 for p in roster.people]
    job.default_summary = job.main_summary
    return job


def keep_edits(job: Job, old: Job) -> None:
    """같은 폴더를 다시 읽을 때([다시 읽기] · 엑셀 바꾸기 · 종류 바꾸기) 사람이 고친 것을 남긴다.
    담당자 실제(2026-10-20 13:40 → 13:42): 고친 대표적요가 다시 읽기로 공문 제목으로 돌아갔고, (2026-10-21) 임시저장해 체크가 풀린
    학생들이 다시 체크돼 같은 청구서에 또 넣으려 했다. 대표적요는 종류가 같을 때만(장학금 02_ ↔ 혁신인재지원금 03_)."""
    if old.pay_ym and re.fullmatch(r"\d{4}-\d{2}", old.pay_ym):
        job.pay_ym = old.pay_ym
    job.tab = old.tab
    if old.kind == job.kind and old.main_summary and old.main_summary != old.default_summary:
        job.main_summary = old.main_summary
    # 사람이 풀었거나 넣어서 풀린 체크만 이어받는다 — 금액이 비어 앱이 저절로 푼 체크까지 이어받으면, 금액을 적고 [다시 읽기] 해도
    # 그 학생이 빠진 채 넣어졌다(2026-11-16 검수). 앱이 처음에 켜 두었던(이름 · 금액이 있던) 사람의 체크가 풀린 것만 센다.
    unchecked = {(_squash(p.name), p.student_no, _squash(p.course))
                 for p, on in zip(old.people, old.selected) if not on and bool(p.name) and p.amount is not None and p.amount > 0}
    for i, p in enumerate(job.people):
        if (_squash(p.name), p.student_no, _squash(p.course)) in unchecked:
            job.selected[i] = False


# ── ERP 흐름 ──────────────────────────────────────────────────────────────
@dataclass
class PersonResult:
    index: int
    name: str
    status: str = "waiting"          # planned · saved · present(이미 청구내역에 있어 넣지 않음) · stopped · failed
    lines: list[str] = field(default_factory=list)
    note: str = ""
    # 화면의 결과 표가 쓰는 값 — 글 줄(lines)을 다시 쪼개지 않게 따로 둔다
    student_no: str = ""
    course: str = ""
    amount: int | None = None
    summary: str = ""
    files: list[str] = field(default_factory=list)     # 공통 먼저, 그다음 개별
    common_count: int = 0
    # 저장은 했지만 [신청] 전에 사람이 ERP 에서 봐야 할 것 — 담당자 결정(2026-10-14): 소득구분이 앱으로 안 바뀌면
    # 멈추지 말고 그대로 임시저장한 뒤 신청 전 확인 목록으로 알린다
    review: list[str] = field(default_factory=list)
    # 미리 보기에서 이 줄에 볼 것(checks.Note) — 명단 줄의 문제는 Job.problems() 쪽에 있다(같은 것을 두 번 세지 않게)
    notes: list = field(default_factory=list)


@dataclass
class ScholarshipReport:
    dry_run: bool
    results: list[PersonResult] = field(default_factory=list)
    blocked: str = ""
    stopped: bool = False
    messages: list[str] = field(default_factory=list)
    check: object = None                 # 신청 전 대조(sheet_check.SheetCheck) — 넣기를 마친 뒤 청구내역 표를 다시 읽은 것

    @property
    def saved(self) -> int:
        return sum(1 for r in self.results if r.status == "saved")

    @property
    def present(self) -> int:
        return sum(1 for r in self.results if r.status == "present")

    @property
    def skipped(self) -> int:
        """노란 띠의 [이 건 넘기기] 로 넘긴 사람 — 체크가 남아 다시 누르면 넣는다."""
        return sum(1 for r in self.results if r.status == "skipped")

    def review_items(self) -> list[str]:
        """[신청] 전에 ERP 에서 확인할 것 — 결과 창 · 진행 기록 · 로그에 그대로 보인다."""
        return [f"{r.index + 1}. {r.name} — {item}" for r in self.results for item in r.review]

    def lines(self) -> list[str]:
        out = ["미리 보기 (ERP 에 넣지 않음)" if self.dry_run else f"ERP 임시저장 {self.saved}명"
               + (f" · 이미 청구내역에 있어 건너뜀 {self.present}명" if self.present else "")
               + (f" · 넘김 {self.skipped}명" if self.skipped else "") + (" — 멈춤" if self.stopped else "")]
        if self.blocked:
            out.append("✗ " + self.blocked)
        review = self.review_items()
        if review:
            out.append(f"신청 전 확인할 것 {len(review)}건:")
            out.extend("  ! " + item for item in review)
        if self.check is not None:
            out.append("신청 전 대조: " + self.check.heading())
            out.extend("  ! " + item for item in self.check.problems)
        for r in self.results:
            mark = {"saved": "✓", "present": "=", "planned": "·", "stopped": "■", "failed": "✗", "skipped": "–"}.get(r.status, "·")
            out.append(f"{mark} {r.index + 1}. {r.name}" + (f" — {r.note}" if r.note else ""))
            out.extend("    " + line for line in r.lines)
        if not self.dry_run:
            out.append("사람이 할 것: ERP 에서 청구내역을 검토하고 [신청] 을 직접 누르세요 — 앱은 누르지 않습니다")
        return out


Ask = Callable[[str], bool]       # 사람에게 묻는다 — True 면 [계속], False 면 [멈추기]


def _state(frame, ids) -> dict:
    state = read_state(frame, list(ids))
    return {k: (state.get(k) or {}).get("value", "") for k in ids}


def _set(frame, kind: str, element_id: str, value: str) -> dict:
    try:
        return frame.evaluate(SET_SELECT_JS if kind == "select" else SET_TEXT_JS, [element_id, value])
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}


def _squash(text) -> str:
    """이름 · 경로 비교용 — 공백뿐 아니라 줄 안의 줄바꿈 · 탭 · 줄바꿈 없는 공백(NBSP)까지 걷어낸다."""
    return re.sub(r"\s+", "", str(text or ""))


def _digits(text: str) -> str:
    return re.sub(r"\D", "", str(text or ""))


# 계좌처럼 생긴 숫자 — 하이픈으로 묶인 것(110-594-395796) 또는 10~14자리 한 덩어리(30120104410673)
_ACCOUNT_RE = re.compile(r"(?<![\d-])\d{2,6}(?:-\d{2,8}){1,4}(?![\d-])|(?<!\d)\d{10,14}(?!\d)")


def _pdf_texts(paths: list[str], pages: int = 8) -> list[str]:
    """PDF 글자(pypdf — AI 를 쓰지 않는다). 그림으로만 된 PDF(스캔)는 글자가 없어 빈 글. 깨진 PDF · PDF 가 아닌 파일은 뺀다."""
    try:
        import pypdf
    except Exception:  # noqa: BLE001
        return []
    out = []
    for path in paths:
        if not str(path).lower().endswith(".pdf"):
            continue
        try:
            reader = pypdf.PdfReader(str(path))
            out.append("\n".join((page.extract_text() or "") for page in reader.pages[:pages]))
        except Exception:  # noqa: BLE001 — 깨진 PDF 는 건너뛴다
            continue
    return out


def accounts_in_files(paths: list[str], pages: int = 8) -> tuple[set[str], int]:
    """개별증빙 PDF 글자에서 계좌처럼 생긴 숫자를 모은다(숫자만). (찾은 것, 글자를 읽을 수 있었던 PDF 수).

    학생이 낸 '근로장학금 지출자료' 에 계좌가 적혀 있다. 그림으로만 된 PDF(스캔)는 글자가 없어 못 읽는다 — 그때는 읽은 수가 0.
    전화번호 · 주민번호도 섞여 들어오지만 특정 계좌가 '들어 있는지' 만 보므로 상관없다."""
    found: set[str] = set()
    texts = [t for t in _pdf_texts(paths, pages) if t.strip()]
    for text in texts:
        for hit in _ACCOUNT_RE.finditer(text):
            digits = re.sub(r"\D", "", hit.group())
            if 10 <= len(digits) <= 16:
                found.add(digits)
    return found, len(texts)


# 학번 — 9자리, 20 으로 시작(입학 연도). 명단 학번이 9자리다(CLAUDE.md 14절 '명단 엑셀 모양')
_STUDENT_NO_RE = re.compile(r"(?<![\d-])(20\d{7})(?![\d-])")


def student_numbers_in_files(paths: list[str], pages: int = 8) -> tuple[list[str], int]:
    """개별증빙 PDF 글자에서 학번처럼 생긴 9자리 숫자 — 많이 나온 것부터. (학번 후보, 글자를 읽을 수 있었던 PDF 수).
    학생이 낸 장학금 지급 청구서 · 지원금 신청서에 학번이 있다. 다른 학생 학번이 섞일 수 있어 부르는 쪽이 이름까지 맞는 줄만 고른다."""
    counts: dict[str, int] = {}
    texts = [t for t in _pdf_texts(paths, pages) if t.strip()]
    for text in texts:
        for hit in _STUDENT_NO_RE.finditer(text):
            counts[hit.group(1)] = counts.get(hit.group(1), 0) + 1
    return sorted(counts, key=lambda n: (-counts[n], n)), len(texts)


_HANGUL_RE = re.compile(r"[가-힣]")
_LATIN_RE = re.compile(r"[A-Za-z]")


def latin_name(text: str) -> str:
    """영문 이름이면 그 글자, 아니면 ''. 외국인 학생은 은행 예금주가 'SUNATULLAEV GO' 처럼 영문이다(실제 시험 2026-10-14 18:25)."""
    t = str(text or "").strip()
    return t if _LATIN_RE.search(t) and not _HANGUL_RE.search(t) else ""


def foreign_reason(vw_ssn: str, owners: list[str], nation: str = "") -> str:
    """외국인 학생으로 볼 까닭(글) — 아니면 ''. 주민번호 칸의 뒷자리 첫 숫자 → 명단의 국적 열(담당자가 적은 것) →
    (숫자가 안 보일 때만) 영문 예금주 순으로 본다. nation 은 명단 국적 중 외국인 것만(Person.foreign_nation)."""
    m = re.search(r"-\s*(\d)", str(vw_ssn or ""))
    if m and m.group(1) in FOREIGN_SSN_DIGITS:
        return "외국인등록번호"
    if nation:
        return f"명단 국적 {nation}"
    if m:
        return ""
    latin = next((latin_name(o.split(":", 1)[-1]) for o in owners if latin_name(o.split(":", 1)[-1])), "")
    return f"예금주가 영문 이름({latin})" if latin else ""


def _same(a, b) -> bool:
    return re.sub(r"\s+", "", str(a or "")) == re.sub(r"\s+", "", str(b or ""))


def _select_text(frame, element_id: str) -> str:
    return ((read_state(frame, [element_id]).get(element_id) or {}).get("text", "")) or ""


def _ensure_income(frame, wait, log, result: PersonResult, when: str) -> tuple[bool, str]:
    """소득구분이 '장학금' 이 아니면 다시 고른다.

    담당자 첫 시험(2026-10-14 15:34): 비목 다음에 '장학금' 으로 골랐는데(✓) 첨부까지 마친 뒤 저장 전 검사에서는 다른 값이었다.
    소득자를 고르면 ERP 가 소득구분을 그 사람의 기본값으로 되돌리는 것으로 보인다(추정 — 어느 단계인지는 로그의 이 줄로 본다).
    그래서 소득자를 고른 뒤와 저장 직전에 다시 보고 고친다. 고쳐지지 않으면 사람에게 묻는다(_ask_until)."""
    now = _select_text(frame, "INCM_DIV_CD")
    if _same(now, INCOME_KIND):
        return True, now
    log("소득구분이 '%s' 로 바뀌어 있어 다시 '%s' 로 고릅니다 (%s)" % (now or "비어 있음", INCOME_KIND, when))
    r = _set(frame, "select", "INCM_DIV_CD", INCOME_KIND)
    wait(0.4)
    after = _select_text(frame, "INCM_DIV_CD")
    if _same(after, INCOME_KIND):
        result.lines.append(f"✓ 소득구분 장학금 ({when} '{now or '비어 있음'}' 이어서 다시 고름)")
        return True, after
    return False, (f"소득구분이 '{after or now or '비어 있음'}' 입니다"
                   + ("" if r.get("ok") else f" — 다시 고르지 못함: {r.get('why', '')}"))


def new_result(job: Job, index: int, status: str = "waiting") -> PersonResult:
    p = job.people[index]
    return PersonResult(index=index, name=p.name, status=status, student_no=p.student_no, course=p.course,
                        amount=p.amount, summary=job.row_summary(index), files=job.files_for(index),
                        common_count=len(job.common_files))


def plan_person(job: Job, index: int) -> PersonResult:
    p = job.people[index]
    files = job.files_for(index)
    result = new_result(job, index, "planned")
    result.lines = [f"학번 {p.student_no or '—'} · 청구액 {p.amount:,}원" if p.amount else f"학번 {p.student_no or '—'} · 청구액 —",
                    f"적요: {job.row_summary(index)}",
                    f"첨부 {len(files)}개" + (": " + " · ".join(os.path.basename(f) for f in files[:6]) if files else "")]
    if p.foreign_nation:
        result.lines.append(f"국적 {p.nation}(명단) — 넣을 때 앱이 ERP 국적조회에서 고릅니다(못 고르면 노란 띠로 묻습니다)")
    who = f"{p.name}" + (f"({p.course})" if p.course else "")
    notes = []
    if (job.person_files or job.unmatched) and not job.person_files.get(index):
        notes.append(Note("개별증빙 없음 — 공통증빙만 붙습니다", what=f"{who} — 개별증빙이 없어 공통증빙만 붙습니다",
                          where="개별증빙 폴더", person=index,
                          todo="이 학생 서류가 있으면 파일 이름(또는 하위 폴더 이름)에 이름을 넣고 [다시 읽기]. 원래 없으면 그대로"))
    shared = job.shared_course_files(index)
    if shared:
        # TA 교과목 여럿인 학생 — 교과목 이름이 없는 파일은 개인 서류로 보고 모든 교과목 줄에 붙인다. 다른 과목 증빙이면 파일 이름에 교과목을 넣어야 한다
        names = " · ".join(os.path.basename(f) for f in shared[:4])
        notes.append(Note("교과목 이름이 없는 개별증빙 %d개는 이 학생의 교과목 줄 모두에 붙습니다(다른 과목 서류면 파일 이름에 교과목을 넣으세요): %s"
                          % (len(shared), names), what=f"{who} — 교과목 이름이 없는 개별증빙 {len(shared)}개가 이 학생의 교과목 줄 모두에 붙습니다",
                          where="개별증빙 폴더의 파일: " + names, person=index,
                          todo="한 과목 서류면 파일 이름에 교과목을 넣고 [다시 읽기]. 모든 과목에 쓰는 개인 서류면 그대로"))
    if p.foreign_nation:
        notes.append(Note(f"외국인({p.nation}) — 국적은 앱이 고름", level=INFO, what=f"{who} — 외국인 학생(국적 {p.nation})",
                          where=f"{job.roster.where} {p.row}행 — 국적 칸", person=index,
                          todo="할 일 없음 — 넣을 때 앱이 ERP 국적조회에서 고릅니다(못 고르면 노란 띠로 묻습니다)"))
    result.notes = notes
    texts = ([p.note] if p.note else []) + [str(n) for n in notes]
    if texts:
        result.note = " · ".join(texts)
    return result


def run(page, frame, job: Job, log: Callable[[str], None], ask: Ask, wait: Callable[[float], None] = time.sleep,
        messages: list[str] | None = None, should_stop: Callable[[], bool] = lambda: False,
        on_person: Callable[[int, str, str], None] | None = None, dry_run: bool = True,
        auto_pick: bool = True, open_sheet: Callable[[], tuple] | None = None) -> ScholarshipReport:
    """고른 사람을 차례로 넣는다. dry_run 이면 계획만. on_person(index, 상태, 설명)으로 진행을 알린다.
    open_sheet() 는 다른 청구서가 떠 있을 때 새 청구서를 띄운다 — (됐는지, 글, 새 작성 프레임). None 이면 사람에게 묻기만 한다."""
    # messages 는 ERP 알림을 받는 쪽(session)이 채우는 살아 있는 목록이다. 학생마다 비우고 보고서에 옮겨 둔다 —
    # 앞 학생의 '저장되었습니다' 가 남아 있으면 다음 학생의 저장이 끝나기 전에 끝난 것으로 볼 수 있다.
    live = messages if messages is not None else []
    report = ScholarshipReport(dry_run=dry_run)
    chosen = job.chosen()
    log("%s 청구 %s — %d명" % (job.spec.name, "미리 보기" if dry_run else "시작", len(chosen)))
    for line in job.summary_lines():
        log("  " + line)
    if dry_run:
        report.results = [plan_person(job, i) for i in chosen]
        return report
    notify = on_person or (lambda _i, _s, _d: None)
    # 폴더마다 청구서 하나 — 작성 화면이 다른 폴더의 청구서(이미 저장된 줄이 있는)면 섞이지 않게 새 청구서를 띄우게 한다
    ok, frame, why = _ensure_own_sheet(page, frame, job, ask, wait, log, open_sheet)
    if not ok:
        report.blocked = why
        report.stopped = True
        log("%s 청구 멈춤 — %s" % (job.spec.name, why))
        return report
    already = _already_on_sheet(frame, job, chosen, log) if why != "새 청구서" else {}
    # 노란 띠에 [이 건 넘기기](담당자 2026-12-16 — claims/skip.py) — 그 사람의 첨부가 작성 화면에 아직 없고 국적을 바꾸지 않았을 때만
    person_ask = skip.offering(ask, lambda: _clean_person(frame))
    for index in chosen:
        if index in already:
            result = new_result(job, index)
            result.status = "present"
            result.note = "이미 이 청구서의 청구내역(줄 %s)에 있어 넣지 않았습니다" % ", ".join(str(r + 1) for r in already[index])
            result.lines.append("= " + result.note)
            report.results.append(result)
            notify(index, "present", result.note)
            continue
        if should_stop():
            report.stopped = True
            break
        p = job.people[index]
        notify(index, "running", "")
        result = new_result(job, index)
        live.clear()
        try:
            ok, note = _run_person(page, frame, job, index, log, person_ask, wait, live, result, auto_pick,
                                   first=not any(r.status == "saved" for r in report.results))
        except skip.SkipItem:
            ok, note = _after_skip(page, frame, p.name, log)
            result.lines.append(note)
        except Exception as error:  # noqa: BLE001 — 한 사람에서 터져도 어디까지 됐는지는 알려 준다
            log("%s 청구 오류(%s)\n%s" % (job.spec.name, p.name, traceback.format_exc()))
            ok, note = False, "오류: " + (str(error).splitlines()[0][:100] if str(error) else type(error).__name__)
        report.messages.extend(live)
        live.clear()
        result.note = note
        result.status = "skipped" if ok == "skipped" else "saved" if ok else "stopped"
        report.results.append(result)
        notify(index, "review" if result.status == "saved" and result.review else result.status, note)     # 저장했지만 신청 전 확인할 것이 있다
        if result.status == "skipped":
            continue
        if not ok:
            report.stopped = True
            log("%s 청구 멈춤 — %d. %s: %s" % (job.spec.name, index + 1, p.name, note))
            break
    log("%s 청구 끝 — 임시저장 %d명%s" % (job.spec.name, report.saved, " (멈춤)" if report.stopped else ""))
    for item in report.review_items():
        log("  신청 전 확인: " + item)
    if report.saved or report.present:
        report.check = check_sheet(frame, job, log, wait, partial=report.stopped or bool(report.skipped))
    return report


def _clean_person(frame) -> bool:
    """작성 화면에 [저장] 하지 않은 그 사람의 첨부가 없고 국적도 기본(KR)인가 — 아니면 넘기지 않는다(다음 사람의 [저장] 에 첨부가 함께 들어가고,
    다음 사람이 내국인이면 앱은 국적을 되돌리지 않는다)."""
    return attach.file_count(frame) == 0 and _state(frame, ["NATION_CD"])["NATION_CD"] in ("", "KR")


def _after_skip(page, frame, name: str, log) -> tuple[object, str]:
    """[이 건 넘기기] 뒤 — 그 사람에서 앱이 연 창(소득자 · 국적 · 파일등록)을 닫고(창 닫기) 첨부가 작성 화면에 없으면 넘긴다. 다음 사람은 탭 · 비목 ·
    소득구분 · 소득자부터 다시 넣으므로 넘긴 사람의 칸은 덮인다."""
    from .payee import close_stale, find_popup
    if page is not None:
        for probe, what in ((person.POPUP_PROBE_JS, "소득자 창"), (nation_mod.POPUP_PROBE_JS, "국적조회 창"), (attach.POPUP_PROBE_JS, "파일등록 창")):
            popup = find_popup(page.context, probe)
            if popup is not None:
                close_stale(popup, lambda _m: None, what)
    try:
        clean = _clean_person(frame)
    except Exception:  # noqa: BLE001 — 화면을 못 읽으면 넘기지 않는다
        clean = False
    if not clean:
        log(f"[이 건 넘기기] — {name}: 작성 화면에 이 사람의 첨부가 이미 들어가(또는 국적을 바꿔) 넘기지 않고 멈춥니다")
        return False, "넘기려 했지만 작성 화면에 이 사람의 첨부가 이미 들어가(또는 국적을 바꿔) 멈춤 — 이 사람을 마저 넣고 [저장] 하거나 그 입력을 지운 뒤 다시 누르세요"
    log(f"[이 건 넘기기] — {name}: 넘기고 다음 사람부터 넣습니다")
    return "skipped", skip.SKIPPED_NOTE


def _already_on_sheet(frame, job: Job, chosen: list[int], log) -> dict[int, list[int]]:
    """이 폴더의 청구서에 이어 넣기 전에 — 이번에 넣을 사람 중 이미 청구내역에 있는 사람 {index: [줄]}. ERP 화면이 기준이다.

    담당자 실제(2026-10-21): 4명을 다 넣은 뒤 폴더를 다시 읽자(체크가 다시 다 켜짐) 앱이 같은 청구서(결의번호 336)에 '이어서' 4명을
    또 넣으려 했다(그때는 소득자를 못 찾아 멈춰 두 번 들어가지 않았다). 앱 기록이 아니라 화면의 청구내역으로 본다 — ERP 에서 줄을
    지웠으면 다시 넣는 것이 맞다. 같은 이름 · 같은 금액 줄이 둘인 사람(TA 교과목 둘)도 줄 수만큼만 건너뛴다(sheet_check.match_rows)."""
    from . import sheet_check
    rows = _read_sheet(frame)[1]
    if not rows:
        return {}
    hits = sheet_check.present(job, rows)
    out = {i: hits[i] for i in chosen if i in hits}
    if out:
        log("%s — 청구내역 %d줄 중 이번에 넣을 사람 %d명이 이미 있어 건너뜁니다: %s" % (
            job.spec.name, len(rows), len(out), ", ".join(f"{i + 1}. {job.people[i].name}" for i in out)))
    return out


def check_sheet(frame, job: Job, log: Callable[[str], None], wait=None, partial: bool = False):
    """신청 전 대조 — 청구내역 표를 다시 읽어 명단과 맞춘다(sheet_check.py). 읽기만 한다."""
    from . import sheet_check
    check = sheet_check.read_and_compare(frame, job, wait, partial=partial)
    log("신청 전 대조: " + check.heading())
    for line in check.lines:
        log("  " + line)
    for item in check.problems:
        log("  ! " + item)
    return check


# 청구내역 표의 저장된 줄(행마다 CUR_REQ 라디오, 실측 ⑤)의 글자 — 읽기만. 적요가 그 줄에 들어 있다.
# 새 청구서의 표에도 선택 칸만 있는 빈 줄이 하나 있다(실측 ① '행 1 = 빈 행') — 글자(한글 · 영문)가 없는 줄은 저장된 줄이 아니다.
# 저장된 줄에는 청구종류 · 소득구분 · 비목 · 적요 글자가 늘 있다. 담당자 실제 시험(2026-10-19)에서 이 빈 줄을 '청구내역 1줄' 로 세어
# 새로 띄운 청구서를 '이미 저장된 다른 청구서' 로 보고 넣지 않았다.
# 적요 칸은 길면 '…_ ...' 로 잘려 보인다(같은 날 실제 화면) — 칸의 title 에 전체 글이 있으면 줄 글자 뒤에 붙여 둔다(빈 줄 판정은 보이는 글자로만).
SHEET_ROWS_JS = """() => Array.from(document.querySelectorAll('input[name=CUR_REQ]')).map(r => {
  const tr = r.closest('tr'); if (!tr) return '';
  const text = (tr.innerText || tr.textContent || '').replace(/\\s+/g, ' ').trim();
  if (!/[가-힣A-Za-z]/.test(text) || /조회된.*없|내역이 없|데이터가 없/.test(text)) return '';
  const titles = [tr, ...Array.from(tr.querySelectorAll('[title]'))].map(e => (e.getAttribute('title') || '').replace(/\\s+/g, ' ').trim())
    .filter(t => t && !text.includes(t));
  return titles.length ? text + ' ' + titles.join(' ') : text; }).filter(t => t)"""


def sheet_owner(job: Job, req_cnt: str, rows: list[str], appr: str = "") -> tuple[bool, str]:
    """작성 화면의 청구서가 이 폴더 것인지(또는 새 청구서인지). (이어도 되는지, 근거).

    결의번호(#REQ_CNT)는 첫 [저장] 에 생긴다(실측 ⑤) — 결의번호가 없고 진행구분이 임시저장(40)이 아니면 아직 저장되지 않은 새 청구서다.
    표의 줄 수만 보고 판단하지 않는다(새 청구서의 빈 줄을 저장된 줄로 센 적이 있다, 2026-10-19)."""
    req_cnt = (req_cnt or "").strip()
    if not req_cnt and (appr or "").strip() != "40":
        return True, "새 청구서"
    from . import record
    # 앱 기록의 결의번호는 진짜로 넣은 것 — 시험일 때는 이번 시험에서 저장한 결의번호(marked 가 바꿔 넣은 job.req_cnt)만 본다
    known = job.req_cnt or ("" if job.test_mode else str((record.previous(job.folder) or {}).get("req_cnt") or ""))
    if req_cnt and known and req_cnt == known:
        return True, f"이 폴더의 청구서(결의번호 {req_cnt})에 이어서"
    main = re.sub(r"\s+", "", job.main_summary or "")
    test_mark = re.sub(r"\s+", "", TEST_PREFIX)
    if not job.test_mode and any(test_mark in re.sub(r"\s+", "", t) for t in rows):
        # 시험 청구서의 줄 '[시험] 02_…' 에도 진짜 대표적요 '02_…' 가 들어 있다 — 진짜 줄을 시험 청구서에 잇지 않는다
        return False, f"작성 화면이 시험 청구서입니다(결의번호 {req_cnt or '?'} · 청구내역 {len(rows)}줄)"
    from . import sheet_check
    if rows and main and sheet_check.belongs(job, rows):
        return True, f"이 폴더의 청구서(청구내역 {len(rows)}줄의 적요가 이 명단의 적요와 같음)에 이어서"
    return False, f"작성 화면이 이미 저장된 다른 청구서입니다(결의번호 {req_cnt or '?'} · 청구내역 {len(rows)}줄)"


def _read_sheet(frame) -> tuple[str, list[str], str]:
    try:
        rows = [str(t) for t in (frame.evaluate(SHEET_ROWS_JS) or [])]
    except Exception:  # noqa: BLE001 — 읽지 못하면 줄 없음으로
        rows = []
    state = _state(frame, ["REQ_CNT", "APPR_DIV_CD"])
    return state["REQ_CNT"], rows, state["APPR_DIV_CD"]


def _ensure_own_sheet(page, frame, job: Job, ask: Ask, wait, log, open_sheet=None) -> tuple[bool, object, str]:
    """넣기 전에 — 작성 화면이 새 청구서이거나 이 폴더의 청구서인지. 아니면 앱이 새 청구서를 띄우고(open_sheet, 담당자 허락 2026-10-19 —
    결의서 목록의 [일반청구]), 그래도 아니면 새 청구서를 띄우게 묻고 띄운 화면을 다시 찾는다."""
    if not wait_until(lambda: frame.evaluate(PROBE_JS) is True, wait, tries=20):
        return True, frame, ""                                    # 화면을 못 읽으면 사람 단계(_run_person)가 알린다
    ok, why = sheet_owner(job, *_read_sheet(frame))
    if not ok and open_sheet is not None:
        log("%s — %s" % (job.spec.name, why))
        try:
            opened, note, fresh = open_sheet()
        except Exception as error:  # noqa: BLE001 — 띄우지 못하면 사람에게 묻는 길로
            opened, note, fresh = False, str(error).splitlines()[0][:80] if str(error) else "새 청구서를 띄우지 못함", None
        if opened and fresh is not None:
            frame = fresh
            ok, why = sheet_owner(job, *_read_sheet(frame))
        else:
            log("새 청구서를 앱이 띄우지 못함: " + note)
    asks = 0
    while not ok and asks < MAX_ASKS:
        asks += 1
        log("%s — %s" % (job.spec.name, why))
        if not ask(f"{job.spec.name} '{job.main_summary}' — {why}. 이 폴더의 사람이 다른 청구서에 섞이지 않게, ERP 에서 새 청구서"
                   "(작성 화면의 [새 청구서] 또는 결의서내역 → [일반청구])를 띄운 뒤 [계속]."):
            return False, frame, why + " — 멈춤"
        wait(0.5)
        try:
            from .form import wait_for_form
            _page, found = wait_for_form(page.context, tries=6, log=log)
            frame = found or frame
        except Exception:  # noqa: BLE001 — 가짜 창(테스트) · 닫힌 창이면 그대로
            pass
        ok, why = sheet_owner(job, *_read_sheet(frame))
    if not ok:
        return False, frame, why + " — 새 청구서를 띄운 뒤 다시 누르세요"
    log("%s — %s" % (job.spec.name, why))
    return True, frame, why


def _ask_until(check: Callable[[], tuple[bool, str]], ask: Ask, message_for: Callable[[str], str],
               wait: Callable[[float], None]) -> tuple[bool, str]:
    """check 가 (True, ·) 를 줄 때까지 사람에게 묻는다. [멈추기] 면 (False, 이유)."""
    ok, why = check()
    asks = 0
    while not ok and asks < MAX_ASKS:
        asks += 1
        if not ask(message_for(why)):
            return False, why + " — 멈춤"
        wait(0.5)
        ok, why = check()
    return ok, why


def _run_person(page, frame, job: Job, index: int, log, ask: Ask, wait, messages: list[str],
                result: PersonResult, auto_pick: bool, first: bool = False) -> tuple[bool, str]:
    p = job.people[index]
    summary = job.row_summary(index)
    log("── %d. %s (학번 %s · %s원)" % (index + 1, p.name, p.student_no or "—", f"{p.amount:,}" if p.amount else "—"))

    # 0. 작성 화면 — [저장] 뒤에는 프레임이 다시 열린다(실측 ⑤). 다 뜰 때까지 기다린다
    if not wait_until(lambda: frame.evaluate(PROBE_JS) is True, wait, tries=40):
        return False, "작성 화면이 다시 뜨지 않음"

    spec = job.spec
    who = "소득자"

    # 1. 탭 — 장학금 · 혁신인재지원금은 인건비(소득성 경비) 탭(저장 뒤 일반청구 탭으로 돌아가므로 사람마다 누른다, 실측 ⑤)
    clicked = frame.evaluate(CLICK_ID_JS, TAB_ID)
    if not clicked.get("ok"):
        return False, "인건비(소득성 경비) 탭을 누르지 못함: " + str(clicked.get("why", ""))
    if not wait_until(lambda: _state(frame, ["TAB_GB"])["TAB_GB"] == TAB_VALUE, wait, tries=20):
        return False, "인건비(소득성 경비) 탭으로 바뀌지 않음"
    wait(0.3)

    # 2. 비목 → 소득구분 (인건비구분 라디오는 건드리지 않는다)
    category = job.pay_category
    r = _set(frame, "select", "PAY_EXP_CD", category)
    if not r.get("ok"):
        return False, f"비목을 '{category}' 으로 고르지 못함: " + str(r.get("why", ""))
    wait(0.6)                                                   # 비목을 고르면 잔액·인건비구분이 다시 그려진다
    r = _set(frame, "select", "INCM_DIV_CD", spec.income)
    if not r.get("ok"):
        return False, f"소득구분을 '{spec.income}' 으로 고르지 못함: " + str(r.get("why", ""))
    result.lines.append(f"✓ 비목 {category} · 소득구분 {spec.income}")

    # 3. 소득자 — 학번이 맞는 행 하나면 앱이, 아니면 사람
    want = {"no": p.student_no}                  # 개별증빙의 학번으로 고르면 그 학번(_recheck_student_no)

    def person_ok() -> tuple[bool, str]:
        s = _state(frame, ["RCV_CD", "RCV_NM"])
        if want["no"] and _digits(s["RCV_CD"]) == want["no"]:
            return True, ""
        if not want["no"] and _squash(s["RCV_NM"]) == _squash(p.name):
            return True, ""
        return False, f"작성 화면의 {who}가 {p.name}({want['no'] or '학번 없음'}) 이 아님 (지금: {s['RCV_NM'] or '—'} {s['RCV_CD'] or ''})"

    found = None
    if auto_pick and not _digits(p.student_no):
        # 명단에 학번 · 사번이 없으면 그 사람 개별증빙의 번호로 먼저 — 번호가 있으면 번호로 먼저, 없으면 이름으로(담당자 2026-11-11).
        # 전에는 이름으로 먼저 찾고(명단에 학번이 없어 고르지 않음) 그다음에야 개별증빙의 학번으로 찾았다
        found = _search_by_evidence(page, frame, job, index, log, wait, messages, result, want, first=True)
    if found is None:
        found = person.search(page, frame, p.name, p.student_no, log, wait=wait, messages=messages, tab=job.tab, auto_pick=auto_pick)
        result.lines.extend(found.lines())
        if auto_pick and _digits(p.student_no) and not found.picked and _not_found(found.pick_note) and not person_ok()[0]:
            found = _recheck_student_no(page, frame, job, index, log, wait, messages, result, want) or found
    ok, why = _ask_until(person_ok, ask, lambda w: ("%d. %s — %s 팝업에서 %s 을(를) 고르고 [확인] 을 누른 뒤 [계속] 을 누르세요. "
                                                    "팝업이 닫혀 있으면 작성 화면의 돋보기를 눌러 여세요.\n(%s)"
                                                    % (index + 1, p.name, who, p.name, found.pick_note or found.note or w)), wait)
    if not ok:
        return False, f"{who}를 고르지 못함"
    wait(0.5)

    _ensure_income(frame, wait, log, result, "소득자를 고른 뒤")      # 안 바뀌어도 여기서는 넘어간다 — 저장 직전에 다시 본다

    # 3-1. 외국인 학생이면 국적 — 국적 칸은 인건비 탭에만 있다(14절 표)
    s = _state(frame, ["VW_SSN", "OWNR", "OWNR_INQ_RSLT"])
    foreign = foreign_reason(s["VW_SSN"], [s["OWNR"], s["OWNR_INQ_RSLT"]], p.foreign_nation)
    if foreign:
        log("외국인 학생으로 봄: %d. %s (%s)" % (index + 1, p.name, foreign))
        ok, why = _ensure_nation(page, frame, ask, wait, index, p, foreign, "소득자를 고른 뒤", result, log, messages, auto_pick)
        if not ok:
            return False, why
        result.lines.append("✓ 국적 " + why)

    # 4. 계좌 대조 · 예금주조회 결과 — 소득자를 고르면 ERP 가 인적정보에 등록된 은행 · 계좌를 채운다. 늦게 채워질 수 있어 잠깐 기다린다.
    #    ERP 계좌가 비었거나 명단과 다르면 지급내역(명단) · 개별증빙의 계좌를 넣는다(담당자 2026-10-14 — 실제 시험 19:47 에서
    #    인적정보에 계좌가 없는 학생이 있었고, 앱이 빈 계좌로 [예금주조회] 를 눌러 '은행/계좌번호는 필수' 알림으로 멈췄다).
    #    은행이 '해당없음' 이어도 예금주조회가 같은 알림을 내므로 은행도 본다. 담당자는 "계좌 정상" 이라 했다 — ERP 가 늦게 채웠을 수도 있어
    #    기다리는 시간(~3초)을 두고, 그래도 비었으면 명단 값을 넣는다. 무엇을 보고 정했는지 로그에 남긴다.
    #    ERP 가 이미 '성공:학생이름' 을 채웠으면 은행 · 계좌가 확인된 것이니 은행 칸 글자는 따지지 않는다.
    def account_shown() -> bool:
        now = _state(frame, ["ACCT_NO", "OWNR_INQ_RSLT"])
        return bool(_digits(now["ACCT_NO"])) and bool(_bank_shown(frame) or _owner_result_ok(now["OWNR_INQ_RSLT"], p.name)[0])

    wait_until(account_shown, wait, tries=12)
    s = _state(frame, ["ACCT_NO", "BNK_CD", "OWNR", "OWNR_INQ_RSLT"])
    s["BANK"] = _bank_shown(frame)
    s["BANK_OK"] = bool(s["BANK"]) or _owner_result_ok(s["OWNR_INQ_RSLT"], p.name)[0]
    log("%s를 고른 뒤 ERP 계좌: 은행 %s · 계좌 %s · 예금주 %s · 예금주조회 %s" % (
        who, s["BANK"] or "(비어 있음)", s["ACCT_NO"] or "(비어 있음)", s["OWNR"] or "(비어 있음)", s["OWNR_INQ_RSLT"] or "(비어 있음)"))
    changed_account = False
    if not _digits(s["ACCT_NO"]) or not s["BANK_OK"] or (p.account_digits and p.account_digits != _digits(s["ACCT_NO"])):
        ok, why, changed_account = _use_document_account(frame, job, index, s, log, ask, wait, result)
        if not ok:
            return False, why
    else:
        result.lines.append("✓ 계좌 %s (명단과 %s)" % (s["ACCT_NO"] or "—", "같음" if p.account_digits else "대조 안 함"))

    def owner_ok() -> tuple[bool, str]:
        return _owner_result_ok(_state(frame, ["OWNR_INQ_RSLT"])["OWNR_INQ_RSLT"], p.name)

    # 예금주조회 — 소득자를 고르면 ERP 가 대개 '성공:이름' 을 채워 둔다. 아니거나 계좌를 바꿨으면 앱이 [예금주조회] 를 누르고,
    # 새 결과가 '성공:학생이름' 이 아니면 사람에게 맡긴다(담당자 결정 2026-10-14).
    ok, why = (False, "계좌를 바꿈") if changed_account else owner_ok()
    if ok:
        result.lines.append("✓ 예금주조회 " + why)
    else:
        ok, detail = _press_owner_check(frame, p, log, wait, messages, why)
        if ok:
            result.lines.append("✓ 예금주조회(앱이 누름) " + detail)
        else:
            def owner_message(w: str) -> str:
                return ("%d. %s — 앱이 [예금주조회] 를 눌렀지만 '성공' 이 나오지 않았습니다(%s). ERP 에서 계좌를 확인하고 [예금주조회] 로 "
                        "'성공' 이 나오면 [계속], 아니면 [멈추기]." % (index + 1, p.name, w))
            # 한 번은 꼭 묻는다 — 남은 '성공' 글이 바꾸기 전 계좌의 것일 수 있어 결과 칸만 보고 넘어가지 않는다
            if not ask(owner_message(detail)):
                return False, "예금주조회 '성공' 을 확인하지 못함 — 멈춤"
            ok, why = _ask_until(owner_ok, ask, owner_message, wait)
            if not ok:
                return False, "예금주조회 '성공' 을 확인하지 못함 — 멈춤"
            result.lines.append("✓ 예금주조회(사람이 확인) " + why)

    _fill_owner_name(frame, p, log, result)
    owner = latin_name(_state(frame, ["OWNR_INQ_RSLT"])["OWNR_INQ_RSLT"].split(":", 1)[-1])
    if owner:
        item = f"예금주가 영문 이름({owner})이라 {p.name} 과(와) 같은 사람인지 앱이 맞춰 보지 못함 — 신분증·통장과 같은지 확인한 뒤 [신청]"
        result.review.append(item)
        log("신청 전 확인: %d. %s — %s" % (index + 1, p.name, item))

    # 5. 청구액 · 지급예정년월 · 적요 (· 첫 사람이면 대표적요)
    fields = [("REQ_AMT", str(p.amount or ""), "청구액"), ("PAY_PLAN_YM", job.pay_ym, "지급예정년월"), ("REQ_PTCL", summary, "적요")]
    for element_id, value, label in fields:
        r = _set(frame, "text", element_id, value)
        if not r.get("ok"):
            return False, f"{label} 을(를) 넣지 못함: " + str(r.get("why", ""))
    appl = read_state(frame, ["APPL_CONT"]).get("APPL_CONT") or {}
    if appl and not appl.get("readonly") and not appl.get("disabled") and not (appl.get("value") or "").strip():
        r = _set(frame, "text", "APPL_CONT", job.main_summary)
        if r.get("ok"):
            result.lines.append("✓ 대표적요 " + job.main_summary)
    result.lines.append("✓ 청구액 %s · 지급예정년월 %s · 적요 %s" % (f"{p.amount:,}" if p.amount else "—", job.pay_ym, summary))

    # 6. 첨부
    files = job.files_for(index)
    if files:
        # 앱은 한 번만 올린다. 실패하면 사람이 ERP '첨부' 로 마저 올리고, [계속] 이면 다시 올리지 않고 첨부문서 수만 본다 —
        # 전에는 [계속] 마다 처음부터 다시 올려 사람이 올린 것과 겹쳤다(2026-10-14 점검).
        want = len(attach.attachable(list(files)))
        base = attach.file_count(frame)
        if first and base > 0:
            # 이번 넣기의 첫 사람인데 첨부문서 칸에 벌써 파일이 있다 — 앞에서 [저장] 전에 멈춘 줄의 파일일 수 있다. 그대로 올리면 같은 줄에 겹치거나
            # (그 사람을 빼고 넣으면) 다음 학생 줄에 앞 학생의 신분증 · 통장이 붙는다(2026-11-16 검수). 사람이 보고 지운 뒤 [계속].
            log("%d. %s — 첨부문서 칸에 이미 %d개가 있습니다" % (index + 1, p.name, base))
            if not ask("%d. %s — 첨부문서 칸에 이미 파일 %d개가 있습니다. 앞에서 저장하기 전에 멈춘 줄의 파일일 수 있습니다 — ERP 작성 화면의 "
                       "첨부문서 목록에서 지운 뒤 [계속] 을 누르세요(이 학생의 파일이 맞으면 그대로 [계속])." % (index + 1, p.name, base)):
                return False, "첨부문서 칸에 앞 파일이 남아 멈춤"
            base = attach.file_count(frame)
        rep = attach.upload(page, frame, files, log, wait=wait, messages=messages)
        result.lines.extend(rep.lines())
        if rep.renamed:
            result.review.append(rep.review())
        if not rep.ok:
            def attached_ok() -> tuple[bool, str]:
                added = attach.file_count(frame) - base
                return added >= want, f"첨부문서가 {added}개 늘었습니다({want}개 필요)"

            first = rep.note
            ok, why = _ask_until(attached_ok, ask, lambda w: ("%d. %s — 앱이 첨부를 다 올리지 못했습니다(%s). ERP 의 '첨부' 로 남은 파일을 직접 올려 "
                                                             "이 줄 첨부문서가 %d개 늘면 [계속] 을 누르세요. (%s)" % (index + 1, p.name, first, want, w)), wait)
            if not ok:
                return False, "첨부 실패"
            result.lines.append("✓ 첨부(사람이 마저 올림) " + why)
    else:
        result.lines.append("· 첨부 없음")

    # 7. 저장 전 검사 — 소득구분은 첨부 뒤에도 한 번 더 보고 고친다(위 _ensure_income). 그래도 안 바뀌면 멈추지 않고
    #    그대로 임시저장한 뒤 '신청 전 확인할 것' 으로 남긴다(담당자 결정 2026-10-14) — [신청] 은 어차피 사람이 검토하고 누른다.
    income_ok, income_why = _ensure_income(frame, wait, log, result, "저장 직전")
    if not income_ok:
        item = f"{income_why} — 앱이 '장학금' 으로 바꾸지 못한 채 임시저장함. ERP 에서 이 줄의 소득구분을 '장학금' 으로 고친 뒤 [신청]"
        result.review.append(item)
        log("신청 전 확인: %d. %s — %s" % (index + 1, p.name, item))
    if foreign:
        ok, why = _ensure_nation(page, frame, ask, wait, index, p, foreign, "저장 직전", result, log, messages, auto_pick)
        if not ok:
            return False, why
    s = read_state(frame, ["PAY_EXP_CD", "INCM_DIV_CD", "REQ_AMT", "REQ_PTCL", "RCV_NM"])
    pay = (s.get("PAY_EXP_CD") or {}).get("text", "")
    income = (s.get("INCM_DIV_CD") or {}).get("text", "")
    amount = (s.get("REQ_AMT") or {}).get("value", "")
    checks = {f"비목(지금: {pay or '비어 있음'})": _same(pay, category),
              # 못 바꾼 소득구분은 위에서 확인 목록으로
              f"소득구분(지금: {income or '비어 있음'})": _same(income, spec.income) or not income_ok}
    checks.update({
        f"청구액(지금: {amount or '비어 있음'})": _digits(amount) == str(p.amount or ""),
        "적요(비어 있음)": bool((s.get("REQ_PTCL") or {}).get("value", "").strip()),
        f"{who}(비어 있음)": bool((s.get("RCV_NM") or {}).get("value", "").strip()),
    })
    bad = [k for k, v in checks.items() if not v]
    if bad:
        log("저장 전 검사 어긋남: " + " · ".join(bad))
        return False, "저장 전 검사에서 어긋남: " + " · ".join(bad) + " — 저장하지 않았습니다"

    # 8. [저장]
    before = _summary(frame)
    saved = save_draft(frame, log, messages, wait=wait)
    result.lines.extend(saved.lines()[:3])
    after = before
    wait_until(lambda: frame.evaluate(PROBE_JS) is True, wait, tries=40)     # 다시 열리는 중
    for _ in range(8):
        after = _summary(frame)
        if int(after.get("rows") or 0) > int(before.get("rows") or 0):
            break
        wait(0.5)
    if not job.req_cnt:
        job.req_cnt = _state(frame, ["REQ_CNT"])["REQ_CNT"].strip()       # 다음 폴더가 이 청구서에 섞이지 않게(_ensure_own_sheet)
        _check_main_summary(frame, job, log, result)
    rows_before, rows_after = int(before.get("rows") or 0), int(after.get("rows") or 0)
    if not saved.ok and rows_after <= rows_before:
        return False, saved.note or "저장이 확인되지 않음"
    if rows_after <= rows_before:
        log("청구내역 줄 수가 늘지 않음 (%d → %d) — ERP 에서 확인 필요" % (rows_before, rows_after))
        if not ask("%d. %s — [저장] 을 눌렀지만 청구내역 표에 줄이 늘지 않았습니다(%d → %d). ERP 에서 저장됐는지 확인한 뒤 [계속], 아니면 [멈추기]."
                   % (index + 1, p.name, rows_before, rows_after)):
            return False, "저장 뒤 청구내역이 늘지 않음 — 멈춤"
    totals = list(after.get("totals") or [])
    before_totals = list(before.get("totals") or [])
    # 합계 줄의 공제합계는 청구서 전체 값이다 — 이 사람을 넣고 **늘어난 만큼**이 이 줄의 공제다. 장학금이면 0 이어야 한다.
    # 소득구분 문제와 같은 뿌리라 멈추지 않고 신청 전 확인 목록으로 남긴다(담당자 결정 2026-10-14).
    added = (totals[2] - (before_totals[2] if len(before_totals) >= 3 else 0)) if len(totals) >= 3 else 0
    if added:
        item = f"공제 {added:,}원이 잡힘(장학금이면 0) — ERP 에서 이 줄의 소득구분을 확인한 뒤 [신청]"
        result.review.append(item)
        log("신청 전 확인: %d. %s — %s" % (index + 1, p.name, item))
    result.lines.append("✓ 청구내역 %d줄" % rows_after + (f" · 공제합계 {totals[2]:,}" if len(totals) >= 3 else ""))
    if result.review:
        result.lines.extend("! " + item for item in result.review)
        return True, "임시저장 — 신청 전 확인: " + " / ".join(result.review)
    return True, "임시저장"


def _check_main_summary(frame, job: Job, log, result: PersonResult) -> None:
    """첫 [저장] 뒤 — 청구서의 대표적요(#APPL_CONT)가 이 폴더의 대표적요인지. 일반청구 탭에서는 저장 전 대표적요 칸이 숨어 있어
    (14절 ⑤ '첫 저장 뒤 보이게') 첫 줄의 적요가 대표적요로 들어갈 수 있다 — 그러면 결의서내역의 같은 청구서 확인(18절)이 못 찾는다."""
    now = _state(frame, ["APPL_CONT"])["APPL_CONT"].strip()
    if not now:
        return
    log("저장 뒤 대표적요: %s" % now)
    if _squash(now) != _squash(job.main_summary):
        result.review.append(f"청구서 대표적요가 '{now}' 로 들어갔습니다 — ERP 의 대표적요 [변경] 으로 '{job.main_summary}' 로 고치세요")


def _not_found(pick_note: str) -> bool:
    """명단 학번과 같은 줄이 목록에 없었다(아무것도 고르지 않음) — 학번이 틀렸을 수 있다. 여럿 · 이름 다름 · 팝업 실패는 아니다."""
    note = str(pick_note or "")
    return note.endswith("인 행이 없음") or note == "검색 결과가 없음" or note.startswith("명단에 학번이 없어")


def evidence_numbers(job: Job, index: int, limit: int = 3) -> tuple[list[str], int]:
    """그 사람 개별증빙 PDF 의 학번 · 사번 후보 — 이름표가 붙은 번호('학번 : …' · '사번 …') 먼저, 그다음 학번 꼴(20 으로 시작하는 9자리),
    같은 무리에서는 많이 나온 것부터(idnums.ranked). 그 사람의 명단 번호 · 명단의 다른 사람 번호는 뺀다. (후보, 글자를 읽을 수 있었던 PDF 수)."""
    p = job.people[index]
    others = {_digits(q.student_no) for i, q in enumerate(job.people) if i != index and _digits(q.student_no)}
    texts = [t for t in _pdf_texts(job.person_files.get(index, [])) if t.strip()]
    numbers = [n for n in idnums.ranked(texts) if n != _digits(p.student_no) and n not in others]
    return numbers[:limit], len(texts)


def _search_by_evidence(page, frame, job: Job, index: int, log, wait, messages: list[str], result: PersonResult,
                        want: dict, first: bool):
    """개별증빙의 번호로 소득자를 찾는다 — first 면 명단에 번호가 없어 처음부터(담당자 2026-11-11 "증빙자료에 사번이나 학번이 있으면 그 번호로 먼저"),
    아니면 명단 번호로 못 찾은 뒤 다시(담당자 요청 2026-10-19: "오류가 생기면 개별증빙에 있는 자료로 지급대상의 정보를 재확인").

    고르는 것은 person.search 그대로 — 목록의 번호가 그 후보와 같고 **이름도 명단과 같은** 줄이 하나일 때만(person.match). 그래서 PDF 에
    다른 사람 번호가 섞여 있어도 엉뚱한 사람을 고르지 않는다. 고르면 '신청 전 확인할 것' 에 남긴다(명단을 고치시라고). 못 고르면 None."""
    p = job.people[index]
    candidates, read = evidence_numbers(job, index)
    what = "학번" if job.tab == person.TAB_STUDENT else "학번 · 사번"
    if first:
        log("소득자 찾기: 명단에 %s이 없어 개별증빙 PDF %d개(글자 있는 것)의 번호 후보 %d개로 먼저 찾습니다" % (what, read, len(candidates)))
    else:
        log("소득자 재확인: 명단 %s %s 로 못 찾음 — 개별증빙 PDF %d개(글자 있는 것)에서 번호 후보 %d개"
            % (what, p.student_no or "(없음)", read, len(candidates)))
    for no in candidates:
        again = person.search(page, frame, p.name, no, log, wait=wait, messages=messages, tab=job.tab, auto_pick=True)
        if again.picked:
            want["no"] = no
            result.lines.extend(again.lines())
            item = (f"명단에 {what}이 없어 개별증빙의 번호 {no} 로 소득자를 골랐습니다(이름도 같음) — 명단 엑셀에 {what}을 적어 두세요" if first else
                    f"명단 학번({p.student_no or '없음'})으로는 소득자를 찾지 못해 개별증빙의 학번 {no} 로 골랐습니다(이름도 같음) — "
                    "명단 엑셀의 학번을 고치세요")
            result.review.append(item)
            log("신청 전 확인: %d. %s — %s" % (index + 1, p.name, item))
            return again
    if first and candidates:
        log("개별증빙의 번호로 못 찾음 — 이름으로 찾습니다")
    return None


def _recheck_student_no(page, frame, job: Job, index: int, log, wait, messages: list[str], result: PersonResult,
                        want: dict):
    """명단 번호로 소득자를 못 찾았을 때 — 그 사람 개별증빙 PDF 의 번호로 다시 찾는다(_search_by_evidence). 참여인력 탭(사번)도 —
    이름표가 붙은 번호('사번 …')만 아니라 학번 꼴도 보지만, 이름까지 같은 줄만 고르므로 PDF 의 다른 숫자로 엉뚱한 사람을 고르지 않는다."""
    return _search_by_evidence(page, frame, job, index, log, wait, messages, result, want, first=False)


def _use_document_account(frame, job: Job, index: int, s: dict, log, ask: Ask, wait,
                          result: PersonResult) -> tuple[bool, str, bool]:
    """ERP 가 채운 계좌(인적정보에 등록된 것)가 비었거나 명단 계좌와 다를 때 — 지급내역(명단) · 개별증빙의 계좌를 넣는다
    (담당자 결정 2026-10-14: "계좌정보가 불일치하거나 없을 경우 지급내역이나 개별증빙에 있는 정보 참고해서 입력").

    - 그 학생의 개별증빙 PDF 에서 계좌를 찾는다. 명단 계좌가 있으면(또는 PDF 를 못 읽으면) 명단의 은행 · 계좌를 ERP 칸에 넣는다.
      명단은 담당자가 첨부서류를 보고 옮긴 것이다. 명단 계좌를 첨부서류에서 확인하지 못했으면 '신청 전 확인할 것' 에 남긴다
      — ERP 계좌가 비어 있던 경우는 PDF 를 읽었는데도 명단 계좌가 없을 때만(스캔 PDF 라 못 읽은 것까지 매번 묻지 않는다).
    - ERP 계좌가 있고, PDF 에 ERP 계좌만 있고 명단 계좌가 없으면 첨부서류는 ERP 와 같은 것 — 명단이 틀렸다. 바꾸지 않는다.
    - 명단에 은행이나 계좌가 없으면 사람에게 — 개별증빙에서 계좌 같은 숫자를 찾았으면 띠에 함께 보인다.
    - 계좌를 넣으면 [예금주조회] 를 새로 해야 한다 — 돌려주는 셋째 값(넣었는지)을 보고 부르는 쪽이 누른다(_press_owner_check).
    돌려주는 것: (계속해도 되는지, 멈춘 이유, 계좌를 넣었는지)."""
    p = job.people[index]
    erp_acct, erp_digits = s["ACCT_NO"], _digits(s["ACCT_NO"])
    empty = not erp_digits
    no_bank = bool(erp_digits) and not s.get("BANK_OK", True) and (not p.account_digits or p.account_digits == erp_digits)
    found, read = accounts_in_files(job.person_files.get(index, []))
    log("%s: 명단 %s %s / ERP %s %s — 개별증빙 PDF %d개에서 %s" % (
        "ERP 계좌 없음" if empty else "ERP 은행 없음" if no_bank else "계좌 불일치", p.bank or "", p.account or "(없음)",
        s.get("BANK") or "(은행 없음)", erp_acct or "(비어 있음)", read,
        "명단과 같은 계좌를 찾음" if p.account_digits and p.account_digits in found else
        "ERP 와 같은 계좌만 찾음" if erp_digits and erp_digits in found else
        "계좌 같은 숫자 %d개를 찾음" % len(found) if found else "계좌를 찾지 못함"))
    if erp_digits and erp_digits in found and p.account_digits not in found:
        result.lines.append(f"! 명단 계좌({p.account})가 첨부서류와 다름 — 첨부서류 · ERP 계좌({erp_acct}) 그대로 둠(명단 엑셀을 확인하세요)")
        return True, "", False
    erp_label = ("ERP 에 이 학생의 계좌가 없는데" if empty else "ERP 에 이 학생의 은행이 없는데" if no_bank else
                 f"ERP 계좌({erp_acct})가 명단 계좌({p.account})와 다른데")
    if not (p.bank and p.account_digits):
        hint = (" 개별증빙에서 찾은 계좌 같은 숫자: " + ", ".join(sorted(found)[:4]) + ".") if found else ""
        ok = ask("%d. %s — %s 명단에 %s 없어 넣지 못했습니다.%s 개별증빙을 보고 ERP 에 은행 · 계좌를 넣고 [예금주조회] 로 '성공' 을 "
                 "확인한 뒤 [계속], 아니면 [멈추기]." % (index + 1, p.name, erp_label, "계좌가" if not p.account_digits else "은행이", hint))
        return (True, "", False) if ok else (False, "계좌를 넣지 못함 — 멈춤", False)
    from_document = p.account_digits in found
    r_bank = _set(frame, "select", "BNK_CD", p.bank)
    r_acct = _set(frame, "text", "ACCT_NO", p.account_digits)
    wait(0.5)
    now = _state(frame, ["ACCT_NO"])["ACCT_NO"]
    if not (r_bank.get("ok") and r_acct.get("ok")) or _digits(now) != p.account_digits:
        why = r_bank.get("why") or r_acct.get("why") or f"넣은 뒤 계좌 칸이 {now or '비어 있음'}"
        ok = ask("%d. %s — %s 명단의 %s %s 를 넣지 못했습니다(%s). ERP 에서 직접 넣고 [예금주조회] 로 '성공' 을 확인한 뒤 [계속], 아니면 [멈추기]."
                 % (index + 1, p.name, erp_label, p.bank, p.account, why))
        # 은행이나 계좌 중 하나라도 이미 바꿨으면 결과 칸의 '성공' 은 바꾸기 전 계좌의 것일 수 있다 — 앱이 [예금주조회] 를 다시 본다
        wrote = bool(r_acct.get("ok") or r_bank.get("ok"))
        return (True, "", wrote) if ok else (False, "계좌를 넣지 못함 — 멈춤", False)
    note = ("첨부서류" if from_document else "명단 엑셀" if empty and not read or no_bank else
            "명단 엑셀(첨부서류에서 계좌를 읽지 못함)")
    before = "ERP 계좌 칸이 비어 있었음" if empty else "ERP 은행 칸이 비어 있었음" if no_bank else f"ERP 에 있던 계좌 {erp_acct}"
    result.lines.append(f"✓ 계좌를 {note}의 {r_bank.get('now') or p.bank} {p.account} 로 넣음 ({before})")
    log("계좌를 %s의 %s %s 로 넣음 (%s)" % (note, p.bank, p.account, before))
    if not from_document and not no_bank and (not empty or read):
        result.review.append(f"첨부서류에서 계좌를 읽지 못해 명단 엑셀의 계좌({p.bank} {p.account})로 넣음 — 첨부서류와 같은지 확인한 뒤 [신청]")
    return True, "", True          # 넣은 계좌는 예금주조회가 새로 필요하다 — 부르는 쪽이 [예금주조회] 를 누른다


def _bank_shown(frame) -> str:
    """작성 화면 은행 칸(#BNK_CD)에 고른 은행 이름 — '선택' · '해당없음' 이거나 비었으면 ''."""
    info = read_state(frame, ["BNK_CD"]).get("BNK_CD") or {}
    text = str(info.get("text", info.get("value", "")) or "").strip()
    return "" if not str(info.get("value", "")).strip() or text in ("", "선택", "해당없음") else text


def _fill_owner_name(frame, p, log, result: PersonResult) -> None:
    """예금주 칸(#OWNR, 필수)이 비어 있으면 예금주조회가 돌려준 이름을 넣는다. 인적정보에 계좌가 없던 학생은 앱이 계좌를 넣었으니
    예금주 칸도 비어 있을 수 있다 — 예금주조회가 그 칸을 채우는지는 미실측이라 비었을 때만, 은행이 확인해 준 이름으로 넣는다."""
    s = _state(frame, ["OWNR", "OWNR_INQ_RSLT"])
    if s["OWNR"].strip():
        return
    result_text = s["OWNR_INQ_RSLT"].strip()
    holder = result_text.split(":", 1)[1].strip() if result_text.startswith("성공") and ":" in result_text else ""
    name = holder or p.name
    r = _set(frame, "text", "OWNR", name)
    if r.get("ok"):
        result.lines.append(f"✓ 예금주 칸이 비어 있어 {name} 을(를) 넣음")
        log("예금주 칸이 비어 있어 '%s' 을(를) 넣음 (예금주조회 %s)" % (name, result_text or "결과 없음"))
    else:
        log("예금주 칸이 비어 있는데 넣지 못함: %s" % r.get("why", ""))


def _ensure_nation(page, frame, ask: Ask, wait, index: int, p, foreign: str, when: str, result: PersonResult,
                   log, messages: list[str], auto_pick: bool) -> tuple[bool, str]:
    """외국인 학생의 국적(#NATION_CD)이 KR 이 아니게 한다. (됐는지, '국가이름(코드)' 또는 멈춘 이유).

    명단에 국적이 있으면 앱이 국적 팝업에서 그 나라를 골라 본다(nation.pick — 하나로 확실할 때만). 못 고르면, 또는 명단에 국적이
    없으면 노란 띠로 사람에게 묻는다. 사람이 고른 국적이 명단과 다르면 멈추지 않고 '신청 전 확인할 것' 으로 남긴다."""
    def nation_ok() -> tuple[bool, str]:
        s = _state(frame, ["NATION_CD", "NATION_NM"])
        code = s["NATION_CD"].strip().upper()
        if code and code != HOME_NATION:
            return True, f"{s['NATION_NM'] or '?'}({code})"
        return False, f"국적이 '{s['NATION_NM'] or code or '비어 있음'}' 입니다"

    tried = ""
    if not nation_ok()[0] and p.foreign_nation and auto_pick:
        try:
            found = nation_mod.pick(page, frame, p.foreign_nation, log, wait=wait, messages=messages)
            result.lines.extend(found.lines())
            tried = "" if found.picked else f"앱이 고르지 못함: {found.note}. "
        except Exception as error:  # noqa: BLE001 — 팝업이 안 뜨거나 닫혀도 사람에게 넘기면 된다
            tried = "앱이 고르지 못함: " + (str(error).splitlines()[0][:80] if str(error) else type(error).__name__) + ". "
            log("국적 자동 선택 실패: " + tried)
    if p.foreign_nation:
        hint = f"명단 국적: {p.nation}. {tried}"
    else:
        hint = "개별증빙의 신분증(외국인등록증)을 보고 — 명단 엑셀의 '국적' 열에 적어 두면 앱이 고릅니다 — "

    def message(w: str) -> str:
        return ("%d. %s — 외국인 학생입니다(%s, %s). %sERP 의 국적 돋보기로 국적을 고른 뒤 [계속]. (%s)"
                % (index + 1, p.name, foreign, when, hint, w))
    ok, why = _ask_until(nation_ok, ask, message, wait)
    if not ok:
        return False, "외국인 학생의 국적을 고르지 못함 — " + why
    now = _state(frame, ["NATION_CD", "NATION_NM"])
    chosen = now["NATION_NM"]
    if p.foreign_nation and not nation_mod.same_nation(p.foreign_nation, now["NATION_CD"], chosen):
        item = f"ERP 국적 '{chosen or why}' 가 명단 국적 '{p.nation}' 과 다름 — 같은 나라인지 확인한 뒤 [신청]"
        if item not in result.review:
            result.review.append(item)
    return True, why


def _owner_result_ok(value: str, name: str) -> tuple[bool, str]:
    """예금주조회 결과 칸이 '성공:학생이름' 인지. 이름이 다르면(다른 사람 계좌) 통과시키지 않는다."""
    v = (value or "").strip()
    if not v.startswith("성공"):
        return False, f"결과 '{v or '비어 있음'}'"
    who = v.split(":", 1)[1].strip() if ":" in v else ""
    if who and latin_name(who):
        return True, v          # 외국인 학생의 영문 예금주 — 한글 이름과 맞춰 볼 수 없다. 부르는 쪽이 '신청 전 확인' 으로 남긴다
    if who and re.sub(r"\s+", "", who) != re.sub(r"\s+", "", name):
        return False, f"결과의 예금주 '{who}' 가 {name} 이(가) 아님"
    return True, v


# 예금주조회 알림 중 실패로 볼 글 — '예금주조회시 은행/계좌번호는 필수입력입니다.'(실제 2026-10-14) 같은 것
FAIL_WORDS = re.compile(r"실패|오류|필수|없습니다|없음|불일치|확인할 수 없|맞지 않|잘못|아닙니다|불가")


def _press_owner_check(frame, p, log, wait, messages: list[str], why: str) -> tuple[bool, str]:
    """[예금주조회] 를 앱이 누르고 **새** 결과를 본다(담당자 결정 2026-10-14). '성공:학생이름' 이면 (True, 결과), 아니면 (False, 이유).

    결과 칸이 그대로이고 ERP 알림도 없으면 조회가 됐는지 알 수 없다 — 남은 '성공' 이 바꾸기 전 계좌의 것일 수 있어 통과시키지 않는다."""
    try:
        visible = frame.evaluate(VISIBLE_ID_JS, OWNER_CHECK_ID)
    except Exception:  # noqa: BLE001
        visible = False
    if not visible:
        return False, "화면에 [예금주조회] 단추가 보이지 않음"
    ids = ["OWNR_INQ_RSLT", "OWNR_INQ_RSLT_CD"]
    before, seen = _state(frame, ids), len(messages)
    clicked = frame.evaluate(CLICK_ID_JS, OWNER_CHECK_ID)
    if not clicked.get("ok"):
        return False, "[예금주조회] 를 누르지 못함: " + str(clicked.get("why", ""))
    shown = _state(frame, ["ACCT_NO"])["ACCT_NO"]
    log("[예금주조회] 누름 (%s · 은행 %s · 계좌 %s)" % (why, _bank_shown(frame) or "비어 있음", shown or "비어 있음"))
    now = before
    after_alert = 0
    for _ in range(30):                         # ~7.5초 — 펌뱅킹 조회라 몇 초 걸릴 수 있다
        wait(0.25)
        now = _state(frame, ids)
        if now != before and now["OWNR_INQ_RSLT"]:
            break
        if len(messages) > seen:                # 알림이 먼저 오고 결과 칸은 뒤에 바뀔 수 있다 — 알림만 보고 끝내지 않고 조금 더 본다
            after_alert += 1
            if after_alert >= 8:
                break
    alerts = messages[seen:]
    log("예금주조회 결과: %s%s" % (now["OWNR_INQ_RSLT"] or "비어 있음", (" · 알림: " + " / ".join(alerts)) if alerts else ""))
    # 실패 알림이면 결과 칸에 남은 옛 '성공' 을 믿지 않는다 — 알림만 있으면 통과시키던 것을 막는다(2026-10-14 점검)
    failed = [a for a in alerts if FAIL_WORDS.search(a)]
    if failed:
        return False, "ERP 알림: " + " / ".join(failed)
    if now == before and not alerts:
        return False, f"눌렀지만 결과가 바뀌지 않음(지금 '{now['OWNR_INQ_RSLT'] or '비어 있음'}')"
    return _owner_result_ok(now["OWNR_INQ_RSLT"], p.name)


def _summary(frame) -> dict:
    try:
        return frame.evaluate(SUMMARY_JS) or {}
    except Exception:  # noqa: BLE001 — 저장 뒤 다시 열리는 중
        return {}


def record_warning(job: Job) -> str:
    """명단 폴더를 넣기 전 — 이 폴더 · 이 대표적요로 넣은 이력(_청구입력기록.json). 없으면 ''.

    이번에 체크한 사람 중 이미 임시저장한 사람 · 전에 다른 청구 종류로 넣은 것(결의번호 324: 장학금 → 혁신인재지원금이 한 청구서에 섞임) ·
    다른 폴더에서 같은 대표적요로 넣은 것을 한 창에 모은다. 기록은 '앱이 임시저장했다' 까지라 ERP 에서 지웠으면 다시 넣어도 된다 — 막지 않고 묻는다."""
    from . import record
    names = {k.key: k.name for k in kinds.KINDS}
    before = record.previous(job.folder)
    parts = []
    if before:
        parts.append("이 폴더를 넣은 이력:\n" + "\n".join("  · " + line for line in record.history_lines(before, names)))
        again = record.already_saved(job.folder, [job.people[i] for i in job.chosen()])
        if again:
            shown = ", ".join(s.get("name", "") for s in again[:8]) + (" …" if len(again) > 8 else "")
            parts.append(f"이번에 체크한 사람 중 {len(again)}명은 이미 임시저장했습니다: {shown}\n"
                         "  ERP 청구내역에 그대로 있으면 다시 넣지 마세요 — 두 번 들어갑니다. [청구내역 대조] 로 확인할 수 있습니다.\n"
                         "  그 청구서를 ERP 에서 지우고 다시 넣는 것이면 그대로 이어 가면 됩니다.")
        old_kind = before.get("kind", "")
        if old_kind and old_kind != job.spec.kind:
            parts.append(f"전에는 '{names.get(old_kind, old_kind)}' 으로 넣었는데 지금은 '{job.spec.name}' 입니다 — "
                         "같은 청구서에 넣으면 비목이 다른 줄이 섞입니다. 전 것을 ERP 에서 지웠는지 확인하세요.")
    for folder, entry in record.same_summary_elsewhere(job.folder, job.main_summary)[:3]:
        parts.append(f"다른 폴더에서 같은 대표적요로 넣은 적이 있습니다: {folder}\n"
                     + "\n".join("  · " + line for line in record.history_lines(entry, names)[-2:]))
    return "\n\n".join(parts)


def record_job(job: Job, report: ScholarshipReport) -> None:
    """채운 기록(_청구입력기록.json) — 같은 폴더를 다시 넣으려 하면 묻는 근거."""
    from . import record
    saved = [job.people[r.index] for r in report.results if r.status == "saved"]
    record.remember(job.folder, {"amount": sum(p.amount or 0 for p in saved),
                                 "summary": job.main_summary + f" ({report.saved}명)", "req_cnt": job.req_cnt},
                    kind=job.spec.kind, people=[{"name": p.name, "no": p.student_no, "course": p.course} for p in saved])

