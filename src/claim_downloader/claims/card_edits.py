"""카드청구 — 미리 보기에서 사람이 고친 값(담당자 2026-12-14 "미리보기에서 틀린내용이 있으면 수정할 수 있게 해주세요").

폴더에서 잘못 읽은 금액(같은 날 실제: 결제 건 셋이 모두 30,000원으로 읽혀 그날의 결제 건을 앱이 못 골랐다) · 사용일 · 청구구분 ·
회의록등록 칸(시각 · 장소 · 목적 · 내용 · 참석자)을 고치면 결제 건 폴더마다 사용자 폴더 `_카드고친값.json` 에 남긴다. 폴더를 다시 읽을 때
card.read_item 이 맨 끝에 apply 로 덮어쓴다 — 고친 값이 폴더 · 영수증 · 회의록 · AI 보다 먼저다. [고친 값 지우기] 로 폴더에서 읽은 대로 돌아간다.
참석자 이름 · 가맹점이 들어 있어 저장소 · 배포에 넣지 않는다(.gitignore · NEVER_PACK · CI). Qt 없음.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import tempfile

from .. import settings

FILE_NAME = "_카드고친값.json"
SOURCE = "edit"                         # card.SOURCE_TEXT 의 열쇠 — '미리 보기에서 고침'
FROM_TEXT = "미리 보기에서 고침"
LIMIT = 600                             # 남길 결제 건 수 — 넘으면 오래된 것부터
TEXT_KEYS = ("merchant", "start", "end", "place", "agenda")
NUMBER_RE = re.compile(r"^\(?\s*([0-9]{6,13})\s*\)?$")
TIME_RE = re.compile(r"^\s*(\d{1,2})\s*[:시.]\s*(\d{2})?\s*분?\s*$")


def path():
    return settings.data_dir() / FILE_NAME


def key(folder: str) -> str:
    return os.path.normcase(os.path.normpath(str(folder or "")))


def _load_all() -> dict:
    try:
        data = json.loads(path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_all(data: dict) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    if len(data) > LIMIT:
        keep = sorted(data.items(), key=lambda kv: str((kv[1] or {}).get("at", "")))[-LIMIT:]
        data = dict(keep)
    fd, tmp = tempfile.mkstemp(dir=str(target.parent), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, target)


def load(folder: str) -> dict:
    found = _load_all().get(key(folder))
    return dict(found) if isinstance(found, dict) else {}


def save(folder: str, values: dict) -> dict:
    """고친 값을 남긴다 — 빈 값 · None 은 '고치지 않음'. 남긴 값(정리한 것)을 돌려준다."""
    clean = normalize(values)
    data = _load_all()
    if clean:
        clean["at"] = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
        data[key(folder)] = clean
    else:
        data.pop(key(folder), None)
    _save_all(data)
    return clean


def forget(folder: str) -> bool:
    data = _load_all()
    if data.pop(key(folder), None) is None:
        return False
    _save_all(data)
    return True


# ── 값 정리 ─────────────────────────────────────────────────────────────
def parse_day(text) -> dt.date | None:
    """'2026-11-11' · '20261111' · '2026.11.11' · '26.11.11' · '11-11'(올해)."""
    raw = str(text or "").strip()
    if not raw:
        return None
    digits = re.findall(r"\d+", raw)
    try:
        if len(digits) == 1 and len(digits[0]) == 8:
            return dt.date(int(digits[0][:4]), int(digits[0][4:6]), int(digits[0][6:]))
        if len(digits) == 1 and len(digits[0]) == 6:
            return dt.date(2000 + int(digits[0][:2]), int(digits[0][2:4]), int(digits[0][4:]))
        if len(digits) >= 3:
            year = int(digits[0])
            return dt.date(year + 2000 if year < 100 else year, int(digits[1]), int(digits[2]))
        if len(digits) == 2:
            return dt.date(dt.date.today().year, int(digits[0]), int(digits[1]))
    except ValueError:
        return None
    return None


def parse_time(text) -> str:
    """'17:30' · '17시 30분' · '1730' · '9' → 'HH:MM'. 못 읽으면 빈 글."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    if re.fullmatch(r"\d{3,4}", raw):
        raw = raw[:-2] + ":" + raw[-2:]
    m = TIME_RE.match(raw)
    if not m:
        return ""
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    if hour > 23 or minute > 59:
        return ""
    return f"{hour:02d}:{minute:02d}"


def parse_amount(text) -> int | None:
    digits = re.sub(r"[^\d]", "", str(text or ""))
    return int(digits) if digits else None


def parse_people(text) -> list[list[str]]:
    """참석자 칸 — 한 줄에 한 사람: '이름 · 소속 · 학번' (· , 탭 | / 로 나눔, 차례는 이름이 먼저 · 숫자만 든 칸은 번호)."""
    out = []
    for line in str(text or "").splitlines():
        parts = [p.strip() for p in re.split(r"\s*[·,\t|/]\s*", line) if p.strip()]
        if not parts:
            continue
        number = next((NUMBER_RE.match(p).group(1) for p in parts if NUMBER_RE.match(p)), "")
        words = [p for p in parts if not NUMBER_RE.match(p)]
        if not words:
            continue
        out.append([words[0], " ".join(words[1:]), number])
    return out


def people_text(people) -> str:
    return "\n".join(" · ".join(x for x in (name, org, no) if x) for name, org, no in people)


def normalize(values: dict) -> dict:
    out: dict = {}
    amount = values.get("amount")
    amount = parse_amount(amount) if not isinstance(amount, int) else amount
    if amount:
        out["amount"] = amount
    used = values.get("used")
    day = used if isinstance(used, dt.date) else parse_day(used)
    if day:
        out["used"] = day.isoformat()
    div = re.sub(r"\D", "", str(values.get("req_div") or ""))
    if div:
        out["req_div"] = div
    if values.get("snack") in (True, False):
        out["snack"] = bool(values["snack"])
    for k in TEXT_KEYS:
        text = str(values.get(k) or "").strip()
        if k in ("start", "end"):
            text = parse_time(text)
        if text:
            out[k] = text
    content = str(values.get("content") or "").strip()
    if content:
        out["content"] = content
    people = values.get("attendees")
    if isinstance(people, str):
        people = parse_people(people)
    if people:
        out["attendees"] = [[str(a or ""), str(b or ""), str(c or "")] for a, b, c in people]
    return out


# ── 읽은 결제 건에 덮어쓰기 ───────────────────────────────────────────────
_NOTES = {
    "amount": ("금액", "영수증 금액이 여럿", "글자를 못 읽는 영수증"),
    "used": ("사용일",),
    "req_div": ("회의록이 있는데 청구종류", "회의비인데 회의록이 없음", "회의록과 물품 표가 함께"),
    "snack": ("다과비로 봄",),
}


def apply(item, edits: dict | None = None) -> list[str]:
    """card.read_item 이 맨 끝에 부른다 — 고친 값을 결제 건에 덮어쓰고, 고친 칸 이름을 돌려준다(없으면 빈 목록)."""
    from . import card                          # 맞물려 읽기 — card 가 이 모듈을 부른다
    edits = load(item.folder) if edits is None else edits
    if not edits:
        return []
    done = []
    if edits.get("amount"):
        item.amount, item.amount_from = int(edits["amount"]), FROM_TEXT
        done.append("금액")
    if edits.get("used"):
        day = parse_day(edits["used"])
        if day:
            item.used = day
            done.append("사용일")
    if edits.get("req_div"):
        item.req_div, item.req_div_from = str(edits["req_div"]), FROM_TEXT
        done.append("청구구분")
    if edits.get("merchant"):
        item.merchant = str(edits["merchant"])
        done.append("가맹점")
    meeting_keys = [k for k in ("start", "end", "place", "agenda", "content", "attendees") if edits.get(k)]
    if meeting_keys:
        m = item.meeting or card.Minutes()
        item.meeting = m
        for k in ("start", "end", "place", "agenda"):
            if edits.get(k):
                setattr(m, k, str(edits[k]))
                m.sources[k] = SOURCE
        if edits.get("end"):
            m.end_guessed = False
        if edits.get("content"):
            m.content = [p.strip() for p in str(edits["content"]).splitlines() if p.strip()]
            m.sources["content"] = SOURCE
        if edits.get("attendees"):
            m.attendees, m.numbers, m.number_from, m.side_numbers = [], {}, {}, set()
            for name, org, no in edits["attendees"]:
                if not name:
                    continue
                m.attendees.append((org, name))
                if no:
                    m.numbers[card._squash(name)] = no
                    m.number_from[card._squash(name)] = FROM_TEXT
            m.sources["attendees"] = SOURCE
        if item.used and not m.used:
            m.used = item.used
        card.fill_end(m)
        done += [card.MEETING_LABELS[k] for k in meeting_keys]
        if edits.get("place"):
            item.meeting_region, item.meeting_region_from = card.meeting_region(m.place, "")
    if "snack" in edits:
        item.snack, item.snack_from = bool(edits["snack"]), FROM_TEXT
        done.append("다과비" if item.snack else "식비")
    # 고친 칸에 대한 '확인할 것' 은 걷는다 — 사람이 보고 고친 값이다
    drop = [w for field_, words in _NOTES.items() if field_ in edits for w in words]
    if meeting_keys:
        drop.append("AI 가 회의록에서 읽은 칸")
    keep = [n for n in item.notes if not any(str(n).startswith(w) or w in str(n)[:24] for w in drop)]
    if meeting_keys and item.req_div == "17" and card.ai_keys(item.meeting):
        keep.append("AI 가 회의록에서 읽은 칸: " + " · ".join(card.MEETING_LABELS[k] for k in card.ai_keys(item.meeting))
                    + " — 회의록등록 창에서 맞는지 확인")
    item.notes = list(dict.fromkeys(keep))
    item.read_log.append("미리 보기에서 고친 값: " + " · ".join(done))
    return done
