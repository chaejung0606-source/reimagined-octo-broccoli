"""회의록 표를 '글자처럼 취급' 하지 않게 — 담당자 2026-12-16 "회의록 생성할 때 표는 글자처럼 취급하지말아주세요. 글자취급하면 표가
길어질때 잘립니다" (그림: 표/셀 속성 기본 탭 — 글자처럼 취급 끔 · 본문과의 배치 자리차지 · 가로 단 왼쪽 0 · 세로 문단 위 0 ·
쪽 영역 안으로 제한 켬 · 서로 겹침 허용 끔).

글자처럼 취급한 표는 한 줄에 놓인 글자 하나라 쪽을 넘어갈 수 없어, 회의 내용이 길면 표가 쪽 아래에서 잘렸다. 표를 문단에 붙은
개체로 두면 표의 '쪽 경계에서: 셀 단위로 나눔'(hwpx.py 가 이미 pageBreak="CELL")대로 다음 쪽으로 이어진다.

hwpx.py 는 글자 하나 바꾸지 않는 파일이라(CLAUDE.md 13절) 영수증 붙이기(receipt.py)처럼 **만든 .hwpx 를 뒤에서 고친다** — 표의
<hp:pos> 에서 treatAsChar 만 "0" 으로. 나머지(자리차지 TOP_AND_BOTTOM · 단 · 문단 기준 0 · flowWithText="1" · allowOverlap="0")는
hwpx.py 가 쓴 값이 담당자 그림과 같아 그대로 둔다. 표 칸 안의 그림(영수증)은 글자처럼 취급 그대로다(칸 안에서 한 줄에 놓이게).
"""
from __future__ import annotations

import os
import re
import tempfile
import zipfile
from pathlib import Path

SECTION = re.compile(r"Contents/section\d+\.xml$")
TBL_OPEN = re.compile(r"<hp:tbl\b[^>]*>")
POS_TAG = re.compile(r"<hp:pos\b[^>]*>")
INLINE = re.compile(r'\btreatAsChar="1"')


def unanchor(section: str) -> tuple[str, int]:
    """섹션 XML 의 표마다 자기 <hp:pos> 의 treatAsChar="1" 을 "0" 으로. 돌려주는 값은 (고친 XML, 고친 표 수).

    표의 <hp:pos> 는 <hp:tbl> 여는 태그 바로 뒤(<hp:sz> 다음), 첫 줄 <hp:tr> 앞에 있다 — 칸 안 그림의 <hp:pos> 는 건드리지 않게
    그 사이에서만 찾는다."""
    out: list[str] = []
    done = 0
    at = 0
    for opened in TBL_OPEN.finditer(section):
        start = opened.end()
        row = section.find("<hp:tr", start)
        stop = row if row >= 0 else len(section)
        pos = POS_TAG.search(section, start, stop)
        if not pos or not INLINE.search(pos.group(0)):
            continue
        out.append(section[at:pos.start()])
        out.append(INLINE.sub('treatAsChar="0"', pos.group(0), count=1))
        at = pos.end()
        done += 1
    out.append(section[at:])
    return "".join(out), done


def rewrite(hwpx_path: str | Path, changed: dict[str, bytes], extra: list[tuple[str, bytes]] = ()) -> None:
    """.hwpx 안의 파일을 바꿔 쓴다(임시 파일에 쓰고 다 되면 바꿔치기 — 실패하면 원래 파일 그대로).
    mimetype 은 첫 항목 · 무압축(hwpx.py 와 같이), extra 는 무압축으로 뒤에 더한다(JPEG · PNG 는 더 줄지 않는다)."""
    hwpx_path = str(hwpx_path)
    with zipfile.ZipFile(hwpx_path) as z:
        entries = [(info, z.read(info.filename)) for info in z.infolist()]
    folder = os.path.dirname(os.path.abspath(hwpx_path))
    fd, tmp = tempfile.mkstemp(prefix=".회의록_", suffix=".hwpx", dir=folder)
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for info, data in entries:
                data = changed.get(info.filename, data)
                if info.filename == "mimetype":
                    z.writestr(zipfile.ZipInfo("mimetype"), data, compress_type=zipfile.ZIP_STORED)
                else:
                    z.writestr(info.filename, data)
            for name, data in extra:
                z.writestr(name, data, compress_type=zipfile.ZIP_STORED)
        os.replace(tmp, hwpx_path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def float_tables(hwpx_path: str | Path) -> int:
    """만든 회의록(.hwpx)의 표를 글자처럼 취급하지 않게 고친다. 돌려주는 값은 고친 표 수(이미 그렇거나 표가 없으면 0 — 파일 그대로)."""
    with zipfile.ZipFile(str(hwpx_path)) as z:
        sections = {name: z.read(name) for name in z.namelist() if SECTION.match(name)}
    changed: dict[str, bytes] = {}
    total = 0
    for name, data in sections.items():
        text, done = unanchor(data.decode("utf-8"))
        if done:
            changed[name] = text.encode("utf-8")
            total += done
    if changed:
        rewrite(hwpx_path, changed)
    return total
