"""회의록 외부참석자 — 회의록마다 외부참석자가 1명 이상(담당자 2026-12-14).

담당자: "회의록 생성할 때 이제 외부참석자가 필수입니다" · "최소1명이상" · "외부인력 풀을 가지고 회의록 마다 외부참석자 1명을 넣어주세요" ·
"구글시트에 외부참석자 시트를 만들어서 정리해주세요" · "이름, 소속만 알면 됩니다".

명단(풀)은 담당자 구글 시트의 '외부참석자' 탭(이름 · 소속)이다 — 담당자가 적고 앱은 읽기만 한다(parking_sheet.read_externals).
읽은 명단은 사용자 폴더 `_외부참석자.json` 에 사본으로 두어 시트를 못 읽는 날에도 쓴다(이름이 들어 저장소 · 배포에서 뺀다).

AI 가 회의 자료로 만든 dict(schema.py)를 문서로 쓰기 전에 apply() 가:
  ① 참석자 가운데 명단에 있는 이름(그 이름이 명단에 한 사람뿐)의 소속이 비었거나 '강원대학교'(AI 가 소속을 모를 때 넣는 값)면 명단의 소속으로 고친다
     — 서명부에 이름만 적힌 외부 손님이 학교 사람으로 들어가지 않게.
  ② 담당자가 [작업 시작] 전에 회의 폴더마다 정한 외부참석자(chosen — 화면의 '외부참석자 지정' 창, ui/external_pick.py)를 참석자에 넣는다.
     자료에 이름만(학교 소속으로) 있던 사람이면 줄을 더하지 않고 소속만 고친다. 정하지 않았고 자료에도 외부참석자(소속이 학교 밖 —
     orgs.is_internal_org)가 없으면 외부참석자 없이 쓰고 화면에 ⚠ 로 남긴다. 회의록은 여러 폴더를 멈추지 않고 이어 만든다(담당자 같은 날
     "회의록을 만들기 전에 폴더별로 외부참석자를 먼저 지정하고 … 여러개의 폴더의 외부참석자를 지정하고 연속으로 회의록 제작").
     **앱이 명단에서 스스로(차례로) 넣지 않는다**(2026-12-14 같은 날 바꿈) — 처음 판은 명단 위에서부터 차례로 넣었는데, 담당자가 지난 회의 478건의
     외부참석자 106명 명단을 보내 와, 그대로 두면 회의에 오지 않은 사람이 회의비 증빙(국고 지출결의서 · ERP 회의록등록)에 참석자로 남을 수 있었다.
     명단은 실제로 온 사람의 이름 · 소속을 바르게 적는 데 쓴다. 되돌리지 않는다.
문서의 보완요청 칸(supplement)에는 적지 않는다 — 정한 사람 · 없음은 앱 화면(② 표의 '외부참석자' 칸)에만 알린다. 기록에는 이름을 남기지 않는다.
정한 사람은 회의록 참석자 표에 다른 참석자처럼 들어가므로, 카드청구가 이 회의록을 읽으면(card.minutes_table) 그 사람이 ERP 회의록등록 창의
외부참석자로 들어간다(participants.classify — 소속이 학교 밖).

hwpx.py · RULES_DEFAULT · 프롬프트는 그대로다(13절) — 문서에 넘기기 전의 dict 만 고친다. 청구서 쪽 모듈은 읽지 않는다(소속 판정은 orgs.py).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field

from .. import settings
from ..orgs import is_internal_org
from .logbook import log
from .schema import DEFAULT_ORG

_LOCK = threading.Lock()


@dataclass(frozen=True)
class Person:
    name: str
    org: str = ""

    def label(self) -> str:
        return f"{self.name}({self.org})" if self.org else self.name

    @property
    def key(self) -> str:
        return _squash(self.name) + "|" + _squash(self.org)


def _squash(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def people_of(rows) -> list[Person]:
    """시트 줄([이름, 소속] · {name, org}) → 사람들. 빈 이름 · 머리글 줄 · 같은 사람(이름 · 소속이 같음)은 뺀다."""
    out: list[Person] = []
    seen: set[str] = set()
    for row in rows or []:
        if isinstance(row, dict):
            name, org = row.get("name") or row.get("이름"), row.get("org") or row.get("소속")
        else:
            name, org = (list(row) + ["", ""])[:2]
        person = Person(str(name or "").strip(), str(org or "").strip())
        if not person.name or _squash(person.name) in ("이름", "성명") or person.key in seen:
            continue
        seen.add(person.key)
        out.append(person)
    return out


@dataclass
class Pool:
    people: list[Person] = field(default_factory=list)
    read_at: str = ""        # 시트에서 마지막으로 읽은 때('YYYY-MM-DD HH:MM') — 비었으면 아직 못 읽음
    gid: str = ""            # 시트의 '외부참석자' 탭 번호([명단 열기])


def load() -> Pool:
    try:
        data = json.loads(settings.external_people_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Pool()
    if not isinstance(data, dict):
        return Pool()
    return Pool(people_of(data.get("people") or []), str(data.get("read_at") or ""), str(data.get("gid") or ""))


def save(pool: Pool) -> None:
    target = settings.external_people_path()
    temp = target.with_name(target.name + ".tmp")
    data = {"people": [[p.name, p.org] for p in pool.people], "read_at": pool.read_at, "gid": pool.gid}
    with _LOCK:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        temp.replace(target)


def remember(rows, gid: str = "") -> Pool:
    """시트에서 읽은 명단을 사본으로."""
    pool = load()
    pool.people = people_of(rows)
    pool.read_at = time.strftime("%Y-%m-%d %H:%M")
    pool.gid = gid or pool.gid
    save(pool)
    return pool


def _attendees(data: dict) -> list[dict]:
    """dict 의 참석자 → [{"org", "name"}] (schema._norm_att 와 같은 열쇠 — 문서는 이 꼴을 그대로 읽는다)."""
    raw = data.get("attendees") or []
    if not isinstance(raw, list):
        raw = [raw]
    out = []
    for a in raw:
        if isinstance(a, dict):
            org = str(a.get("org") or a.get("소속") or "").strip()
            name = str(a.get("name") or a.get("이름") or "").strip()
        else:
            org, name = "", str(a or "").strip()
        out.append({"org": org, "name": name})
    return out


def _count(data: dict) -> int:
    try:
        return int(re.sub(r"[^0-9]", "", str(data.get("attendeeCount") or "")) or 0)
    except ValueError:
        return 0


def is_outside(person: Person) -> bool:
    """외부참석자로 넣을 수 있는 사람 — 이름이 있고 소속이 학교 밖(소속이 비면 학교 안으로 본다 — orgs.is_internal_org)."""
    return bool(person.name.strip()) and not is_internal_org(person.org)


def folder_key(meeting_dir) -> str:
    """회의 폴더 → chosen 의 열쇠(화면과 작업 스레드가 같은 폴더를 같은 글로)."""
    return os.path.normcase(os.path.abspath(str(meeting_dir))) if meeting_dir else ""


class Picker:
    """회의 폴더마다 담당자가 정한 외부참석자를 넣는다 — process.process_meeting 이 문서를 쓰기 전에 부른다.

    chosen: {folder_key(회의 폴더): [Person, …]} — 빈 목록이면 '지정 안 함(회의 자료대로)'. 앱이 스스로 사람을 더하지는 않는다 —
    실제로 참석했는지는 앱이 모른다.
    """

    def __init__(self, pool: Pool | None = None, chosen: dict | None = None):
        self.pool = pool if pool is not None else load()
        self.chosen = {folder_key(k): list(v or []) for k, v in (chosen or {}).items()}

    def apply(self, data: dict, meeting_dir="") -> str:
        """data 의 참석자를 고치고(명단의 소속 · 정한 사람) 앱 화면(표의 '외부참석자' 칸)에 보일 한 줄을 돌려준다."""
        if not isinstance(data, dict):
            return ""
        rows = _attendees(data)
        by_name: dict[str, list[Person]] = {}
        for person in self.pool.people:
            by_name.setdefault(_squash(person.name), []).append(person)
        fixed = 0
        for row in rows:
            same = by_name.get(_squash(row["name"]), [])
            if row["name"] and len(same) == 1 and same[0].org and _squash(row["org"]) in ("", _squash(DEFAULT_ORG)):
                row["org"] = same[0].org
                fixed += 1
        named = sum(1 for r in rows if r["name"])
        picked = [p for p in self.chosen.get(folder_key(meeting_dir), []) if is_outside(p)]
        added = 0
        for person in picked:
            same_row = next((r for r in rows if r["name"] and _squash(r["name"]) == _squash(person.name)), None)
            if same_row is None:
                rows.append({"org": person.org, "name": person.name})
                added += 1
            elif is_internal_org(same_row["org"]):      # 자료에 이름만(학교 소속으로) 있던 사람 — 줄을 더하지 않고 소속만
                same_row["org"] = person.org
        data["attendees"] = rows
        outside = [r for r in rows if r["name"] and not is_internal_org(r["org"])]
        if picked:
            log("외부참석자: 정해 둔 %d명을 넣음(새 줄 %d)%s" % (len(picked), added, f" · 명단의 소속으로 고친 {fixed}명" if fixed else ""))
            count = _count(data)
            over = named + added - count if count else 0
            extra = (f" · 공문 참석 인원 {count}명보다 {'한 줄' if over == 1 else f'{over}줄'} 많음" if added and over > 0 else "")
            return ", ".join(p.label() for p in picked) + " — 지정" + extra
        if outside:
            log("외부참석자: 회의 자료에 %d명%s" % (len(outside), f"(명단의 소속으로 고친 {fixed}명 포함)" if fixed else ""))
            return ", ".join(f"{r['name']}({r['org']})" for r in outside) + " — 회의 자료에서"
        log("⚠ 외부참석자: 회의 자료에 없고 정해 두지도 않아 외부참석자 없이 만듦")
        return "⚠ 없음 — 회의 자료에 없고 지정하지 않았습니다"
