"""출장증빙 직접 만들기 — 서식(쪽 머리 줄 · 묶음 줄 · 증빙 칸)만 쓰고, 증빙 파일과 글자(일자 · 금액 · 구간 …)는 사람이 직접 넣는다. Qt 없음.

담당자 2026-12-18 "출장증빙 만드는거 그냥 서식만 사용하고 싶고 증빙이랑 금액 글자는 내 맘대로 입력하고 싶은데 수동으로 출장증빙을 만들수 있는 루트도".
자동 길(폴더 → 출장신청서 → 증빙 읽기, model.py)과 따로 선다 — 여기서는 앱이 아무것도 짐작하거나 셈하지 않는다. 넣은 글자가 그대로 쪽에 찍힌다.

- 짜임: 초안(Draft) = 출장자 · 기간 · 저장 폴더(파일 이름 '<이름> 출장증빙_yy.mm.dd(-dd).pdf' — model.output_path) + 쪽(Sheet)들.
  쪽 = 머리 줄 칸(첫 칸 제목, 나머지 오른쪽 칩) · 아래 글(메모 줄) · 묶음(Group)들. 묶음 = 묶음 줄 칸(비면 줄을 그리지 않음) · 증빙(Item)들.
  증빙 = 파일 하나 + 칸 위 글(비면 없음). 자동 길에서 가져온 영수증 한 장 줄은 part · pieces 를 그대로 지녀 그 영수증만 오려 그린다.
- 그리기는 자동 길과 같은 render.py — to_pages 가 model.Page · Block 으로 바꿔 넘긴다(같은 서식 · 같은 '증빙이 잘 보이게' 쪽 나눔 · 세로/가로).
  누를 자리(ref)는 ('manual', 쪽[, 묶음[, 증빙]]) — 미리 보기에서 누르면 그 자리를 고친다.
- 서식(FORMS): 체류 · 교통비(대중교통) · 자차-하이패스 · 자차-이동경로 · 숙박 · 기타 · 빈 쪽. 서식은 머리 줄 제목과 칸 수 · 안내 글(예시)만 정한다 —
  예시는 입력 칸의 흐린 안내로만 보이고 쪽에는 사람이 적은 글만 찍힌다.
- 초안은 사용자 폴더 `_출장증빙직접.json` 에 저절로 남는다(F5 로 앱을 다시 켜도 이어서). 이름 · 금액 · 파일 경로가 있어 저장소 · 배포에 넣지 않는다.
"""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from .. import settings
from .model import Block, Page

DRAFT_NAME = "_출장증빙직접.json"
REF = "manual"

STAY, PUBLIC, TOLL, ROUTE, LODGING, OTHER, BLANK = "stay", "public", "toll", "route", "lodging", "other", "blank"


@dataclass(frozen=True)
class Form:
    key: str
    name: str                         # 서식 이름(쪽 추가 메뉴)
    title: str                        # 머리 줄 제목(첫 칸) — 쪽을 만들 때 넣어 둔다(고칠 수 있다)
    head_hints: tuple = ()            # 머리 줄 오른쪽 칸의 안내(예시) — 칸 수도 이것
    bar_hints: tuple = ()             # 묶음 줄 칸의 안내 — 비면 묶음 줄 없이
    caption_hint: str = ""            # 증빙 칸 위 글의 안내
    note_hint: str = ""               # 머리 줄 아래 글의 안내


# 담당자 출장증빙 양식(28절 '쪽 모양')의 머리 줄 · 묶음 줄 · 칸 글 모양 그대로 — 예시는 흐린 안내로만
FORMS = (
    Form(STAY, "체류 증빙", "* 체류 증빙", ("",),
         ("출장지 줄 — 예: 삼척 출장 증빙", "일자 — 예: 2026년 10월 20일 화요일"),
         "칸 위 글 — 예: 2026년 10월 20일 화요일 (비워도 됩니다)"),
    Form(PUBLIC, "교통비 증빙 (대중교통)", "* 교통비 증빙 (대중교통)", ("예: 실비 합계 45,000원",),
         ("예: 2026년 10월 20일 화요일", "예: 증빙 2건", "예: 일자 합계 45,000원"),
         "칸 위 글 — 예: 열차 · 춘천 → 서울 · 8,000원"),
    Form(TOLL, "교통비 증빙 (자차-하이패스)", "* 교통비 증빙 (자차-하이패스)", ("예: 8,200원",),
         ("예: 2026년 10월 20일 화요일", "예: 하이패스 8,200원"),
         "칸 위 글 — 비워도 됩니다"),
    Form(ROUTE, "교통비 증빙 (자차-이동경로)", "* 교통비 증빙 (자차-이동경로)", ("예: 연료 휘발유",),
         ("예: 2026년 10월 20일 화요일", "예: 출발지→도착지 82km", "예: 도착지→출발지 82km", "예: 총 이동경로 164km"),
         "칸 위 글 — 예: 출발지→도착지 82km (지도가 하나면 비워도 됩니다)"),
    Form(LODGING, "숙박비 증빙", "* 숙박비 증빙", ("예: 숙박기간 10월 20일 ~ 10월 21일(1박)", "예: 지원금액 70,000원"),
         (), "칸 위 글 — 비워도 됩니다",
         "예: 결제 85,000원 — 숙박비 상한(그 밖의 지역 1박 70,000원)을 넘어 상한금액으로 지원"),
    Form(OTHER, "기타 증빙", "* 기타 증빙", ("예: 2건",), (), "칸 위 글 — 예: 참가확인서"),
    Form(BLANK, "빈 쪽 (제목도 직접)", "", ("", ""), ("", ""), "칸 위 글", ""),
)
FORM_OF = {f.key: f for f in FORMS}


def form(key: str) -> Form:
    return FORM_OF.get(key, FORM_OF[BLANK])


@dataclass
class Item:
    path: str
    caption: str = ""
    part: int | None = None           # 파일의 몇 번째 영수증만(자동 길에서 가져온 줄) — 없으면 파일 전체
    pieces: int = 0


@dataclass
class Group:
    bar: list[str] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)


@dataclass
class Sheet:
    form: str = BLANK
    head: list[str] = field(default_factory=lambda: ["", ""])
    notes: list[str] = field(default_factory=list)
    groups: list[Group] = field(default_factory=list)


@dataclass
class Draft:
    name: str = ""
    start: date | None = None
    end: date | None = None
    folder: str = ""
    sheets: list[Sheet] = field(default_factory=list)

    def files(self) -> list[Path]:
        return [Path(it.path) for s in self.sheets for g in s.groups for it in g.items]

    def missing(self) -> list[Path]:
        return [p for p in self.files() if not p.is_file()]


def new_group(key: str) -> Group:
    return Group([""] * len(form(key).bar_hints))


def new_sheet(key: str) -> Sheet:
    """서식 하나로 빈 쪽 — 머리 줄 제목과 칸 수, 묶음 하나(묶음 줄 칸 수)."""
    f = form(key)
    return Sheet(f.key, [f.title, *([""] * len(f.head_hints))], [], [new_group(key)])


def _cells(cells: list[str]) -> list[str]:
    """그릴 칸 — 첫 칸(제목)은 비어도 자리를 지키고, 오른쪽 칸은 빈 것을 뺀다(빈 칩을 그리지 않게). 모두 비면 [](줄을 그리지 않음)."""
    out = [str(c).strip() for c in cells]
    if not any(out):
        return []
    return [out[0], *(c for c in out[1:] if c)]


def sheet_title(sheet: Sheet) -> str:
    title = (sheet.head[0] if sheet.head else "").strip()
    title = title[2:] if title.startswith("* ") else title
    return title or form(sheet.form).name


def to_pages(draft: Draft) -> list[Page]:
    """초안 → render.py 가 그리는 쪽 짜임. 넣은 글자 그대로 — 앱이 셈하거나 고치지 않는다.
    묶음이 없는 쪽도 머리 줄만이라도 그린다(빈 묶음 하나 — render._plan 은 묶음이 없는 쪽을 건너뛴다)."""
    pages = []
    for s, sheet in enumerate(draft.sheets):
        blocks = []
        for g, group in enumerate(sheet.groups):
            items = group.items
            blocks.append(Block([Path(it.path) for it in items], [it.caption.strip() for it in items], title=_cells(group.bar),
                                parts=[it.part for it in items], pieces=[it.pieces for it in items],
                                refs=[(REF, s, g, i) for i in range(len(items))], title_ref=(REF, s, g)))
        head = _cells(sheet.head) or [""]
        pages.append(Page(head, blocks or [Block([])], [n.strip() for n in sheet.notes if n.strip()], head_ref=(REF, s)))
    return pages


def form_of(title: str) -> str:
    """자동 길에서 가져온 쪽의 서식(안내 글을 고르려고) — 머리 줄 제목으로."""
    for key, word in ((ROUTE, "이동경로"), (TOLL, "하이패스"), (PUBLIC, "대중교통"), (STAY, "체류"), (LODGING, "숙박"), (OTHER, "기타")):
        if word in title:
            return key
    return BLANK


def from_pages(pages: list[Page]) -> list[Sheet]:
    """자동 길이 짠 쪽들을 직접 고칠 쪽으로 — 머리 줄 · 묶음 줄 · 칸 위 글을 글자로 옮기고, 영수증 한 장 줄은 그 영수증만 그리게 둔다."""
    sheets = []
    for page in pages:
        groups = []
        for block in page.blocks:
            items = [Item(str(path), block.captions[i] if i < len(block.captions) else "",
                          block.parts[i] if i < len(block.parts) else None, block.pieces[i] if i < len(block.pieces) else 0)
                     for i, path in enumerate(block.images)]
            groups.append(Group(list(block.title), items))
        head = list(page.head) or [""]
        sheets.append(Sheet(form_of(head[0]), head, list(page.notes), groups))
    return sheets


def duplicate(obj):
    return copy.deepcopy(obj)


# ── 초안 저장 ──────────────────────────────────────────────────────────
def draft_path() -> Path:
    return settings.data_dir() / DRAFT_NAME


def _day(text) -> date | None:
    try:
        return date.fromisoformat(str(text)) if text else None
    except ValueError:
        return None


def to_dict(draft: Draft) -> dict:
    return {
        "v": 1, "name": draft.name, "folder": draft.folder,
        "start": draft.start.isoformat() if draft.start else "", "end": draft.end.isoformat() if draft.end else "",
        "sheets": [{"form": s.form, "head": list(s.head), "notes": list(s.notes),
                    "groups": [{"bar": list(g.bar),
                                "items": [{"path": it.path, "caption": it.caption, "part": it.part, "pieces": it.pieces} for it in g.items]}
                               for g in s.groups]}
                   for s in draft.sheets],
    }


def _texts(value) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else []


def from_dict(data: dict) -> Draft:
    draft = Draft(str(data.get("name", "")), _day(data.get("start")), _day(data.get("end")), str(data.get("folder", "")))
    for s in data.get("sheets") or []:
        if not isinstance(s, dict):
            continue
        groups = []
        for g in s.get("groups") or []:
            if not isinstance(g, dict):
                continue
            items = []
            for it in g.get("items") or []:
                if isinstance(it, dict) and it.get("path"):
                    part = it.get("part")
                    pieces = it.get("pieces")
                    items.append(Item(str(it["path"]), str(it.get("caption", "")), part if isinstance(part, int) else None,
                                      pieces if isinstance(pieces, int) else 0))
            groups.append(Group(_texts(g.get("bar")), items))
        draft.sheets.append(Sheet(str(s.get("form", BLANK)), _texts(s.get("head")) or [""], _texts(s.get("notes")), groups))
    return draft


def load() -> Draft:
    """남겨 둔 초안 — 없으면 빈 초안. 읽지 못하면 그 파일을 옆에 남기고(.읽지못함) 빈 초안(다음 저장이 덮어쓰기 전에)."""
    path = draft_path()
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return Draft()
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError
        return from_dict(data)
    except (ValueError, TypeError, AttributeError):
        keep = path.with_name(path.name + ".읽지못함")
        try:
            if not keep.exists():
                keep.write_bytes(path.read_bytes())
        except OSError:
            pass
        return Draft()


def save(draft: Draft) -> None:
    path = draft_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(to_dict(draft), ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass
