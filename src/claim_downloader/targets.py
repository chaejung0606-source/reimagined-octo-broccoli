"""목록에서 받을 대상 고르기.

대상: 진행구분 '승인' + 문서번호 있음 + 지출예정일 있음, 결의서구분의 반납·자금대체 제외.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# 보관 폴더가 제대로 읽혔다면 대상은 보통 한 자릿수다. 이보다 많은데 건너뛴 건이
# 대상보다 적으면, 보관 폴더를 잘못 가리키고 있을 가능성이 크다.
MANY_TARGETS = 20


@dataclass
class Selection:
    targets: list[dict] = field(default_factory=list)
    skipped: int = 0      # 이미 받은(보관된) 건
    projects: list[str] = field(default_factory=list)        # 읽은 과제(목록의 #PRJ_NO) — 받는 건마다 'project' 에도 적는다
    blocked: list[tuple[str, str]] = field(default_factory=list)   # (과제번호, 까닭) — 과제 폴더가 없거나 목록을 못 띄워 받지 않는 과제
    excluded: int = 0     # 받지 않는 결의서(skiplist.py — 청구서출력이 없어 받을 수 없는 것)라 뺀 건
    purchase_done: int = 0    # 구매요청(계약) — 지난 받기에서 끝까지 받아 다시 열지 않는 구매 건(purchase.load_done)
    # 받지 않는 결의서(반납 · 자금대체 · 청구서출력 없음 · 받지 않기로 고름 · 문서번호나 지출예정일이 없는 승인 결의서) — 받지는 않되
    # 목록에서 빼지 않고 받기 표에 '받지 않음' 으로 보인다(담당자 2026-12-22). 줄마다 'why' 에 까닭(progress.claim_mark)
    unwanted: list[dict] = field(default_factory=list)


def select_targets(rows: list[dict], done: set[str]) -> Selection:
    sel = Selection()
    for r in rows:
        if re.search(r"반납|자금대체", r.get("gubun") or ""):
            continue
        state = (r.get("state") or "").replace(" ", "")
        if state != "승인" or not r.get("docNo") or not r.get("expDt"):
            continue
        if r["docNo"] in done:
            sel.skipped += 1
            continue
        sel.targets.append(r)
    return sel


def volume_warning(sel: Selection) -> str:
    # 구매요청(계약) 서류 줄은 보관 스캔과 상관없다(건마다 폴더의 파일 이름으로 중복을 본다) — 청구서 줄만 센다
    n = sum(1 for t in sel.targets if t.get("kind") != "purchase")
    if n >= MANY_TARGETS and sel.skipped < n:
        return (f"⚠⚠ 받을 건이 {n}건으로 많습니다(이미 보관되어 건너뛴 건 {sel.skipped}건).\n"
                "      저장 폴더가 맞는지 먼저 확인하세요. 처음 쓰는 것이라면 그대로 진행해도 됩니다.")
    return ""
