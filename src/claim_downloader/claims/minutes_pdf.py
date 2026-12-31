"""학생이 낸 회의록 PDF 의 글자 — 회의일시 · 장소 · 주제 · 안건 · 내용 · 참석자(학번)를 앱이 직접 읽는다.

담당자 2026-11-12(WE-Meet 회의비 11건 미리 보기 그림 — 모두 'AI 가 읽는 중' 이라 회의 시각 · 장소 · 참석자가 비었다 — 와 회의록 그림):
"아직 못읽는 것 같습니다" · "회의록". 그 회의록은 한글에서 PDF(PDF/A)로 저장한 표 양식이라 글자가 들어 있다 —
'회의 일시 | 장 소', '팀 명', '참 석 자'(구분 | 이름 | 학과 | 학번 | 연락처), '회의 주제', '안 건', '회의 내용'. AI 를 기다리지 않고 이 글자에서 칸을 읽는다.
못 읽은 칸만 AI(card_ai)가 채운다.

실제 PDF 의 글자 배치는 아직 못 봤다(클라우드 세션은 담당자 PC 파일을 못 읽는다). 한글 PDF 를 pypdf 로 읽으면 표 칸 차례로 나오고,
한 줄에 칸 여럿이 이어지기도(같은 높이) 칸마다 줄이 바뀌기도 한다(28절 출장신청서). 그래서 칸 이름(글자 사이 띄어쓰기 봐 줌)의 자리로 값을 자르고,
참석자 표는 머리글의 열 차례대로 칸 종류(이름 · 번호 · 전화 …)를 보며 줄을 나눈다. 못 읽으면 shape() 를 기록에 남겨 꼴을 본다.
Qt · pypdf 없음 — 글자만 받는다(card.py 가 읽는다).
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from . import idnums

# 칸 이름 — 긴 것 먼저(‘회의 일시’ 가 ‘일시’ 보다). 짧은 이름은 줄 머리이거나 앞뒤가 띄어쓰기일 때만(본문의 낱말과 헷갈리지 않게)
FIELDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("when", ("회의일시", "회의일자", "개최일시", "회의날짜", "일시", "일자", "날짜")),
    ("place", ("회의장소", "개최장소", "장소")),
    ("team", ("팀명", "팀이름", "소학회명", "동아리명", "학회명", "프로젝트명")),
    ("people", ("참석자명단", "참석자현황", "참석인원", "참석자", "참여자")),
    ("topic", ("회의주제", "회의명", "회의목적", "주제", "목적")),
    ("agenda", ("회의안건", "안건")),
    ("content", ("회의내용및결과", "회의내용", "논의내용", "주요내용", "논의사항", "회의결과", "내용")),
)
# 회의 내용 뒤에 오는 칸 — 줄 머리에 오면 내용은 거기까지
# 긴 것은 줄 머리에 오면 거기까지, 짧은 것('기타' · '사진' …)은 그 낱말만 있는 줄일 때만(본문이 '사진 촬영은 …' 으로 시작할 수 있다)
TAILS = ("결정사항", "향후계획", "향후일정", "향후추진계획", "추진계획", "기타사항", "회의사진", "활동사진", "작성자", "작성일", "확인자",
         "참석자서명", "회의결과사진")
SHORT_TAILS = ("기타", "비고", "첨부", "붙임", "사진", "서명")
STRONG = {"회의일시", "회의일자", "개최일시", "회의날짜", "회의장소", "개최장소", "팀명", "팀이름", "소학회명", "동아리명", "학회명", "프로젝트명",
          "참석자명단", "참석자현황", "참석인원", "참석자", "참여자", "회의주제", "회의명", "회의목적", "회의안건", "회의내용및결과", "회의내용",
          "논의내용", "주요내용", "논의사항", "회의결과"}

# 참석자 표 머리글 — 열 종류
HEADS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("name", ("성명", "이름")),
    ("no", ("학번/사번", "학번", "사번", "직번", "교번", "학생번호")),
    ("org", ("소속(학과)", "학과(부서)", "소속기관", "소속", "학과", "학부", "부서", "전공", "기관")),
    ("role", ("구분", "직위", "직급", "역할", "신분", "직책")),
    ("phone", ("연락처", "전화번호", "휴대폰", "핸드폰", "전화")),
    ("mail", ("이메일", "메일", "e-mail", "email")),
    ("sign", ("서명", "비고", "확인")),
    ("seq", ("연번", "순번", "번호", "no", "No", "NO")),
)
ROLE_WORDS = {"지도교수", "교수", "담당교수", "책임교수", "참여교수", "연구교수", "대학원생", "학부생", "학생", "재학생", "졸업생", "팀장", "팀원",
              "부팀장", "조장", "조원", "회장", "부회장", "총무", "간사", "위원장", "위원", "연구원", "책임연구원", "조교", "멘토", "멘티",
              "직원", "교직원", "외부위원", "외부전문가", "전문가", "강사", "담당자", "교원", "박사", "석사", "학부", "참석자", "기업",
              "산업체", "대표", "부대표", "서기", "리더", "팀리더", "구성원", "참여학생", "참여자", "자문위원",
              # 참석자 표의 구분 칸에 적는 사람 종류 — '참여인력' 을 이름으로 읽어 외부참석자 '참여인력 · <사람 이름>'(소속 칸에 이름)이 됐다(2026-12-14 실제)
              "참여인력", "참여연구원", "연구참여자", "참여교원", "내부참석자", "외부참석자", "내부인력", "외부인력", "학생연구원",
              "연구보조원", "보조연구원", "참관", "참관인", "옵저버", "참석", "불참",
              "지도", "참여", "외부", "내부", "책임", "공동"}       # '지도 교수' 처럼 띄운 구분의 앞 낱말
ORG_TAILS = ("학과", "학부", "대학", "대학원", "전공", "센터", "사업단", "공학", "연구소", "본부", "회사", "학교", "캠퍼스", "㈜")
ORG_TAILS_SHORT = ("과", "원", "단", "처", "실", "팀")     # 이름 끝 글자일 수도 있어(김지원) 네 글자 넘을 때만
PHONE_RE = re.compile(r"(?<![\d\-])\(?0\d{1,2}\)?[-.\s]?\d{3,4}[-.\s]?\d{4}(?![\d\-])")
NUMBER_CELL_RE = re.compile(r"\(?(\d{6,13})\)?")
DASH_RE = re.compile(r"[-–—―=xX×/]|없음|해당없음")
DATE_RE = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
SHORT_DATE_RE = re.compile(r"(?<!\d)(\d{2})\s*\.\s*(\d{1,2})\s*\.\s*(\d{1,2})(?!\d)")
TIME_RE = re.compile(r"(\d{1,2})\s*(?::|시)\s*(\d{2})?")
BULLET_RE = re.compile(r"^\s*(?:[▪■□●○◦•·\-–※▶►◆◇]+|\d{1,2}[.)]|[가-하][.)]|\(\d{1,2}\))\s*")
PAGE_LINE_RE = re.compile(r"^\s*[-–]?\s*\d{1,3}\s*[-–]?\s*$|^\s*\d{1,3}\s*/\s*\d{1,3}\s*$")
_WIDE = str.maketrans({chr(0xFF10 + i): str(i) for i in range(10)} | {"：": ":", "（": "(", "）": ")", "－": "-", "～": "~", "．": ".",
                                                                       " ": " ", "　": " "})
CONTENT_LIMIT = 1500           # 회의내용을 읽을 때의 한도(문장 끝에서). ERP 칸 한도(한글 1000자)는 넣을 때 card_erp.FIELD_LIMITS 로 다시 자른다


@dataclass
class Parsed:
    used: dt.date | None = None
    start: str = ""
    end: str = ""
    when: str = ""                 # 일시 · 기간 칸의 글 그대로 — 학회 기간(시작 ~ 끝 날짜)을 card.date_range 가 다시 읽는다
    place: str = ""
    topic: str = ""
    agenda: str = ""               # ERP 회의목적(#CFRC_PURS) 에 넣을 한 줄 — 주제가 있으면 주제, 없으면 안건
    content: list[str] = field(default_factory=list)
    people: list[tuple[str, str, str]] = field(default_factory=list)      # (소속, 이름, 학번 · 사번)
    found: list[str] = field(default_factory=list)                        # 찾은 칸 이름(값 없이 — 기록용)
    notes: list[str] = field(default_factory=list)

    def score(self) -> int:
        return sum(bool(x) for x in (self.used or self.start, self.place, self.agenda, self.content, self.people))


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def normalize(text: str) -> str:
    text = str(text or "").translate(_WIDE)
    # 글꼴에 없는 글자(쌍점 · 하이픈)가 제어 문자나 사용자 정의 영역 글자로 읽히기도 한다 — '17\x1b00' · '17\ue09200' → '1700'
    # (시각 · 전화로 다시 읽는다)
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\ue000-\uf8ff\u200b-\u200f\u2060\ufeff\u00ad]", "", text)   # 보이지 않는 글자(폭 없는 띄어쓰기 등)도
    if re.search(r"(?<!\d)\d \d \d \d(?!\d)", text):             # 한 글자씩 띄운 숫자
        text = re.sub(r"(?<!\d)\d(?: \d)+(?!\d)", lambda m: m.group(0).replace(" ", ""), text)
    return "\n".join(re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines())


def _word_re(word: str) -> str:
    return r"\s*".join(re.escape(c) for c in word)


# 특강 · 행사 계획(안) · 결과보고 · 서명부 — 회의록이 따로 없는 회의비(특강 · 행사에 든 회의비)는 그 문서로 회의록등록 창을 채운다
# (담당자 2026-12-14 "회의록이 따로 있지 않은 회의비 … 특강이나 행사 계획안, 결과보고를 첨부 … 해당 문서에 있는 정보로 회의록등록을
# 해주면 됩니다. 보통 참석자 정보는 결과보고에 서명부로 첨부"). 실제 문서는 아직 못 봤다 — 공문 · 보고서에서 흔한 칸 이름을 모두 받는다.
EVENT_FIELDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("when", ("행사일시", "운영일시", "교육일시", "특강일시", "강연일시", "개최일시", "추진일시", "일시", "행사일자", "운영일자", "개최일자",
              "일자", "날짜", "행사기간", "운영기간", "교육기간", "추진기간", "기간")),
    ("place", ("행사장소", "운영장소", "교육장소", "특강장소", "강연장소", "개최장소", "장소")),
    ("team", ()),
    ("people", ("참석자명단", "참여자명단", "참석자", "참여자")),
    ("topic", ("행사명", "특강명", "교육명", "강연명", "학회명", "학술대회명", "대회명", "프로그램명", "과정명", "행사주제", "특강주제",
               "강연주제", "주제", "제목", "행사목적", "운영목적", "추진목적", "목적")),
    ("agenda", ()),
    ("content", ("주요내용", "추진내용", "운영내용", "행사내용", "교육내용", "특강내용", "강연내용", "세부내용", "추진결과", "운영결과",
                 "행사결과", "주요결과", "결과", "내용")),
)
EVENT_TAILS = ("향후계획", "향후일정", "기타사항", "소요예산", "예산집행", "집행내역", "예산내역", "소요경비", "경비내역", "행사사진", "활동사진",
               "운영사진", "참석자서명부", "서명부", "만족도조사", "만족도", "붙임", "작성자", "개선사항", "건의사항")
EVENT_STRONG = {w for key, words in EVENT_FIELDS for w in words if len(w) >= 3} | {"행사명", "특강명", "교육명", "강연명", "학회명", "대회명"}


@dataclass(frozen=True)
class _Labels:
    fields: tuple
    strong: frozenset
    labels: tuple
    label_re: re.Pattern
    tail_re: re.Pattern
    short_tail_re: re.Pattern


def _labels(fields, strong, tails, short_tails) -> _Labels:
    labels = tuple(sorted(((key, word) for key, words in fields for word in words), key=lambda kw: -len(kw[1])))
    return _Labels(fields=fields, strong=frozenset(strong), labels=labels,
                   label_re=re.compile("|".join(f"(?P<l{n}>{_word_re(word)})" for n, (_k, word) in enumerate(labels))),
                   tail_re=re.compile(r"^\s*(?:" + "|".join(_word_re(w) for w in sorted(tails, key=len, reverse=True)) + r")(?=\s|[:：]|$)"),
                   short_tail_re=re.compile(r"^\s*(?:" + "|".join(_word_re(w) for w in short_tails) + r")\s*(?:[:：].*)?$"))


MINUTES = _labels(FIELDS, STRONG, TAILS, SHORT_TAILS)
EVENT = _labels(EVENT_FIELDS, EVENT_STRONG, EVENT_TAILS, SHORT_TAILS)
_LABELS = MINUTES.labels
_LABEL_RE = MINUTES.label_re
_TAIL_RE = MINUTES.tail_re
_SHORT_TAIL_RE = MINUTES.short_tail_re
# 줄 머리의 번호 · 기호('1.' · '가.' · '□' · '○') — 공문 · 보고서는 칸 이름 앞에 붙인다('1. 일 시 : …')
HEAD_MARK_RE = re.compile(r"(?:[▪■□●○◦•·\-–※▶►◆◇]+|\d{1,2}[.)]|[가-하][.)]|\(\d{1,2}\)|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ][.)]?|\d{1,2}\s*[.)]\s*[가-하][.)])\s*")


def _hits(text: str, kind: _Labels = MINUTES) -> list[tuple[int, int, str, str]]:
    """칸 이름의 자리 (시작, 끝, 열쇠, 칸 이름) — 열쇠마다 하나(긴 칸 이름 '회의 일시' 가 있으면 그것, 없으면 처음 짧은 것),
    회의 내용 칸 뒤의 것은 보지 않는다(본문)."""
    found: list[tuple[int, int, str, str, bool]] = []
    pos = 0
    while True:
        m = kind.label_re.search(text, pos)
        if not m:
            break
        pos = m.start() + 1
        key, word = kind.labels[int(m.lastgroup[1:])]
        before = text[m.start() - 1] if m.start() else "\n"
        after = text[m.end()] if m.end() < len(text) else "\n"
        if re.match(r"[가-힣A-Za-z]", before) or re.match(r"[가-힣A-Za-z]", after):
            continue                                       # 더 긴 낱말의 일부('회의장소는' · '작성일자')
        strong = word in kind.strong
        head = text[text.rfind("\n", 0, m.start()) + 1:m.start()].strip()
        line_head = not head or bool(HEAD_MARK_RE.fullmatch(head))
        if not strong and not line_head:
            # 짧은 칸 이름이 줄 가운데 — 앞뒤가 띄어쓰기(또는 쌍점)일 때만, '내용' 은 줄 머리에서만
            if key == "content" or not before.isspace() or not (after.isspace() or after in ":："):
                continue
        found.append((m.start(), m.end(), key, word, strong))
        pos = m.end()
    contents = [h for h in found if h[2] == "content"]
    content = next((h for h in contents if h[4]), contents[0] if contents else None)
    limit = content[0] if content else len(text)
    chosen = [content[:4]] if content else []
    for key, _words in kind.fields:
        if key == "content":
            continue
        mine = [h for h in found if h[2] == key and h[0] < limit]
        pick = next((h for h in mine if h[4]), mine[0] if mine else None)
        if pick:
            chosen.append(pick[:4])
    chosen.sort()
    # 겹친 것(한 칸 이름 안의 짧은 이름)은 앞의 것만
    out: list[tuple[int, int, str, str]] = []
    for hit in chosen:
        if out and hit[0] < out[-1][1]:
            continue
        out.append(hit)
    return out


def _value(text: str, hits, index: int) -> str:
    start = hits[index][1]
    end = hits[index + 1][0] if index + 1 < len(hits) else len(text)
    return text[start:end].strip(" \n:：")


def _when(value: str) -> tuple[dt.date | None, str, str]:
    day = None
    hit = DATE_RE.search(value)
    rest = value
    if hit:
        try:
            day = dt.date(int(hit.group(1)), int(hit.group(2)), int(hit.group(3)))
        except ValueError:
            day = None
        rest = value[hit.end():]
    else:
        short = SHORT_DATE_RE.search(value)
        if short:
            try:
                day = dt.date(2000 + int(short.group(1)), int(short.group(2)), int(short.group(3)))
            except ValueError:
                day = None
            rest = value[short.end():]
    # 오전 · 오후는 그 시각 바로 앞의 것을 따른다 — '오전 11시 30분 ~ 오후 1시' 를 11:30~01:00 으로 읽었다(2026-11-16 검수)
    times = []
    for hit in TIME_RE.finditer(rest):
        h, m = hit.group(1), hit.group(2)
        hour = int(h)
        before = rest[:hit.start()]
        am_at, pm_at = before.rfind("오전"), before.rfind("오후")
        if pm_at > am_at and hour < 12:
            hour += 12
        if hour < 24:
            times.append((hour, m or "00"))
    if len(times) > 1 and (times[1][0], times[1][1]) < (times[0][0], times[0][1]) and times[1][0] < 12 and times[1][0] + 12 < 24:
        times[1] = (times[1][0] + 12, times[1][1])        # '12:30~1:30' — 끝이 시작보다 이르면 오후
    times = [f"{hh:02d}:{mm}" for hh, mm in times]
    if not times:
        # 글꼴에 쌍점이 없으면 '17:00' 이 '1700' 으로 읽히기도 한다(PDF 글꼴)
        times = [f"{h}:{m}" for h, m in re.findall(r"(?<![\d.])([01]\d|2[0-3])([0-5]\d)(?![\d.])", rest)]
    return day, times[0] if times else "", times[1] if len(times) > 1 else ""


def _one_line(value: str) -> str:
    parts = [BULLET_RE.sub("", line).strip() for line in value.splitlines()]
    return " ".join(p for p in parts if p)


def _agenda(value: str) -> str:
    """안건 칸 — '▪안건1: …' 줄마다 머리를 떼고 ' / ' 로 이음."""
    items = []
    for line in value.splitlines():
        line = BULLET_RE.sub("", line).strip()
        line = re.sub(r"^안\s*건\s*\d*\s*[:：.)]\s*", "", line)
        if not line:
            continue
        if items and not BULLET_RE.match(line) and not re.match(r"^안\s*건", line) and len(items[-1]) > 25:
            items[-1] += " " + line                        # 앞 안건이 줄을 넘김
        else:
            items.append(line)
    return " / ".join(items)


def _content(text: str, kind: _Labels = MINUTES) -> tuple[list[str], bool]:
    lines = []
    for line in text.splitlines():
        bare = HEAD_MARK_RE.sub("", line, count=1) if HEAD_MARK_RE.match(line) else line
        if kind.tail_re.match(line) or kind.short_tail_re.match(line) or (bare is not line and kind.tail_re.match(bare)):
            break
        if PAGE_LINE_RE.match(line) or not line.strip():
            continue
        lines.append(line.strip())
    if not lines:
        return [], False
    longest = max(len(line) for line in lines)
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines:
        current.append(line)
        if re.search(r"(?:다|음|함|됨|요|임)\s*[.。]$|[.。]$", line) and len(line) < longest * 0.85:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    total, out, cut = 0, [], False
    for para in paragraphs:
        if total + len(para) > CONTENT_LIMIT:
            room = CONTENT_LIMIT - total
            head = para[:room]
            end = max(head.rfind(". "), head.rfind("다."))
            if end > 40:
                out.append(head[:end + (2 if head[end:end + 2] == "다." else 1)].strip())
            cut = True
            break
        out.append(para)
        total += len(para)
    return out, cut


# ── 참석자 표 ──────────────────────────────────────────────────────
def _head_kind(token: str) -> str:
    t = token.strip().lower()
    for kind, words in HEADS:
        if t in {w.lower() for w in words}:
            return kind
    return ""


def _merge_spaced(tokens: list[str]) -> list[tuple[str, int]]:
    """'이 름' · '연 락 처' 처럼 한 글자씩 띄운 머리글을 붙인다(머리글 낱말이 될 때만). (낱말, 원래 목록에서 그다음 자리)."""
    out: list[tuple[str, int]] = []
    i = 0
    while i < len(tokens):
        merged = False
        if len(tokens[i]) == 1:
            for n in (4, 3, 2):
                if i + n <= len(tokens) and all(len(t) == 1 for t in tokens[i:i + n]):
                    word = "".join(tokens[i:i + n])
                    if _head_kind(word) or word == "참석자":
                        out.append((word, i + n))
                        i += n
                        merged = True
                        break
        if not merged:
            out.append((tokens[i], i + 1))
            i += 1
    return out


def _is_name(token: str) -> bool:
    t = token.strip()
    if t in ROLE_WORDS or t.endswith(("교수", "학생", "조교", "인력", "참석자")) or _head_kind(t):
        return False
    if re.fullmatch(r"[가-힣]{2,5}", t):
        return not (t.endswith(ORG_TAILS) or (len(t) > 3 and t.endswith(ORG_TAILS_SHORT)))
    return False


def _is_number(token: str) -> bool:
    hit = NUMBER_CELL_RE.fullmatch(token.strip())
    return bool(hit) and not idnums._phone_like(hit.group(1))


def _is_dash(token: str) -> bool:
    return bool(DASH_RE.fullmatch(token.strip()))


def _is_phone(token: str) -> bool:
    # 글꼴에 하이픈이 없으면 '010-1111-2222' 가 '01011112222' 로 읽히기도 한다
    return bool(PHONE_RE.fullmatch(token.strip()) or re.fullmatch(r"0\d{8,10}", token.strip()))


def unglue(text: str) -> str:
    """칸 사이 띄어쓰기 없이 붙어 읽힌 칸을 떼어 낸다 — 담당자 2026-11-12 실제: 글자를 좁혀 쓴 학과 칸 다음의 학번이 '데 이 터 … 학 과202600001' 으로
    붙어 나와 학과가 '…과202600001' 이라는 낯선 소속이 됐고 그 사람이 외부참석자로 들어갔다. 글자 · 괄호 뒤에 바로 붙은 6~13자리 번호, 번호 뒤에 바로 붙은 전화."""
    text = re.sub(r"(?<=[가-힣A-Za-z)\]])(?=\(?\d{6,13}\)?(?!\d))", " ", text)
    text = re.sub(r"(?<=[가-힣A-Za-z)\]])(?=0\d{1,2}-\d{3,4}-\d{4})", " ", text)
    return re.sub(r"(?<=\d)(?=0\d{1,2}-\d{3,4}-\d{4}(?!\d))", " ", text)


def _people(region: str, value: str = "") -> tuple[list[tuple[str, str, str]], str]:
    """참석자 칸의 글 → (소속, 이름, 번호) 줄들과 읽은 방법('표' · '이름 나열' · ''). region 은 표를 찾을 넓은 글, value 는 '참석자' 칸의 값만."""
    raw = unglue(region).split()
    merged = _merge_spaced(raw)
    # 머리글 — 처음 나오는 머리글 낱말이 이어진 무리(이름 열이 있어야). 띄운 글자는 머리글에서만 붙인다(학과 칸 '데 이 터 …' 는 그대로)
    start = next((i for i, (t, _e) in enumerate(merged) if _head_kind(t)), None)
    cols: list[str] = []
    if start is not None:
        i = start
        while i < len(merged) and _head_kind(merged[i][0]):
            cols.append(_head_kind(merged[i][0]))
            i += 1
        if "name" in cols:
            rest = raw[merged[i - 1][1]:]
            # 합친 '참 석 자' 칸 이름이 표 가운데에 읽혔으면 뺀다
            words = _merge_spaced(rest)
            tokens = [w for w, _e in words if w != "참석자"] if any(w == "참석자" for w, _e in words) else rest
            rows = _table_rows(tokens, cols)
            if rows:
                return rows, "표"
    # 표가 아니면 '홍길동, 김철수(컴퓨터공학과) …' 처럼 이름을 늘어놓은 것
    rows = []
    for token in re.split(r"[,、·/\s]+", value or region):
        token = re.sub(r"[()\[\]]", " ", token).strip()
        name = token.split(" ")[0] if token else ""
        if _is_name(name) and name not in [r[1] for r in rows]:
            rows.append(("", name, ""))
    return (rows, "이름 나열") if len(rows) >= 2 else ([], "")


def _table_rows(tokens: list[str], cols: list[str]) -> list[tuple[str, str, str]]:
    """머리글 열 차례로 칸 종류를 보며 줄을 나눈다 — 빈 칸(학번 없음 등)은 그 종류의 낱말이 안 오면 건너뛴다."""
    rows: list[tuple[str, str, str]] = []
    i, guard = 0, 0
    while i < len(tokens) and len(rows) < 80 and guard < 400:
        guard += 1
        start = i
        cells: dict[str, str] = {}
        for n, kind in enumerate(cols):
            if i >= len(tokens):
                break
            tok = tokens[i]
            nxt = cols[n + 1] if n + 1 < len(cols) else ""
            if kind == "seq":
                if re.fullmatch(r"\d{1,3}", tok):
                    i += 1
            elif kind == "role":
                if not _is_name(tok) or (i + 1 < len(tokens) and _is_name(tokens[i + 1]) and nxt == "name"):
                    taken = [tok]
                    i += 1
                    # '지도 교수' 처럼 두 낱말 — 다음 것도 이름이 아니고 그다음이 이름일 때
                    if nxt == "name" and i + 1 < len(tokens) and not _is_name(tokens[i]) and _is_name(tokens[i + 1]) \
                            and not _is_number(tokens[i]) and not _is_phone(tokens[i]):
                        taken.append(tokens[i])
                        i += 1
                    cells["role"] = " ".join(taken)
            elif kind == "name":
                if _is_name(tok):
                    cells["name"] = tok
                    i += 1
                elif re.fullmatch(r"[A-Za-z][A-Za-z.\-']*", tok):             # 외국인 이름 — 영문 낱말이 이어진 것
                    taken = []
                    while i < len(tokens) and re.fullmatch(r"[A-Za-z][A-Za-z.\-']*", tokens[i]):
                        taken.append(tokens[i])
                        i += 1
                    cells["name"] = " ".join(taken)
                else:
                    break
            elif kind == "org":
                taken = []
                while i < len(tokens):
                    t = tokens[i]
                    if taken and (_is_number(t) or _is_phone(t) or (_is_dash(t) and nxt in ("no", "phone"))):
                        break
                    if taken and nxt in ("", "role") and (t in ROLE_WORDS or (nxt == "" and _is_name(t))):
                        break
                    if taken and nxt == "name" and _is_name(t):
                        break
                    if not taken and (_is_number(t) or _is_phone(t)):
                        break
                    if not taken and _is_dash(t):
                        i += 1
                        break
                    if t in ROLE_WORDS and "role" in cols:
                        # 구분 열이 있는 표에서 '팀장' · '멘토' 는 다음 사람 줄의 첫 칸이다 — 소속 칸이 빈 줄이 다음 줄의 '팀장 신○○ AI융합학과' 를
                        # 소속으로 가져가고 번호까지 밀려 맞지 않았다(2026-12-14 실제)
                        break
                    taken.append(t)
                    i += 1
                    # 마지막 열이면 한 낱말. 한 글자씩 띄워 읽힌 학과('데 이 터 사 이 언 스 학 과')는 길게
                    if nxt == "" or len(taken) >= (16 if all(len(x) == 1 for x in taken) else 4):
                        break
                cells["org"] = "".join(taken) if taken and all(len(t) == 1 for t in taken) else " ".join(taken)
            elif kind == "no":
                if _is_number(tok):
                    cells["no"] = idnums.clean(tok)
                    i += 1
                elif _is_dash(tok):
                    i += 1
            elif kind == "phone":
                if _is_phone(tok) or _is_dash(tok):
                    i += 1
            elif kind == "mail":
                if "@" in tok:
                    i += 1
            # sign · 그 밖 — 글자가 없는 칸이 많아 건너뛴다
        if cells.get("name"):
            rows.append((cells.get("org", ""), cells["name"], cells.get("no", "")))
        if i == start:
            i += 1                                         # 한 줄도 못 읽으면 한 낱말 넘겨 다시 맞춘다
    return rows


# ── 전체 ───────────────────────────────────────────────────────────
def looks_like(text: str, name: str = "") -> bool:
    """회의록 PDF 같은가 — 이름에 '회의록', 또는 첫머리에 '회의록' 이 있고 회의일시 · 참석자 · 회의내용 칸 가운데 둘. 공문(수신 · 시행)은 아니다."""
    flat = _squash(text[:3000])
    if not flat:
        return False
    if "회의록" in name.replace(" ", ""):
        return True
    if "공문" in name or ("수신" in flat[:400] and ("시행" in flat or "발신" in flat)):
        return False
    labels = sum(any(w in flat for w in words) for words in (("회의일시", "일시"), ("참석자",), ("회의내용", "논의내용", "주요내용")))
    return "회의록" in flat[:300] and labels >= 2


def signers(text: str) -> list[tuple[str, str, str]]:
    """서명부(참석자 서명 표)의 (소속, 이름, 번호) — '서명부' 낱말 뒤의 표, 없으면 글 전체에서 머리글(성명 · 이름)이 있는 표만.
    이름을 늘어놓은 글은 보지 않는다(보고서 본문의 낱말을 사람으로 읽지 않게). 손글씨로 쓴 이름은 글자가 없어 AI 가 읽는다."""
    text = unglue(normalize(text))
    at = re.search(r"서\s*명\s*부|참\s*석\s*자\s*명\s*단|참\s*석\s*자\s*서\s*명", text)
    rows, how = _people(text[at.end():] if at else text)
    return rows if how == "표" else []


ITEM_LINE_RE = re.compile(r"^\s*[가-힣A-Za-z ]{2,14}\s*[:：]")
TITLE_TAIL_RE = re.compile(r"\s*(?:결\s*과\s*보\s*고\s*서?|운\s*영\s*결\s*과|추\s*진\s*결\s*과|개\s*최\s*결\s*과|"
                           r"(?:운\s*영|추\s*진|개\s*최|시\s*행)?\s*계\s*획\s*(?:\(\s*안\s*\)|안)?|보\s*고\s*서?|알\s*림)\s*$")


def _item(value: str) -> str:
    """한 칸의 값(장소 · 일시 · 행사명)만 — 다음 번호 줄('4. 참석 대상 : …')이나 '칸 이름 :' 줄 앞까지. 공문 · 보고서는 칸이 번호 줄로 이어진다."""
    keep = []
    for line in value.splitlines():
        # 값이 칸 이름 다음 줄에서 '- 공학관 101호' 처럼 기호로 시작하기도 한다 — 이미 값이 있을 때만 다음 칸으로 본다
        if any(k.strip() for k in keep) and line.strip() and (HEAD_MARK_RE.match(line.strip()) or ITEM_LINE_RE.match(line)):
            break
        keep.append(line)
    return "\n".join(keep)


def doc_title(text: str) -> str:
    """보고서 · 계획의 제목 — 첫 글줄에서 '결과 보고' · '계획(안)' 꼬리를 뗀 것('2026 데이터보안 특강 결과 보고' → '2026 데이터보안 특강').
    결과 · 계획 · 보고가 든 줄이 처음 다섯 줄 안에 없으면 ''(공문 머리 · 표 칸을 제목으로 읽지 않게)."""
    for line in [ln.strip() for ln in normalize(text).splitlines() if ln.strip()][:5]:
        flat = _squash(line)
        if 4 <= len(flat) <= 80 and re.search(r"결과|계획|보고", flat) and not ITEM_LINE_RE.match(line):
            title = TITLE_TAIL_RE.sub("", line).strip(" -·:")
            if len(_squash(title)) >= 2:
                return title
    return ""


def parse(text: str, kind: str = "minutes") -> Parsed:
    """kind 'minutes' — 회의록 PDF. 'event' — 특강 · 행사 계획(안) · 결과보고(회의록이 따로 없는 회의비, EVENT_FIELDS) — 참석자 칸이 없으면 서명부 표."""
    labels = EVENT if kind == "event" else MINUTES
    text = normalize(text)
    out = Parsed()
    hits = _hits(text, labels)
    values = {key: _value(text, hits, n) for n, (_s, _e, key, _w) in enumerate(hits) if key != "content"}
    if kind == "event":
        values = {key: (value if key == "people" else _item(value)) for key, value in values.items()}
    if "when" in values:
        out.used, out.start, out.end = _when(values["when"])
        out.when = _one_line(values["when"])[:120]
    if "place" in values:
        out.place = _one_line(values["place"])[:120]
        if DATE_RE.search(out.place) or TIME_RE.fullmatch(out.place):
            out.place = ""
    if "topic" in values:
        out.topic = _one_line(values["topic"])[:200]
    if "agenda" in values:
        out.agenda = _agenda(values["agenda"])[:300]
    if kind == "event" and not out.topic:
        out.topic = doc_title(text)                        # 행사명 칸이 없으면 문서 제목('… 특강 결과 보고' → '… 특강')
        if out.topic:
            out.found.append("제목")
    if not out.agenda and out.topic:
        out.agenda = out.topic
    elif out.topic:
        out.agenda = out.topic                             # 회의목적은 한 줄 — 주제가 있으면 주제
    content = next((n for n, h in enumerate(hits) if h[2] == "content"), None)
    if content is not None:
        out.content, cut = _content(text[hits[content][1]:].lstrip(" \t:："), labels)
        if cut:
            out.notes.append(f"회의내용이 길어 앞 {CONTENT_LIMIT}자 안쪽만 넣음")
    if "people" in values:
        # 표 머리글 · 줄이 '참 석 자' 칸 이름보다 앞에 읽혔을 수 있어(합친 칸) 앞 칸의 값부터 본다 — 머리글 낱말에서 시작하므로 앞 값은 건너뛴다
        n = next(k for k, h in enumerate(hits) if h[2] == "people")
        wide = text[hits[n - 1][1] if n else 0:hits[n + 1][0] if n + 1 < len(hits) else len(text)]
        out.people, how = _people(wide, values["people"])
        out.people = _not_elsewhere(out.people, text, hits, n, values)
        if how:
            out.found.append(f"참석자({how} {len(out.people)}명 · 번호 {sum(1 for p in out.people if p[2])}명)")
    if kind == "event" and not out.people:
        out.people = signers(text)
        if out.people:
            out.found.append(f"서명부({len(out.people)}명 · 번호 {sum(1 for p in out.people if p[2])}명)")
    for key, label in (("when", "일시"), ("place", "장소"), ("topic", "주제"), ("agenda", "안건")):
        if key in values and (key != "when" or out.used or out.start):
            out.found.append(label)
    if out.content:
        out.found.append("내용")
    return out


def _not_elsewhere(people: list[tuple[str, str, str]], text: str, hits, at: int, values: dict) -> list[tuple[str, str, str]]:
    """참석자 표로 읽은 줄 가운데 그 글이 다른 칸(팀명 · 프로젝트명 · 주제 · 안건)이나 문서 첫머리에도 그대로 있는 것은 사람이 아니다 —
    2026-12-14 실제: 프로젝트 이름 'AI Data Center 장애 로그 분석 Agent' 가 참석자 표 글에 섞여 이름 'AI Data Center' · 소속 '장애 로그 분석 Agent' 인
    외부참석자로 ERP 회의록등록에 들어갔다. 번호(학번 · 사번)가 있는 줄은 사람으로 둔다."""
    others = [v for k, v in values.items() if k != "people" and v]
    if hits and at:
        others.append(text[:hits[0][0]])
    # 표 머리글(이름 · 성명)이 든 값은 표 자체다 — 합친 '참 석 자' 칸 이름이 표 뒤에 읽혀 앞 칸의 값에 표가 들어간 꼴(_people 의 wide)
    pool = [_squash(v) for v in others if v and not any(_head_kind(w) == "name" for w, _e in _merge_spaced(v.split()))]
    if not pool:
        return people
    kept = []
    for org, name, no in people:
        joined = _squash(name + org)
        if not no and len(joined) >= 6 and any(joined in v for v in pool):
            continue
        kept.append((org, name, no))
    return kept


def shape(text: str, limit: int = 40) -> list[str]:
    """회의록 PDF 의 글 모양 — 칸을 못 읽었을 때 기록에 남긴다. 칸 이름 · 머리글 · 숫자 꼴만 두고 다른 한글은 □, 영문은 a, 7자리 넘는 숫자는 #."""
    keep = {w for _k, words in FIELDS + EVENT_FIELDS for w in words} | set(EVENT_TAILS) | {"서명부", "결과보고", "계획", "특강", "행사"} | {w for _k, words in HEADS for w in words} | set(TAILS) | set(SHORT_TAILS) | ROLE_WORDS | {"회의록", "회의", "양식"}
    chars = set("".join(keep))

    def mask(m: re.Match) -> str:
        word = m.group(0)
        if word in keep or (len(word) == 1 and word in chars):
            return word
        return "□" * len(word)
    out = []
    for line in [line for line in normalize(text).splitlines() if line.strip()][:limit]:
        line = PHONE_RE.sub(lambda m: re.sub(r"\d", "9", m.group(0)), line)
        line = re.sub(r"[가-힣]+", mask, line)
        line = re.sub(r"[A-Za-z]{2,}", lambda m: "a" * len(m.group(0)), line)
        out.append(re.sub(r"\d{7,}", lambda m: "#" * len(m.group(0)), line)[:140])
    return out


# ── 실제로 쓴 금액 — 회의록 · 결과보고(담당자 2026-12-15) ─────────────────────────────────────────
# "계획안 금액은 무시하고 회의록이나 결과보고에 있는 금액을 중심으로 찾아서 카드 내역을 선택해주세요" — 공문 · 계획(안)의 금액은 지원 한도라
# 결제한 금액이 아니다(그날 결제는 그보다 적었다). 회의록 · 결과보고의 글에서 쓴 돈을 뜻하는 말(집행 · 사용 · 결제 · 회의비 · 식비 …) 바로 뒤의
# 금액만 읽고, 예산 · 계획 · 1인당 · 한도 · 지원 같은 말 뒤의 금액은 읽지 않는다. 표 머리글이 '예산 | 집행액' 이면 집행액 열.
# 실제 학생 회의록 · 결과보고의 글자 배치는 아직 못 봤다 — 애매하면 읽지 않는다(사람이 고른다).
SPENT_WORDS = ("집행", "사용", "결제", "지출", "실적", "정산", "회의비", "식비", "식대", "다과", "간식", "음료", "경비", "금액", "영수")
PLAN_WORDS = ("예산", "계획", "예정", "소요", "신청금", "신청액", "한도", "인당", "단가", "기준", "이내", "이하", "최대", "잔액", "잔여",
              "남은", "지원", "배정", "편성", "사업비")
TOTAL_WORDS = ("합계", "총액", "총계", "총")
# 표 머리글의 열 — 계획 쪽 · 쓴 쪽(‘집행률’ 같은 비율 열은 뺀다)
HEAD_PLAN = ("예산", "계획", "예정", "신청금", "신청액", "배정", "지원", "편성")
HEAD_SPENT = ("집행", "사용", "결제", "지출", "실적", "정산", "실제")
HEAD_OTHER = ("잔액", "잔여", "차액", "남은금액")
SPENT_AMOUNT_RE = re.compile(r"(?<![\d,.\-])(?:금\s*)?(?:₩\s*)?(\d{1,3}(?:,\d{3})+|\d{4,8})(?![\d,]|\.\d)(\s*원)?"
                             r"|(?<![\d.])(\d{1,4})\s*만\s*(?:(\d)\s*천\s*)?원")
SPENT_CONTEXT = 24              # 금액 앞 몇 글자를 칸 이름으로 보나
SPENT_MIN, SPENT_MAX = 1_000, 20_000_000
TABLE_ROWS = 15                 # 머리글 아래 몇 줄을 표의 줄로 보나


@dataclass
class Spent:
    amount: int | None = None
    why: str = ""                  # 기록용 — 찾은 칸 이름(값 · 이름 없이) · 못 정한 까닭


def _amounts(line: str) -> list[tuple[int, int, int]]:
    """줄의 금액 (시작, 끝, 값) — 콤마 묶음 · '…원' · 'N만 N천원'. 날짜 · 학번 · 전화 · 비율은 아니다."""
    out = []
    for m in SPENT_AMOUNT_RE.finditer(line):
        if m.group(3):
            value = int(m.group(3)) * 10000 + int(m.group(4) or 0) * 1000
        else:
            digits = m.group(1)
            if "," not in digits and not m.group(2):
                continue                                   # 콤마도 '원' 도 없는 숫자(연도 · 시각 · 번호)
            after = line[m.end():m.end() + 2].strip()[:1]
            if not m.group(2) and after and after in "%명년월일시분개건회쪽":
                continue
            value = int(digits.replace(",", ""))
        if SPENT_MIN <= value <= SPENT_MAX:
            out.append((m.start(), m.end(), value))
    return out


def _has(words, text: str) -> str:
    flat = _squash(text)
    return next((w for w in words if w in flat), "")


def _head_kinds(line: str) -> list[str]:
    """표 머리글의 열 — 'plan' · 'spent' 차례. 계획 · 쓴 쪽이 다 있어야 표로 본다."""
    found = []
    for word, kind in [(w, "plan") for w in HEAD_PLAN] + [(w, "spent") for w in HEAD_SPENT] + [(w, "other") for w in HEAD_OTHER]:
        for m in re.finditer(_word_re(word), line):
            if re.match(r"\s*(?:률|율|비율|대비)", line[m.end():]):
                continue
            found.append((m.start(), m.end(), kind))
    found.sort()
    kinds: list[str] = []
    last_end = -1
    for start, end, kind in found:
        # 한 열의 머리글이 두 낱말('실제 사용 금액')이면 한 열 — 같은 쪽 낱말이 띄어쓰기 · '금액' 만 사이에 두고 이어지면 합친다
        if kinds and kinds[-1] == kind and not re.sub(r"\s|금액|액", "", line[last_end:start]):
            last_end = end
            continue
        kinds.append(kind)
        last_end = end
    return kinds if "plan" in kinds and "spent" in kinds else []


def _total(context: str) -> bool:
    flat = _squash(context)
    return any(w in flat for w in TOTAL_WORDS[:3]) or flat.startswith("총") or flat in ("계", "계:")


def spent_amount(text: str) -> Spent:
    """회의록 · 결과보고의 글에서 실제로 쓴 금액 하나 — 확실하지 않으면 Spent(None, 까닭)."""
    lines = [line for line in normalize(text).splitlines() if line.strip()]
    table_lines: set[int] = set()
    rows: list[tuple[int, bool]] = []
    for n, line in enumerate(lines):
        if _amounts(line):
            continue
        kinds = _head_kinds(line)
        if not kinds:
            continue
        spent_at = kinds.index("spent")
        for k in range(n + 1, min(len(lines), n + 1 + TABLE_ROWS)):
            if k in table_lines:
                continue
            got = _amounts(lines[k])
            if not got:
                continue
            table_lines.add(k)
            if len(got) == len(kinds):
                rows.append((got[spent_at][2], _total(lines[k][:got[0][0]])))
    if rows:
        totals = sorted({v for v, t in rows if t})
        if len(totals) == 1:
            return Spent(totals[0], "표의 합계 줄 · 집행(사용) 열")
        values = sorted({v for v, _t in rows})
        if len(values) == 1:
            return Spent(values[0], "표의 집행(사용) 열")
        return Spent(None, f"표의 집행(사용) 열에 금액이 여럿({len(values)}개)이고 합계 줄이 없음")
    cands: list[tuple[int, bool, str]] = []
    for n, line in enumerate(lines):
        if n in table_lines:
            continue
        prev_end = 0
        for i, (start, end, value) in enumerate(_amounts(line)):
            context = line[prev_end:start][-SPENT_CONTEXT:]
            prev_end = end
            if _has(PLAN_WORDS, context):
                continue
            word = _has(SPENT_WORDS, context)
            if word:
                cands.append((value, _total(context), word))
                continue
            nearby = " ".join(lines[max(0, n - 2):n]) + " " + line[:start]
            if _total(context) and _has(SPENT_WORDS, nearby) and not _has(PLAN_WORDS, nearby):
                cands.append((value, True, "합계"))
                continue
            if i == 0 and not re.sub(r"[\s:：|·\-()\[\]]", "", context) and n and not _amounts(lines[n - 1]):
                label = lines[n - 1][-SPENT_CONTEXT:]           # 칸 이름이 윗줄에(표의 칸이 줄로 나뉨)
                word = _has(SPENT_WORDS, label)
                if word and not _has(PLAN_WORDS, label):
                    cands.append((value, _total(label), word))
    if not cands:
        return Spent(None, "쓴 금액을 뜻하는 칸이 없음")
    words = "·".join(dict.fromkeys(w for _v, _t, w in cands))
    totals = sorted({v for v, t, _w in cands if t})
    if len(totals) == 1:
        return Spent(totals[0], f"합계({words})")
    values = sorted({v for v, _t, _w in cands})
    if len(values) == 1:
        return Spent(values[0], words)
    parts = sorted((v for v, t, _w in cands if not t), reverse=True)
    if len(parts) >= 3 and parts[0] == sum(parts[1:]):
        return Spent(parts[0], f"합계({words})")            # 식비 + 다과 = 합계(합계라는 말 없이)
    return Spent(None, f"쓴 금액이 여럿({len(values)}개)")
