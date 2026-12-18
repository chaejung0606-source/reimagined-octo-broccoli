"""참여연구원 명단 · 회의 참석자 나누기 — 카드청구 회의비(17)의 ERP 회의록등록 창에 참석자를 넣을 때(담당자 2026-10-20).

담당자 규칙(2026-12-18 — classify): 이름이 참여인력 명단에 있으면 참여인력, 회의록 명단에 학번 · 사번이 있으면 내부참석자(그 번호로만 찾고 못 찾으면
외부참석자로), 둘 다 아니면 외부참석자. (2026-10-20 ~ 12-16 에는 소속 — 비었거나 · 강원대학교 · 학과명 — 으로 학교 안 사람을 가렸다.)
참여인력인지는 ERP '참여연구원 현황표' 출력물(Prn_PrjPartInfo.xlsx · .pdf — 담당자가 보낸 첨부)로 본다. 둘 다 한 사람이 두 줄이다:
윗줄 '이름 소속 역할 …', 아랫줄 '(직번) 참여시작일 …'. 직번은 사번 6자리 · 학번 9자리 · 그 밖 13자리까지 있었다(실측 2026-10-20).
실명 · 직번이 든 파일이라 저장소에 올리지 않는다 — 위치는 설정(participants_file)이나 카드 폴더에서 찾는다.

Qt · Playwright 없음. pypdf · openpyxl 은 쓸 때만 들여온다.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
from dataclasses import dataclass

from ..orgs import (  # noqa: F401 — 옮기기 전 이름으로 부르는 곳이 있다
    COLLEGE_WORDS,
    DEPT_RE,
    HOME_GROUP_WORDS,
    HOME_ORG_WORDS,
    OTHER_SCHOOL,
    ROLE_TAIL,
    _org_text,
    _strip_roles,
    is_internal_org,
)

EMP_LINE_RE = re.compile(r"^\s*\((\d{5,13})\)")
NAME_RE = re.compile(r"^[가-힣]{2,6}$|^[A-Za-z][A-Za-z .'-]{1,40}$")
FILE_WORDS = ("참여연구원", "참여인력", "PrjPartInfo")
SUFFIXES = (".xlsx", ".xlsm", ".pdf")


@dataclass
class Member:
    name: str
    emp_no: str = ""
    dept: str = ""


@dataclass
class Attendee:
    name: str
    org: str = ""
    kind: str = ""                 # 'part'(참여인력) · 'internal'(내부참석자) · 'external'(외부참석자)
    emp_no: str = ""               # 찾을 번호 — 참여인력이면 명단의 직번, 아니면 증빙(회의록 · 서명부 …)의 학번 · 사번
    note: str = ""                 # 앱이 고르지 않는 까닭(참여연구원 명단에 같은 이름 여럿) — attendees.add 가 사람에게 넘긴다
    no_from: str = ""              # emp_no 를 어디서 — '참여연구원 명단' · 증빙 파일 이름 · 'AI'
    hint: str = ""                 # 넣은 뒤 '신청 전 확인할 것' 으로 남길 말(고르는 것은 막지 않음)
    by_name: bool = False          # 번호 없이 이름으로 찾는 내부참석자 — 회의록 없는 회의비의 결과보고 · 서명부 명단(담당자 2026-12-18)

    @property
    def kind_name(self) -> str:
        return {"part": "참여인력", "internal": "내부참석자", "external": "외부참석자"}.get(self.kind, "?")

    def label(self) -> str:
        return f"{self.name}" + (f"({self.emp_no})" if self.emp_no else "") + (f" · {self.org}" if self.org else "")


def _squash(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def read_pdf_text(text: str) -> list[Member]:
    """현황표 PDF 글자 → 사람들. '(직번)' 줄 앞까지가 그 사람의 윗줄(이름 · 소속 · 역할 …, 소속이 길면 여러 줄로 꺾인다)."""
    out: list[Member] = []
    block: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or re.fullmatch(r"\d+\s*/\s*\d+", line):          # 쪽 번호 '1/4'
            continue
        if "참여시작일" in line or "참여종료일" in line:                 # 첫 쪽 머리글 — 그 앞은 과제 머리
            block = []
            continue
        hit = EMP_LINE_RE.match(line)
        if not hit:
            block.append(line)
            continue
        tokens = block[0].split() if block else []
        if tokens and NAME_RE.match(tokens[0]):
            rest = " ".join(tokens[1:] + block[1:])
            out.append(Member(tokens[0], hit.group(1), rest.split()[0] if rest.split() else ""))
        block = []
    return out


def read_pdf(path: str) -> list[Member]:
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except Exception:  # noqa: BLE001 — 못 읽으면 빈 명단(참여인력 여부는 사람이)
        return []
    return read_pdf_text(text)


def read_xlsx(path: str) -> list[Member]:
    """현황표 엑셀 — A열에 윗줄 이름, 바로 아랫줄 A열이 '(직번)'. B열이 소속."""
    try:
        import openpyxl
        workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception:  # noqa: BLE001
        return []
    out: list[Member] = []
    try:
        for sheet in workbook.worksheets:
            prev = None
            for row in sheet.iter_rows(values_only=True):
                first = str(row[0]).strip() if row and row[0] is not None else ""
                hit = EMP_LINE_RE.match(first)
                if hit and prev and NAME_RE.match(str(prev[0] or "").strip()):
                    out.append(Member(str(prev[0]).strip(), hit.group(1),
                                      str(prev[1]).strip() if len(prev) > 1 and prev[1] is not None else ""))
                prev = row
    finally:
        workbook.close()
    return out


def read(path: str) -> list[Member]:
    if not path or not os.path.isfile(path):
        return []
    return read_pdf(path) if path.lower().endswith(".pdf") else read_xlsx(path)


# 넣을 때 ERP 참여인력선택 창에서 읽은 그 과제의 참여인력(이름 · 사번 · 소속)을 과제마다 기억해 둔다 — 미리 보기(브라우저 없음)도 참여인력을
# 가리게(담당자 2026-11-12 미리 보기 그림: 참여연구원 명단 파일이 없어 참여인력 두 사람이 '내부참석자' 로 보였다 — "참여인력인데").
# 실명 · 사번이 든 파일이라 사용자 폴더에만 둔다(.gitignore · NEVER_PACK · CI).
PART_LIST_NAME = "_참여인력목록.json"
PART_LIST_LABEL = "ERP 참여인력 목록"


def _part_list_path():
    from .. import settings
    return settings.data_dir() / PART_LIST_NAME


def _read_part_lists() -> dict:
    try:
        data = json.loads(_part_list_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data.get("projects", {}) if isinstance(data, dict) and isinstance(data.get("projects"), dict) else {}


def remember_list(project: str, rows: list[dict]) -> int:
    """ERP 참여인력선택 목록의 줄(cells — k_EMP_NM · k_EMP_NO · k_BLNG_DEPT_NM)을 그 과제의 것으로 남긴다. 남긴 사람 수(이름 없는 줄은 뺌)."""
    project = re.sub(r"\D", "", str(project or ""))
    people = []
    for cells in rows or []:
        name = re.sub(r"\s+", "", str(cells.get("k_EMP_NM", "") or ""))
        if not name:
            continue
        people.append({"name": name, "no": re.sub(r"\D", "", str(cells.get("k_EMP_NO", "") or "")),
                       "dept": str(cells.get("k_BLNG_DEPT_NM", "") or cells.get("k_DEPT_NM", "") or "").strip()})
    if not project or not people:
        return 0
    lists = _read_part_lists()
    lists[project] = {"at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "people": people}
    path = _part_list_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"v": 1, "projects": lists}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)
    return len(people)


def remembered(project: str) -> tuple[list[Member], str]:
    """그 과제에서 지난번 읽어 둔 ERP 참여인력 목록 — (사람들, 읽은 때). 없으면 ([], '')."""
    entry = _read_part_lists().get(re.sub(r"\D", "", str(project or "")), {})
    people = entry.get("people", []) if isinstance(entry, dict) else []
    out = [Member(str(p.get("name", "")), str(p.get("no", "")), str(p.get("dept", ""))) for p in people if isinstance(p, dict) and p.get("name")]
    return out, str(entry.get("at", "")) if out else ""


def merged(*lists: list[Member]) -> list[Member]:
    """명단 여럿을 하나로 — 이름마다 앞 목록의 것만 쓴다(같은 사람이 두 목록에 있어 '같은 이름 둘' 이 되지 않게). 부르는 곳은 ERP 목록을 앞에 둔다(지금 것이라)."""
    out: list[Member] = []
    taken: set[str] = set()
    for members in lists:
        here: set[str] = set()
        for m in members or []:
            name = _squash(m.name)
            if not name or name in taken:
                continue
            here.add(name)
            out.append(m)
        taken |= here
    return out


REVIEW_HEAD = ("과제번호", "과제명", "이름", "사번 · 직번", "소속", "어디서", "읽은 때")


def review_rows(file_path: str = "", project_names: dict[str, str] | None = None) -> list[list[str]]:
    """앱이 참여인력을 가릴 때 쓰는 명단을 사람이 검토할 표로(담당자 2026-12-18 "참여인력 명단 제가 다시 검토할 수 있게 파일을 주세요") —
    과제마다 앱이 기억한 ERP 참여인력 목록(_참여인력목록.json — 카드 회의비를 넣을 때 참여인력선택 창에서 읽음)과 참여연구원 명단 파일.
    줄은 REVIEW_HEAD 차례. 번호는 글자 그대로(엑셀이 숫자로 바꿔 앞 0 이 사라지지 않게 부르는 곳이 글자 칸으로 쓴다)."""
    names = project_names or {}
    rows = []
    for project, entry in sorted(_read_part_lists().items()):
        if not isinstance(entry, dict):
            continue
        for p in entry.get("people") or []:
            if isinstance(p, dict) and p.get("name"):
                rows.append([project, names.get(project, ""), str(p.get("name", "")), str(p.get("no", "")), str(p.get("dept", "")),
                             PART_LIST_LABEL, str(entry.get("at", ""))])
    if file_path and os.path.isfile(file_path):
        when = dt.datetime.fromtimestamp(os.path.getmtime(file_path)).strftime("%Y-%m-%d %H:%M")
        for m in read(file_path):
            rows.append(["", "", m.name, m.emp_no, m.dept, f"{ROSTER} 파일({os.path.basename(file_path)})", when])
    return rows


def export_review(out: str, file_path: str = "", project_names: dict[str, str] | None = None) -> int:
    """review_rows 를 엑셀 한 장으로(머리 굵게 · 고정 · 거르기 · 번호는 글자 칸). 줄 수. 덮어쓰지 않게 이름은 부르는 곳이 정한다."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    rows = review_rows(file_path, project_names)
    book = Workbook()
    sheet = book.active
    sheet.title = "참여인력 명단"
    sheet.append(list(REVIEW_HEAD))
    for cell in sheet[1]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill("solid", fgColor="EEEAFD")
    for row in rows:
        sheet.append(row)
    for r in range(2, len(rows) + 2):
        for c in (1, 4):                                    # 과제번호 · 사번은 글자 — 앞 0 · 긴 숫자가 바뀌지 않게
            sheet.cell(r, c).number_format = "@"
    for col, width in zip("ABCDEFG", (15, 36, 12, 15, 28, 34, 17)):
        sheet.column_dimensions[col].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:G{len(rows) + 1}"
    book.save(out)
    return len(rows)


def review_name(when: dt.date | None = None) -> str:
    return f"참여인력 명단_{(when or dt.date.today()):%y%m%d}.xlsx"


def find_file(setting: str, *folders: str) -> str:
    """설정의 파일 → 없으면 카드 폴더 · 그 위 폴더에서 이름에 '참여연구원' · 'PrjPartInfo' 가 든 엑셀 · PDF."""
    if setting and os.path.isfile(setting):
        return setting
    for folder in folders:
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            if name.lower().endswith(SUFFIXES) and not name.startswith(("~$", ".")) and any(w.lower() in name.lower() for w in FILE_WORDS):
                return os.path.join(folder, name)
    return ""




def _digits(text) -> str:
    return "".join(ch for ch in str(text or "") if ch.isdigit())


ROSTER = "참여연구원 명단"


NO_ORG = "소속 미기재"          # 회의록에 소속이 없는 외부참석자 — ERP 외부참석자 표는 소속도 필수(성명* · 소속*)


def classify(attendees: list[tuple[str, str]], members: list[Member], numbers: dict[str, str] | None = None,
             number_from: dict[str, str] | None = None, side=(), stand_in: bool = False) -> list[Attendee]:
    """회의록 참석자 (소속, 이름) → 참여인력 · 내부참석자 · 외부참석자. 담당자 2026-12-18 의 차례 그대로 — **이름과 학번 · 사번만 본다**:
    1. 이름이 참여인력 명단(참여연구원 명단 파일 + 앱이 기억한 ERP 참여인력 목록)에 있으면 **참여인력**(먼저 등록). 명단에 같은 이름이 여럿이면
       회의록의 번호가 같은 사람, 없으면 사람에게(note). 소속이 학교 밖으로 보여도 참여인력으로 넣고 '확인할 것' 만 남긴다(동명이인일 수 있어).
    2. 남은 사람 가운데 **회의록 명단의 그 사람 줄에 학번 · 사번이 있으면 내부참석자** — 넣을 때 인적정보조회에서 그 번호로만 찾고, 못 찾거나 찾은 사람의
       이름이 다르면 건너뛰어 외부참석자(소속 = 그 학번, 성명 = 이름, 검토필요)로 넣는다(card_erp · attendees — 이름으로 다시 찾지 않는다).
    3. 참여인력도 아니고 학번 · 사번도 없는 줄의 사람은 **외부참석자**(소속 · 이름 그대로 — 소속이 비면 NO_ORG).
       단 **회의록이 없는 회의비**(stand_in — 결과보고 · 서명부로 읽은 명단)는 번호가 없을 수 있어, 소속이 학교 밖으로 보이지 않는 사람은 내부참석자를
       **이름으로** 찾는다(by_name — 담당자 2026-12-18 "그럴땐 내부참석자도 이름으로 검색하기"). 못 찾으면 외부참석자(그 소속)로 넣고 검토필요.
    전에는 소속(강원대 · 학과)으로 학교 안 사람을 가려 이름으로 내부참석자를 찾았다(2026-10-20 ~ 12-16) — 담당자가 이 차례로 바꿨다.

    numbers 는 이름마다 찾은 학번 · 사번(열쇠는 띄어쓰기 뺀 이름), side 는 그 번호를 회의록 파일이 아닌 다른 서류(서명부 · 신청 엑셀 …)에서 찾은 사람 —
    그 번호로는 등록하지 않고 hint 로 알리기만 한다(회의록 명단에 적으면 내부참석자로 찾는다)."""
    numbers, number_from = numbers or {}, number_from or {}
    side = {_squash(n) for n in side}
    by_name: dict[str, list[Member]] = {}
    for m in members:
        by_name.setdefault(_squash(m.name), []).append(m)
    out = []
    for org, name in attendees:
        key = _squash(name)
        found = by_name.get(key, [])
        elsewhere = _digits(numbers.get(key, "")) if key in side else ""
        no = "" if key in side else _digits(numbers.get(key, ""))
        source = number_from.get(key, "회의록") if no else ""
        outside = f"소속이 '{org}'(학교 밖으로 보임)인데 이름이 참여인력 명단에 있어 참여인력으로 넣음 — 동명이인인지 확인하세요" \
            if org.strip() and not is_internal_org(org) else ""
        if found:
            same = [m for m in found if no and _digits(m.emp_no) == no]
            if same:
                out.append(Attendee(name, org, "part", same[0].emp_no, no_from=f"{ROSTER} · {source}", hint=outside))
            elif len(found) == 1:
                differs = (f"회의록의 학번 · 사번이 참여인력 명단의 직번({found[0].emp_no})과 다르지만 이름이 명단에 있어 참여인력으로 넣음"
                           " — 같은 사람인지 확인하세요") if no else ""
                out.append(Attendee(name, org, "part", found[0].emp_no, no_from=ROSTER, hint=" · ".join(x for x in (differs, outside) if x)))
            else:
                out.append(Attendee(name, org, "part", no, no_from=source,
                                    note=f"참여인력 명단에 같은 이름이 {len(found)}명 — 직번을 보고 고르세요"))
            continue
        if no:
            out.append(Attendee(name, org, "internal", no, no_from=source))
            continue
        if stand_in and not (org.strip() and not is_internal_org(org)):
            out.append(Attendee(name, org, "internal", by_name=True,
                                hint="회의록 없이 결과보고 · 서명부로 읽은 명단에 학번 · 사번이 없어 이름으로 찾음 — 회의록등록에서 사번 · 소속을 확인하세요"))
            continue
        hint = (f"회의록 명단에 학번 · 사번이 없어 외부참석자로 넣음 — 다른 서류({number_from.get(key, '증빙')})에 번호 {elsewhere} 이 있습니다. "
                "내부참석자면 회의록 명단(또는 미리 보기 [이 결제 건 고치기])에 학번을 적으세요") if elsewhere else ""
        if not org.strip():
            hint = " · ".join(x for x in (f"회의록에 소속이 없어 외부참석자 소속을 '{NO_ORG}' 로 넣음 — 회의록등록에서 소속을 고치세요", hint) if x)
        out.append(Attendee(name, org.strip() or NO_ORG, "external", hint=hint))
    return out
