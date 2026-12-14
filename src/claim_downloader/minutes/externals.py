"""회의록 외부참석자 — 회의록마다 외부참석자가 1명 이상(담당자 2026-12-14).

담당자: "회의록 생성할 때 이제 외부참석자가 필수입니다" · "최소1명이상" · "외부인력 풀을 가지고 회의록 마다 외부참석자 1명을 넣어주세요" ·
"구글시트에 외부참석자 시트를 만들어서 정리해주세요" · "이름, 소속만 알면 됩니다".

명단(풀)은 담당자 구글 시트의 '외부참석자' 탭(이름 · 소속)이다 — 담당자가 적고 앱은 읽기만 한다(parking_sheet.read_externals).
읽은 명단은 사용자 폴더 `_외부참석자.json` 에 사본으로 두어 시트를 못 읽는 날에도 쓴다(이름이 들어 저장소 · 배포에서 뺀다).

AI 가 회의 자료로 만든 dict(schema.py)를 문서로 쓰기 전에 apply() 가:
  ① 참석자 가운데 명단에 있는 이름(그 이름이 명단에 한 사람뿐)의 소속이 비었거나 '강원대학교'(AI 가 소속을 모를 때 넣는 값)면 명단의 소속으로 고친다
     — 서명부에 이름만 적힌 외부 손님이 학교 사람으로 들어가지 않게.
  ② 그래도 외부참석자(소속이 학교 밖 — orgs.is_internal_org)가 없으면 명단에서 한 사람을 더한다. 명단 위에서부터 차례로, 지난번에 넣은 사람의
     다음 사람(마지막 사람 뒤는 처음으로) — 한 사람만 모든 회의록에 들어가지 않게. 이미 참석자에 있는 이름은 건너뛴다.
문서의 보완요청 칸(supplement)에는 적지 않는다 — 넣은 사람은 앱 화면(② 표의 '외부참석자' 칸)에만 알린다. 기록에는 이름을 남기지 않는다.
넣은 사람은 회의록 참석자 표에 다른 참석자처럼 들어가므로, 카드청구가 이 회의록을 읽으면(card.minutes_table) 그 사람이 ERP 회의록등록 창의
외부참석자로 들어간다(participants.classify — 소속이 학교 밖).

hwpx.py · RULES_DEFAULT · 프롬프트는 그대로다(13절) — 문서에 넘기기 전의 dict 만 고친다. 청구서 쪽 모듈은 읽지 않는다(소속 판정은 orgs.py).
"""
from __future__ import annotations

import json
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
    last: str = ""           # 마지막으로 넣은 사람(Person.key) — 다음 회의록은 그다음 사람


def load() -> Pool:
    try:
        data = json.loads(settings.external_people_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return Pool()
    if not isinstance(data, dict):
        return Pool()
    return Pool(people_of(data.get("people") or []), str(data.get("read_at") or ""), str(data.get("gid") or ""),
                str(data.get("last") or ""))


def save(pool: Pool) -> None:
    target = settings.external_people_path()
    temp = target.with_name(target.name + ".tmp")
    data = {"people": [[p.name, p.org] for p in pool.people], "read_at": pool.read_at, "gid": pool.gid, "last": pool.last}
    with _LOCK:
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        temp.replace(target)


def remember(rows, gid: str = "") -> Pool:
    """시트에서 읽은 명단을 사본으로 — 마지막으로 넣은 사람(차례)은 그대로 둔다."""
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


class Picker:
    """회의록마다 외부참석자가 1명 이상이 되게 — process.process_meeting 이 문서를 쓰기 전에 부른다. 차례(last)는 넣을 때마다 사본에 남긴다."""

    def __init__(self, pool: Pool | None = None, keep: bool = True):
        self.pool = pool if pool is not None else load()
        self.keep = keep           # 차례를 사용자 폴더에 남길지(테스트는 끈다)

    def _next(self, taken: set[str]) -> Person | None:
        people = self.pool.people
        keys = [p.key for p in people]
        start = keys.index(self.pool.last) + 1 if self.pool.last in keys else 0
        for k in range(len(people)):
            person = people[(start + k) % len(people)]
            if _squash(person.name) not in taken:
                return person
        return None

    def apply(self, data: dict) -> str:
        """data 의 참석자를 고치고(외부참석자 소속 · 1명 더하기) 앱 화면(표의 '외부참석자' 칸)에 보일 한 줄을 돌려준다."""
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
        outside = [r for r in rows if r["name"] and not is_internal_org(r["org"])]
        data["attendees"] = rows
        if outside:
            log("외부참석자: 회의 자료에 %d명%s" % (len(outside), f"(명단의 소속으로 고친 {fixed}명 포함)" if fixed else ""))
            return ", ".join(f"{r['name']}({r['org']})" for r in outside) + " — 회의 자료에서"
        person = self._next({_squash(r["name"]) for r in rows if r["name"]})
        if person is None:
            log("⚠ 외부참석자: 회의 자료에 없고 외부참석자 명단도 비어 있어 넣지 못함")
            return "⚠ 없음 — 명단이 비어 있습니다. 구글 시트 '외부참석자' 탭에 이름 · 소속을 적고 다시 만드세요"
        named = sum(1 for r in rows if r["name"])
        rows.append({"org": person.org, "name": person.name})
        self.pool.last = person.key
        if self.keep:
            try:
                save(self.pool)
            except OSError:
                pass
        order = [p.key for p in self.pool.people].index(person.key) + 1
        count = _count(data)
        log("외부참석자: 회의 자료에 없어 명단(%d명)의 %d번째 사람을 넣음" % (len(self.pool.people), order))
        extra = f" · 공문 참석 인원 {count}명보다 한 줄 많음" if count and named >= count else ""
        return f"{person.label()} — 명단에서{extra}"
