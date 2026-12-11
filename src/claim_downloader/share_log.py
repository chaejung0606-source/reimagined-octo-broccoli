"""문제 보내기 — 최근 실행 기록(_실행로그.txt)에서 개인정보를 가린 사본을 만든다. Qt 없음(테스트가 PySide6 없이 본다).

담당자는 문제가 생기면 `_실행로그.txt` 를 통째로 채팅에 붙여 왔다. 그 기록에는 학생 이름 · 학번 · 계좌번호 · 예금주가 그대로 있어
(장학금 흐름이 진단을 위해 남긴다) 매번 손으로 가려야 했다. 그래서 가린 사본을 `_공유용로그.txt` 로 남기고 클립보드에 복사한다.

가리는 것: 주민번호 · 계좌번호(끝 4자리만 남김) · 학번(입학 연도만 남김) · 전화 · 메일 · 사용자 폴더 이름 · 이름.
이름은 규칙으로 다 찾을 수 없다 — 앱에 읽어 둔 명단의 이름(names)과, 기록에서 이름이 오는 자리(예금주 · '성공:' · 파일명의
`_이체자_(금액)` · 'N. 이름 (학번' · 첨부 파일 이름의 `(이름_학번)` · `_이름_` · 첨부만 다시 올리기의 `── 이름 (` ·
출장증빙의 `<이름> 출장증빙` · `최단거리 <이름> 가는 길` 등)을 가린다. 그래서 보내기 전에 한 번 훑어보시라고 안내한다.
진단에 필요한 것(시각 · 단계 · ERP 알림 · 금액 · 문서번호 · 결의번호 · 날짜)은 그대로 둔다.
"""
from __future__ import annotations

import re
import time
from collections.abc import Iterable
from pathlib import Path

from . import settings

TAIL_LINES = 800                 # 최근 기록만 — 문제 하나를 보는 데는 이만큼이면 된다
HIDDEN = "○"


def mask_name(name: str) -> str:
    name = str(name or "").strip()
    if not name:
        return name
    if re.search(r"[가-힣]", name):
        return name[0] + HIDDEN * max(1, len(name) - 1)
    return name[0] + "***"


def _keep_last(match: re.Match, keep: int = 4) -> str:
    """숫자는 끝 keep 자리만 남기고 *, 하이픈 · 공백 자리는 그대로."""
    text = match.group(0)
    total = sum(c.isdigit() for c in text)
    seen = 0
    out = []
    for c in text:
        if c.isdigit():
            seen += 1
            out.append(c if seen > total - keep else "*")
        else:
            out.append(c)
    return "".join(out)


_SSN = re.compile(r"(?<![\d*#])[\d#*]{6}\s?-\s?[1-8#*][\d#*]{6}(?![\d*#])")
_PHONE = re.compile(r"(?<!\d)01[016789]-?\d{3,4}-?\d{4}(?!\d)")
_MAIL = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
_DASHED = re.compile(r"(?<![\w-])\d{2,8}(?:-\d{1,8}){1,4}(?![\w-])")
_LONG = re.compile(r"(?<!\d)\d{10,16}(?!\d)")
_STUDENT_NO = re.compile(r"(?<![\d-])(20\d{2})\d{5}(?![\d-])")
_WIN_USER = re.compile(r"(?i)([A-Z]:\\Users\\)[^\\\s/]+")
_NIX_USER = re.compile(r"(/home/|/Users/)[^/\s]+")
# 받은 파일의 글 앞부분(결재문서 · 그림)이 기록에 섞이면 제어 글자가 따라온다. 윈도우 클립보드는 NUL 에서 글을 끊어
# 붙여 넣은 기록이 그 줄에서 잘렸다(2026-10-22 19:34 — 18:35 줄 'Handysoft Approval Document File' 뒤). 줄바꿈 · 탭만 남긴다.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MARK = "\ue000"                 # 남길 번호의 자리 표시 — 숫자 · 낱말 글자가 아니라 번호 규칙에 걸리지 않는다
# 기록에서 이름이 오는 자리(scholarship · session 의 log 글 모양). 여기서 찾은 이름은 기록 전체에서 가린다 —
# 같은 학생이 적요 · 파일 경로 · 신청 전 확인 줄에도 나오는데 그 자리는 이름인지 알 수 없어서다.
_NAME_SPOTS = [
    re.compile(r"(성공\s*:\s*)([^\s·/,)'\]]+(?: [A-Z]{1,4})?)"),                      # 예금주조회 결과
    re.compile(r"(· 예금주 )([^·\s(][^·]*?)(?= · )"),                                 # 소득자를 고른 뒤 ERP 계좌: … · 예금주 X · …
    re.compile(r"(비어 있어 ')([^']+)(?=' 을)"),                                       # 예금주 칸이 비어 있어 'X' 을(를) 넣음
    re.compile(r"(_)([가-힣]{2,5})(?=(?: 등 \d+명)?_\()"),                            # 받은 파일명 _이체자_(금액)
    re.compile(r"((?:^|\s|\()\d{1,3}\. )([가-힣]{2,5}|[A-Z][A-Z ]{2,30}[A-Z])(?= \(| —|\(|:|$)", re.M),   # 1. 이름 (학번 …
    re.compile(r"(소득자 자동 선택: )([^(\s]+)(?=\()"),
    re.compile(r"(^|[\s_(])([가-힣]{2,4})(?= 등 \d+명)", re.M),                      # 첫이름 등 N명
]
# 첨부만 다시 올리기(26절) 줄 · 첨부 파일 이름의 이름 자리. 2026-11-10 담당자 기록에서 `첨부 4/5: … 지출자료(AI개론)_(<이름>_2026*****).pdf` 는
# 학번만 가려지고 이름이 남았고, `── <이름> (교과목) (청구내역 …)` · `✓ <이름> (교과목) — 지움 …` 은 다른 자리에서 그 이름을 찾은 사람만 가려졌다.
# 이름 대신 서류 낱말이 올 수 있는 자리라 _DOC_WORD 로 한 번 더 거른다. 학번은 가린 뒤에 찾으므로 2026***** 꼴도 받는다.
_FILE_EXT = r"\.(?:pdf|hwpx?|xlsx?|docx?|jpe?g|png|gif|bmp|tiff?|heic|zip|txt)(?![A-Za-z0-9])"
_ROW_NAME = r"[가-힣]{2,4}|[A-Z]{2,}(?: [A-Z]+){1,3}"            # 외국인 학생은 명단에 영문 이름(두 낱말 이상 — 'ERP' 같은 말은 안 걸리게)
_ROW_SPOTS = [
    re.compile(r"(\()([가-힣]{2,4})(?=_[\d*#]{4,}[)_])"),                           # 파일 이름 (이름_학번) · (이름_학번_강좌)
    re.compile(r"(_)([가-힣]{2,4})(?=_[^\n]*?" + _FILE_EXT + ")"),                 # 파일 이름 _이름_ — 확장자가 있는 줄만
    # ── 이름 (교과목) (청구내역 …) · ✓ 이름 — 지움 … · 첨부만 다시 올리기 폴더(26절)의 동명이인 줄 '── 이름 · 3번째 줄 (…'
    re.compile(r"((?:──|✓|✗) )(" + _ROW_NAME + r")(?= \(| — | · \d+번째 줄)"),
    re.compile(r"(^(?:\d{2}:\d{2}:\d{2} )?)([가-힣]{2,4})(?= \([^()\n]{1,40}\) — )", re.M),   # 이름 (교과목) — 청구내역에 이 줄이 없음
    # 출장증빙(28절) — 2026-11-10 까지의 판은 '출장증빙 만듦: <이름> 출장증빙_yy.mm.dd.pdf' 와 네이버 지도 구간 이름표
    # '최단거리 <이름> 가는 길' · '최단거리_<이름> 구간 N.png' 를 기록에 남겼다. 지금 판은 이름 대신 '출장자 N' 을 쓰지만 옛 기록도 가린다.
    re.compile(r"(^|[\s/\\(])(" + _ROW_NAME + r")(?= 출장증빙(?:_[\d.\-]+)*\.pdf)", re.M),   # <이름> 출장증빙_yy.mm.dd(-dd)(_2).pdf — 파일 이름 꼴만
    re.compile(r"(최단거리[ _])(" + _ROW_NAME + r")(?= (?:가는 길|오는 길|구간 \d))"),   # 최단거리 <이름> 가는 길 · _<이름> 구간 N
    # 카드청구 회의록등록 창의 참석자(19절) — 2026-11-11 20:18 담당자 기록에 '신청 전 확인: … 회의록에서 못 정한 사람(확인 필요): <이름> · <소속> (…)'
    # · '임의로 넣은 참여인력(확인 필요): <이름>, <이름> — …' 의 이름이 그대로 남았다(목록은 _ATTENDEE_LISTS 가 읽는다)
    re.compile(r"((?:참여인력|내부참석자) 자동 선택: )(" + _ROW_NAME + r")(?= — )"),
    re.compile(r"(외부참석자: )(" + _ROW_NAME + r")(?= · )"),
    re.compile(r"((?:— |^|\s))(" + _ROW_NAME + r")(?=: (?:참여인력 목록에 없어|소속 없이|증빙|참여연구원 명단|회의록에 없는))", re.M),
]
# 참석자 목록 줄 — '…(확인 필요): 가, 나 · 소속 (까닭), 다 —' 의 이름들. 한 줄에 쉼표로 이어지고 이름 뒤에 ' · 소속' · ' (까닭)' 이 붙기도 한다
_ATTENDEE_LISTS = re.compile(r"(?:못 정한 사람|임의로 넣은 참여인력|회의록에 없는 사람)\(확인 필요\): (.+?)(?: — |$)", re.M)
# 이름 자리에 올 수 있지만 이름이 아닌 말 — 기록 전체에서 가리면 글이 망가진다
_NOT_NAMES = {"학생", "사람", "외국인", "교수", "직원", "강사", "비어", "없음", "확인", "저장", "멈춤", "학번", "이름", "출장자",
              "과제", "첨부", "서포터즈", "멘토단", "평가단", "사업단", "소학회", "진행요원", "혁신인재", "학사지원", "계절학기",
              "상반기", "하반기", "여름", "겨울", "본교", "외부", "내부", "기타", "원본", "사본", "최종", "수정"}
_DOC_WORD = re.compile(r"(?:증빙|자료|내역|서류|일지|명단|사진|통장|계좌|공문|양식|영수증|수료증|장학금|지원금|공통|개별|청구|지급|결과|계획|신청|"
                       r"활동|출장|교통|숙박|체류|하이패스|근로|근무|과목|강좌|"
                       r"(?:신청|확인|동의|보고|증명|계획|청구|서약|견적|명세|의뢰|이력|결의|요청|정산|위촉|추천)서)$")


def harvest_names(text: str) -> set[str]:
    found = set()
    for m in _ATTENDEE_LISTS.finditer(text):
        for part in re.split(r",\s*(?![^()]*\))", m.group(1)):          # 괄호 안 쉼표('(이름 · 소속이 같은 사람이 2명)')는 나누지 않는다
            name = re.split(r"\s+[·(]|\(", part.strip(), maxsplit=1)[0].strip()
            if re.fullmatch(_ROW_NAME, name) and name not in _NOT_NAMES:
                found.add(name)
    for spots, strict in ((_NAME_SPOTS, False), (_ROW_SPOTS, True)):
        for spot in spots:
            for m in spot.finditer(text):
                name = m.group(2).strip()
                if len(name) < 2 or name in _NOT_NAMES or re.search(r"\d", name) or (strict and _DOC_WORD.search(name)):
                    continue
                found.add(name)
    return found


def _is_document_number(text: str) -> bool:
    """문서번호 · 결의서 번호(과제번호-YYYYMMDD-N) · 날짜는 개인정보가 아니고 진단에 쓴다."""
    head = text.split("-")[0]
    return bool(re.fullmatch(r"20\d{6}", head)) or bool(re.fullmatch(r"20\d{2}-\d{1,2}-\d{1,2}", text))


def project_numbers() -> set[str]:
    """앱이 아는 과제번호(과제현황에서 읽은 목록 · 저장 폴더의 과제 폴더) — 12자리라 계좌번호 규칙에 걸려 가려지던 것을 남긴다.
    과제번호는 개인정보가 아니고, 로그로 진단할 때 어느 과제의 일인지 알아야 한다(로그 보내기 2026-10-22)."""
    numbers: set[str] = set()
    try:
        from . import navigate
        numbers.update(p.no for p in navigate.load_projects()[0])
    except Exception:  # noqa: BLE001 — 목록이 없어도 가리기는 한다
        pass
    try:
        from . import project_folders
        root = settings.load().out_root
        if root:
            numbers.update(f.no for f in project_folders.folders(root))
    except Exception:  # noqa: BLE001
        pass
    return {n for n in numbers if re.fullmatch(r"\d{12}", n or "")}


def mask_text(text: str, names: Iterable[str] = (), keep: Iterable[str] = ()) -> str:
    """keep 의 번호(과제번호)는 가리지 않는다 — 가리기 전에 표시로 바꿔 두었다가 되돌린다."""
    text = _CONTROL.sub("", text)
    saved: dict[str, str] = {}
    for i, number in enumerate(sorted({str(k) for k in keep if k}, key=len, reverse=True)):
        if number in text:
            mark = _MARK + "".join(chr(0x41 + int(d)) for d in str(i)) + _MARK     # 숫자 없는 표시 — 번호 규칙에 걸리지 않게
            text = text.replace(number, mark)
            saved[mark] = number
    text = _SSN.sub("******-*******", text)
    text = _PHONE.sub(lambda m: m.group(0)[:3] + "-****-****", text)
    text = _MAIL.sub(lambda m: "***@" + m.group(1), text)
    text = _DASHED.sub(lambda m: m.group(0) if _is_document_number(m.group(0)) or sum(c.isdigit() for c in m.group(0)) < 10
                       else _keep_last(m), text)
    text = _LONG.sub(_keep_last, text)
    text = _STUDENT_NO.sub(lambda m: m.group(1) + "*****", text)
    text = _WIN_USER.sub(r"\1<사용자>", text)
    text = _NIX_USER.sub(r"\1<사용자>", text)
    every = {str(n).strip() for n in names if n and len(str(n).strip()) >= 2} | harvest_names(text)
    for name in sorted(every, key=len, reverse=True):          # '김민수' 를 '김민' 보다 먼저
        text = text.replace(name, mask_name(name))
    for mark, number in saved.items():
        text = text.replace(mark, number)
    return text


def tail(path: Path, lines: int = TAIL_LINES) -> str:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\n".join(raw.splitlines()[-lines:])


def compose(names: Iterable[str] = (), version: str = "", lines: int = TAIL_LINES, extra: Iterable[str] = (),
            keep: Iterable[str] = ()) -> str:
    """가린 사본의 글 — 기록이 없으면 빈 글. extra 는 머리에 더할 줄(로그 보내기의 업무 · 오류). 머리 줄도 가린다(오류 글에 이름이 섞일 수 있다)."""
    body = tail(settings.log_path(), lines)
    if not body.strip():
        return ""
    head = [
        "COSS 업무데스크 공유용 기록 — 주민번호 · 계좌 · 학번 · 전화 · 메일 · 이름을 가렸습니다.",
        f"만든 때 {time.strftime('%Y-%m-%d %H:%M')}" + (f" · 앱 {version}" if version else "") + f" · 최근 {lines}줄",
        *[str(line) for line in extra if str(line).strip()],
        "─" * 40,
    ]
    return mask_text("\n".join(head) + "\n" + body, names, keep) + "\n"


def build(names: Iterable[str] = (), version: str = "", lines: int = TAIL_LINES) -> tuple[str, Path]:
    """가린 사본을 _공유용로그.txt 로 쓰고 (글, 경로) 를 돌려준다. 기록이 없으면 글이 비어 있다."""
    path = settings.data_dir() / "_공유용로그.txt"
    text = compose(names, version, lines)
    if text:
        path.write_text(text, encoding="utf-8")
    return text, path
