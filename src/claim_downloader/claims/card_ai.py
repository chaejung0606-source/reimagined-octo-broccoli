"""카드청구 — 앱이 글자로 못 읽는 증빙(영수증 사진 · 학생이 낸 회의록 PDF · 한글 파일에 붙은 영수증 그림)을 AI 로 읽는다.

담당자 2026-11-11: "이전에는 사진으로 한글파일에 첨부된 영수증 읽었는데 왜 못읽는다고 하나요" — 그때 사진을 읽은 것은 회의록 생성(13절)의
AI 였고, 카드청구(card.py)는 그 회의록(.hwpx)의 '금액' 칸 글자만 읽었다. 결제 건 폴더에 영수증 JPG 와 학생이 낸 회의록 PDF 만 있으면
읽을 글자가 없어 '금액을 모름' 으로 막혔다 → 담당자가 'AI 로 읽기' 를 골랐다.

- 어느 결제 건만: 금액을 모르거나 · 회의비(17)인데 회의록에서 시각 · 장소 · 목적 · 내용 · 참석자를 다 못 읽은 것(`needs`). 이미 저장한 건 · 읽을 파일이
  없는 건은 하지 않는다. 폴더 이름의 금액 · 영수증 PDF 글자 · 회의록 생성의 .hwpx 가 먼저다 — AI 는 그것들이 비운 자리만 채운다(card.read_item).
- 무엇으로: 회의록 생성과 같은 Claude Code CLI(이 PC 에 로그인된 구독) — 실행 함수는 minutes/backends/claude_cli 것을 그대로 쓰고 프롬프트만 다르다.
  결제 건 폴더의 파일 이름을 하나하나 적어 넘기고('기타' 폴더는 넣지 않는다 — card._files_under) 그것만 읽게 한다.
- 다시 읽지 않게: 결과를 `_카드AI읽기.json` 에 결제 건 폴더 · 파일 서명(이름 · 크기 · 고친 때) · 파일 목록과 함께 남긴다. 증빙(그림 · PDF ·
  한글 · 워드)을 바꾸거나 더하면 다시 읽는다. 청구서 폴더 · 기간 폴더 이름을 바꿔 경로가 달라져도 결제 건 폴더 이름과 파일이 같으면 그 결과를
  쓰고(`_find`), 엑셀 · 메모처럼 AI 가 읽지 않는 파일이 늘어도 그대로 쓴다(담당자 2026-12-16 "또 회의록에 첨부된 영수증 금액을 읽지 못하네요" ·
  "같은 문제 반복되지 않도록" — 청구서 폴더 이름을 바꾼 뒤 앱을 다시 켜자 14건 중 13건을 처음부터 다시 읽느라 그동안 금액이 비어 보였다).
  그 파일에는 가맹점 · 참석자 이름이 들어 있어 저장소 · 배포 · CI 에서 뺀다(.gitignore · NEVER_PACK · ci.yml).
- 결제 건 폴더에는 아무것도 쓰지 않게: Claude Code 는 임시 폴더에서 돌리고(작업 폴더 = 임시 폴더, 결제 건 폴더는 --add-dir 로 읽기만) 한글 ·
  워드 문서의 본문 글과 안에 붙은 그림(회의록 생성이 '기타' 칸에 붙인 영수증)은 앱이 그 임시 폴더에 꺼내 준다(`unpack_documents`). 전에는 작업
  폴더가 결제 건 폴더라 AI 가 문서를 풀면 그 파일이 증빙 폴더에 남아 파일 서명이 바뀌고(다시 읽기) 첨부에도 섞일 수 있었다.
- 기록에는 이름 · 금액 같은 값을 남기지 않는다 — 몇 건을 읽었는지 · 무엇을 찾았는지(금액 있음 · 회의록 있음)만.

Qt 없음. 부르는 곳: ui/card_ai_worker.py(뒤 스레드) · ui/pages/claim.py(_load_card — lookup 으로 캐시만 읽는다).
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import traceback
import zipfile

from .. import settings
from ..minutes.backends.claude_cli import _run_kwargs, claude_command, find_claude
from ..minutes.errors import BackendError, _extract_json, _failure_reason
from ..minutes.logbook import log
from ..minutes.textfile import _read_text
from . import card as card_mod
from . import idnums
from .schema import parse_amount

TIMEOUT_SEC = 900           # 결제 건 하나 — 영수증 몇 장 · 회의록 하나라 회의록 생성(1,800초)보다 짧게
CACHE_NAME = "_카드AI읽기.json"
CACHE_LIMIT = 400           # 남겨 둘 결제 건 수 — 넘으면 오래된 것부터
# AI 가 볼 수 있는 파일 — 엑셀(물품 표)은 card.read_goods 가 읽는다
MEDIA_SUFFIXES = (".pdf", ".jpg", ".jpeg", ".png", ".heic", ".gif", ".bmp", ".webp", ".tif", ".tiff", ".hwpx", ".hwp", ".docx")
MEETING_KEYS = ("start", "end", "place", "agenda", "content", "attendees")
# 프롬프트 판 — 2: 회의록이 없으면 특강 · 행사 계획(안) · 결과보고 · 서명부로 meeting 을 채운다(담당자 2026-12-14). 그 전 판이 meeting 을 비워 둔
# 결과는 한 번 다시 읽는다(lookup) — 회의 내용이 있는 결과는 그대로 쓴다(다시 읽는 동안 칸이 비어 보이지 않게, 2026-11-12)
# 3: PDF 는 모든 쪽 — 영수증이 회의록 · 공문 · 결과보고 PDF 의 뒤쪽에 그림으로 붙어 있기도 하다(2026-12-14). 그 전 판이 영수증 금액을 못 읽은 결과는
# 금액이 계획(공문 · 물품 표)뿐인 결제 건만 한 번 다시 읽는다(stale — card.read_item 이 정한다)
# 4: 회의록 · 결과보고에 적힌 실제로 쓴 금액(spent — 예산 · 계획 · 지원 한도가 아닌 것)도 받는다(담당자 2026-12-15 "계획안 금액은 무시하고
# 회의록이나 결과보고에 있는 금액을 중심으로"). 그 전 판이 영수증 금액을 못 읽은 결과는 금액을 아직 모르는 결제 건만 한 번 다시 읽는다
# 5: 한글 · 워드 문서의 본문 글 · 안에 붙은 그림을 앱이 꺼내 주고 결제 건 폴더에는 아무것도 만들지 않게(2026-12-16). 그 전 판이 영수증 금액을
# 못 읽은 결과는 금액을 아직 모르는 결제 건만 한 번 다시 읽는다 — 회의록(.hwpx)에 붙은 영수증 그림을 그때는 AI 가 직접 풀어야 했다
PROMPT_V = 5
# 앱이 꺼내 줄 문서 속 그림 — 이보다 작은 것은 로고 · 도장이라 넘기지 않는다
PICTURE_SUFFIXES = (".jpg", ".jpeg", ".png", ".bmp", ".gif", ".tif", ".tiff", ".webp")
PICTURE_MIN_BYTES = 8_000
PICTURES_PER_DOC = 8
DOC_TEXT_LIMIT = 40_000


def cache_path():
    return settings.data_dir() / CACHE_NAME


def media_files(files: list[str]) -> list[str]:
    return [p for p in files if p.lower().endswith(MEDIA_SUFFIXES)]


def signature(folder: str, files: list[str]) -> str:
    """결제 건 폴더의 파일 서명 — 이름 · 크기 · 고친 때. 하나라도 바뀌면 다시 읽는다."""
    parts = []
    for path in sorted(files):
        try:
            stat = os.stat(path)
            parts.append(f"{os.path.relpath(path, folder)}|{stat.st_size}|{int(stat.st_mtime)}")
        except OSError:
            parts.append(f"{os.path.relpath(path, folder)}|?")
    return hashlib.sha1("\n".join(parts).encode("utf-8")).hexdigest()


def folder_key(folder: str) -> str:
    return os.path.normcase(os.path.normpath(folder))


_MEMO: tuple | None = None     # (파일 표식, 읽은 항목) — 결제 건마다 lookup · miss_reason 이 부르므로 파일이 그대로면 다시 읽지 않는다


def _load() -> dict:
    """캐시 항목 — 읽기 전용으로 쓴다(고칠 때는 dict(_load()) 로 사본을). 뒤 스레드가 쓰는 동안 화면 스레드가 읽어도 섞이지 않게."""
    global _MEMO
    path = cache_path()
    try:
        stat = path.stat()
    except OSError:
        return {}
    stamp = (str(path), stat.st_mtime_ns, stat.st_size, stat.st_ino)
    memo = _MEMO
    if memo is not None and memo[0] == stamp:
        return memo[1]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    items = data.get("items") if isinstance(data, dict) else None
    items = items if isinstance(items, dict) else {}
    _MEMO = (stamp, items)
    return items


def file_marks(folder: str, files: list[str]) -> dict[str, list | None]:
    """파일마다 (크기, 고친 때) — 폴더 안 상대 경로('/' 로)로. 캐시가 어느 파일로 읽었는지 남겨 무엇이 바뀌었는지 가린다."""
    out: dict[str, list | None] = {}
    for path in files:
        rel = os.path.relpath(path, folder).replace(os.sep, "/")
        try:
            stat = os.stat(path)
            out[rel] = [stat.st_size, int(stat.st_mtime)]
        except OSError:
            out[rel] = None
    return out


def _evidence(marks: dict) -> dict:
    """AI 가 읽는 파일(그림 · PDF · 한글 · 워드)만 — 엑셀 · 메모가 늘거나 바뀐 것은 AI 가 읽은 것과 상관없다."""
    return {rel: mark for rel, mark in marks.items() if rel.lower().endswith(MEDIA_SUFFIXES)}


def _changes(recorded: dict, now: dict) -> str:
    """읽은 때와 지금의 증빙이 어떻게 다른지 — 기록용(파일 이름 대신 수와 확장자만: 이름에 사람 이름이 든 파일이 있다)."""
    old, new = _evidence(recorded), _evidence(now)
    added = [k for k in new if k not in old]
    gone = [k for k in old if k not in new]
    edited = [k for k in new if k in old and new[k] != old[k]]

    def kinds(names: list[str]) -> str:
        counts: dict[str, int] = {}
        for name in names:
            ext = os.path.splitext(name)[1].lower() or "?"
            counts[ext] = counts.get(ext, 0) + 1
        return "(" + " ".join(f"{ext} {n}" for ext, n in sorted(counts.items())) + ")"

    parts = [f"{label} {len(names)}개{kinds(names)}" for label, names in (("새 증빙", added), ("고친 증빙", edited), ("없어진 증빙", gone)) if names]
    return " · ".join(parts) or "증빙은 그대로(다른 파일만 바뀜)"


def _find(folder: str, files: list[str]) -> tuple[dict | None, str]:
    """캐시에서 이 결제 건 폴더의 것 — (항목, 못 찾았으면 까닭). 경로가 같고 파일이 그대로 → 경로가 같고 증빙이 그대로 →
    경로는 달라도(청구서 · 기간 폴더 이름을 바꿈) 결제 건 폴더 이름이 같고 파일(증빙)이 그대로인 것 차례로."""
    items = _load()
    key = folder_key(folder)
    sig = signature(folder, files)
    marks: dict | None = None
    entry = items.get(key)
    if isinstance(entry, dict):
        if entry.get("sig") == sig:
            return entry, ""
        if isinstance(entry.get("files"), dict):
            marks = file_marks(folder, files)
            if _evidence(entry["files"]) and _evidence(entry["files"]) == _evidence(marks):
                return entry, ""
    name = os.path.basename(key)
    for other_key, other in items.items():
        if other_key == key or not isinstance(other, dict) or os.path.basename(other_key) != name:
            continue
        if other.get("sig") == sig:
            return other, ""
        if isinstance(other.get("files"), dict):
            marks = marks if marks is not None else file_marks(folder, files)
            if _evidence(other["files"]) and _evidence(other["files"]) == _evidence(marks):
                return other, ""
    if not isinstance(entry, dict):
        return None, "읽은 적 없음"
    if isinstance(entry.get("files"), dict):
        return None, "읽은 뒤 바뀜: " + _changes(entry["files"], marks if marks is not None else file_marks(folder, files))
    return None, "읽은 뒤 파일이 바뀜"


def miss_reason(folder: str, files: list[str]) -> str:
    """캐시를 못 쓴 까닭(기록용) — 쓸 수 있으면 ''."""
    return _find(folder, files)[1]


def lookup(folder: str, files: list[str]) -> dict | None:
    """그 결제 건 폴더를 전에 AI 로 읽었고 파일이 그대로면 그 결과. card.load_job(ai_lookup=…) 이 부른다 — 빠르다(파일 하나 읽기)."""
    entry, _why = _find(folder, files)
    if entry is None:
        return None
    data = entry.get("data")
    if isinstance(data, dict) and data.get("meeting") is None and int(entry.get("pv") or 1) < 2 \
            and card_mod.parse_item_name(os.path.basename(os.path.normpath(folder))).req_div == "17":
        return None                             # 회의비인데 행사 문서로 회의 내용을 채우기 전의 판 — 다시 읽는다(needs). 다른 청구구분은 그대로
    if isinstance(data, dict) and int(entry.get("pv") or 1) < PROMPT_V \
            and not any(isinstance(r, dict) and r.get("amount") for r in data.get("receipts") or []):
        data = dict(data, stale=True)           # 영수증 금액을 못 읽은 옛 판 — 그대로 보이되 금액을 모르면 다시 읽는다(card.read_item)
    # 학번 칸(no)이 없던 판(2026-11-11 전)의 결과도 그대로 쓴다 — 한때 다시 읽게 했더니 다시 읽는 동안 회의 시각 · 장소 · 참석자가 모두 비어 보였다
    # (담당자 2026-11-12 "아직 못읽는 것 같습니다"). 학번은 회의록 PDF 글자 · 서명부 · 신청 엑셀에서 앱이 읽는다(card.pdf_minutes · attendee_numbers)
    return data if isinstance(data, dict) else None


def remember(folder: str, files: list[str], data: dict) -> None:
    items = dict(_load())
    items[folder_key(folder)] = {"sig": signature(folder, files), "at": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "data": data,
                                 "pv": PROMPT_V, "files": file_marks(folder, files)}
    if len(items) > CACHE_LIMIT:
        for old in sorted(items, key=lambda k: str(items[k].get("at", "")))[:len(items) - CACHE_LIMIT]:
            items.pop(old, None)
    path = cache_path()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({"v": 1, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def forget(folder: str) -> None:
    items = dict(_load())
    if items.pop(folder_key(folder), None) is not None:
        path = cache_path()
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"v": 1, "items": items}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)


# ── 어느 결제 건을 ──────────────────────────────────────────────────────
def meeting_gaps(item: card_mod.CardItem) -> list[str]:
    """회의비 — ERP 회의록등록 창에 넣을 것 중 회의록에서 못 읽은 것."""
    m = item.meeting
    if m is None:
        return list(MEETING_KEYS)
    return [key for key in MEETING_KEYS if not getattr(m, key)]


def needs(item: card_mod.CardItem) -> list[str]:
    """AI 로 읽을 까닭 — 비면 읽지 않는다."""
    if item.status == "saved" or not media_files(item.files):
        return []
    out = []
    # 금액을 모르거나 물품 표(계획일 수 있는 금액)에서만 읽었으면 영수증 · 회의록 · 결과보고를 AI 로 본다(공문 · 계획(안)의 금액은 쓰지 않는다 — 2026-12-15). 처음(2026-11-16)에는 이름이 영수증인
    # 그림이 있을 때만 맡겼는데, 학생이 낸 회의록 PDF 2쪽에 그림으로 붙은 영수증은 영수증 파일이 아니라 맡기지 않아 공문의 계획 금액 180,000원으로
    # 넣으려 했다(2026-12-14 담당자 "이걸 못읽어?" · "너무 대충하는거같아")
    planned = item.amount_from in card_mod.PLAN_SOURCES
    if item.amount is None or planned:
        out.append("금액")
    if item.req_div == "17" and meeting_gaps(item):
        out.append("회의 내용")
    return out


def pending(job: card_mod.CardJob) -> list[card_mod.CardItem]:
    """AI 로 읽을 결제 건 — 읽을 까닭이 있고 아직 읽지 않은(캐시에 없는) 것."""
    return [item for item in job.items if not item.ai_read and needs(item)]


# ── 읽기 ───────────────────────────────────────────────────────────────
def picture_hints(files: list[str]) -> dict[str, list[int]]:
    """PDF 마다 큰 그림이 든 쪽 — 프롬프트에 '이 쪽의 그림이 영수증일 수 있다' 고 알려 준다(card.pdf_pictures)."""
    out = {}
    for path in files:
        pages = card_mod.pdf_pictures(path)
        if pages:
            out[path] = pages
    return out


def _doc_text(z: zipfile.ZipFile, lower: str) -> str:
    """한글(.hwpx) · 워드(.docx) 본문 글 — 문단마다 한 줄. 표 칸 글자도 문단이라 줄로 나온다."""
    if lower.endswith(".hwpx"):
        members = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                         key=lambda n: int(re.search(r"\d+", n.rsplit("/", 1)[-1]).group()))
        para, tag = "hp:p", "hp:t"
    else:
        members, para, tag = [n for n in z.namelist() if n == "word/document.xml"], "w:p", "w:t"
    lines = []
    for member in members:
        xml = z.read(member).decode("utf-8", "replace")
        for chunk in re.split(rf"</{para}>", xml):
            words = [html.unescape(re.sub(r"<[^>]+>", "", t)) for t in re.findall(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", chunk, re.S)]
            line = "".join(words).strip()
            if line:
                lines.append(line)
    return "\n".join(lines)[:DOC_TEXT_LIMIT]


def unpack_documents(files: list[str], work: str) -> tuple[list[tuple[str, str, list[str]]], dict[str, str]]:
    """한글 · 워드 문서의 본문 글과 안에 붙은 그림(회의록 생성이 '기타' 칸에 붙인 영수증 등)을 work 폴더에 꺼낸다 — AI 가 문서를 직접 풀지 않게.
    돌려주는 것: [(문서, 본문 글 파일 또는 '', [그림 파일])] · {꺼낸 파일: 문서}. 꺼낸 파일 이름은 '문서N_…' — 문서 이름(사람 이름이 들기도)을 쓰지 않는다."""
    out: list[tuple[str, str, list[str]]] = []
    origin: dict[str, str] = {}
    docs = [p for p in files if p.lower().endswith((".hwpx", ".docx"))]
    for number, path in enumerate(docs, 1):
        lower = path.lower()
        text_path, pictures = "", []
        try:
            with zipfile.ZipFile(path) as z:
                text = _doc_text(z, lower)
                if text:
                    text_path = os.path.join(work, f"문서{number}_본문.txt")
                    with open(text_path, "w", encoding="utf-8") as f:
                        f.write(text)
                    origin[text_path] = path
                inside = "BinData/" if lower.endswith(".hwpx") else "word/media/"
                found = [i for i in z.infolist() if i.filename.startswith(inside) and i.filename.lower().endswith(PICTURE_SUFFIXES)
                         and i.file_size >= PICTURE_MIN_BYTES]
                found.sort(key=lambda i: [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", i.filename)])
                for k, info in enumerate(found[:PICTURES_PER_DOC], 1):
                    picture = os.path.join(work, f"문서{number}_그림{k}{os.path.splitext(info.filename)[1].lower()}")
                    with open(picture, "wb") as f:
                        f.write(z.read(info))
                    pictures.append(picture)
                    origin[picture] = path
        except Exception:  # noqa: BLE001 — 깨진 문서(압축 오류 · CRC)에서 멈추면 남은 결제 건을 못 읽고 '읽는 중' 에 멈춘다
            pass                                # 못 풀면 AI 가 원본을 직접 연다(임시 폴더에서)
        out.append((path, text_path, pictures))
    return out, origin


def build_prompt(folder: str, files: list[str], json_path: str, hints: dict[str, list[int]] | None = None,
                 unpacked: list[tuple[str, str, list[str]]] | None = None, work: str = "") -> str:
    names = "\n".join("- " + p
                      + (" (그림이 든 쪽: " + ", ".join(str(n) for n in (hints or {})[p][:12]) + ")" if p in (hints or {}) else "")
                      for p in files)
    work = work or os.path.dirname(json_path)
    opened = [(doc, text, pictures) for doc, text, pictures in unpacked or [] if text or pictures]
    closed = [doc for doc, text, pictures in unpacked or [] if not (text or pictures)]
    docs = ""
    if opened:
        docs = ("아래 한글(.hwpx) · 워드(.docx) 문서는 앱이 본문 글과 안에 붙은 그림을 꺼내 두었습니다 — 원본 문서를 풀지 말고 이 파일들을 읽으세요. "
                "꺼낸 그림이 카드 영수증 · 매출전표 · 결제 화면이면 영수증으로 읽고, file 에는 원래 문서 경로를 적으세요.\n"
                + "\n".join(f"- {doc}\n    본문 글: {text or '(없음)'}\n    안에 붙은 그림: {', '.join(pictures) or '(없음)'}"
                            for doc, text, pictures in opened) + "\n")
    if closed or unpacked is None:
        docs += (".hwpx · .docx 중 꺼내 둔 것이 없는 문서는 ZIP 압축 파일이므로 Bash 도구에서 실제로 동작하는 방법(python, powershell 등)으로 "
                 "본문 글(.hwpx 는 Contents/section0.xml, .docx 는 word/document.xml)을 읽고, 안에 붙은 그림(.hwpx 는 BinData, .docx 는 word/media)에 "
                 "영수증이 있으면 그 그림도 읽으세요 — 풀 때는 '" + work + "' 안에만 푸세요.\n")
    return (
        "당신은 대학 사업단의 법인카드 청구를 돕는 도구입니다.\n"
        "카드 사용 1건의 증빙 폴더 '" + folder + "' 에서 아래 파일만 읽으세요. 다른 파일과 '기타' 폴더는 보지 마세요.\n"
        + names + "\n"
        "PDF 와 이미지(영수증 · 카드전표 · 결제 화면 사진)는 직접 읽으세요.\n"
        "PDF 는 첫 쪽만 보지 말고 모든 쪽을 보세요 — 카드 영수증 · 매출전표 · 결제 화면 캡처가 회의록 · 결과보고 · 공문 PDF 의 뒤쪽에 "
        "그림으로 붙어 있기도 합니다('그림이 든 쪽' 을 꼭 보세요). 쪽이 많으면 pages 로 나눠 읽으세요.\n"
        + docs +
        ".hwp 는 읽지 못하면 notes 에 '한글(.hwp) 파일은 PDF로 저장해 다시 넣어주세요'라고 적으세요.\n"
        "임시 파일이 필요하면 '" + work + "' 안에만 만드세요. 증빙 폴더 '" + folder + "' 안에는 어떤 파일도 만들거나 고치거나 지우지 마세요.\n"
        "결과를 정확히 '" + json_path + "' 경로에 UTF-8 JSON 파일로 저장하세요(Write 도구 사용).\n"
        "JSON 스키마:\n"
        "{\n"
        '  "receipts": [{"file": "영수증이 든 파일 경로", "amount": 45000, "date": "YYYY-MM-DD", "time": "HH:MM", '
        '"merchant": "가맹점 상호", "address": "가맹점 주소", "cardLast4": "카드번호 끝 4자리", "approvalNo": "승인번호", '
        '"items": "주문 품목 요약(예: 아메리카노 4, 케이크 2)", "currency": "KRW", "foreignAmount": ""}],\n'
        '  "meeting": {"file": "회의록 파일 경로", "date": "YYYY-MM-DD", "start": "HH:MM", "end": "HH:MM", "place": "회의장소", '
        '"agenda": "회의 안건(목적) 한 줄", "content": ["회의내용 1문단", "2문단"], "attendees": [{"org": "소속", "name": "이름", "no": "학번 또는 사번"}]},\n'
        '  "spent": {"file": "금액이 적힌 회의록 · 결과보고 파일 경로", "amount": 50000},\n'
        '  "snack": true,\n'
        '  "notes": "확인이 필요한 점(없으면 빈 문자열)"\n'
        "}\n"
        "[규칙]\n"
        "- receipts 는 이 결제의 카드 영수증 · 카드매출전표 · 결제 화면만 담으세요. 같은 결제를 찍은 증빙이 여럿이면 하나로 담으세요. "
        "amount 는 실제로 결제된 합계 금액(원, 숫자만)입니다. 보이지 않는 값은 빈 문자열로 두세요. 영수증이 없으면 [] 입니다. "
        "달러($ · USD) · 유로 같은 외화 영수증(해외 결제 · 구독 영수증)이면 amount 는 빈 문자열로 두고 currency 에 'USD' 처럼 통화를, "
        "foreignAmount 에 그 금액(예: 550.00)을 적으세요 — 외화 금액을 원으로 적지 마세요(원화 영수증은 currency 'KRW'). "
        "공문 · 계획(안) · 구매의뢰서에 적힌 예정 금액은 영수증이 아닙니다. "
        "cardLast4 는 카드번호 맨 끝 4자리입니다 — 끝자리가 * 로 가려져 있으면 빈 문자열로 두세요(가운데 보이는 숫자를 적지 마세요).\n"
        "- meeting 은 회의록(회의 결과 보고 · 회의 기록)에 적힌 것만 옮기세요. 지어내지 마세요.\n"
        "  회의록이 따로 없으면 특강 · 행사에 든 회의비입니다 — 특강 · 행사의 결과보고(먼저) · 계획(안) · 서명부에서 옮기세요: "
        "date 는 행사한 날, start · end 는 행사 시각, place 는 행사 장소, agenda 는 행사명(또는 목적) 한 줄, "
        "content 는 결과보고의 주요 내용(없으면 계획의 내용), attendees 는 서명부(없으면 결과보고의 참석자 명단)에 이름이 적힌 사람입니다. "
        "file 은 가장 많이 옮긴 문서 이름입니다. 회의록도 특강 · 행사 문서도 없으면 null 입니다.\n"
        "  start · end 는 회의 시작 · 끝 시각(24시간 HH:MM)입니다. 회의록에 시각이 하나뿐이면 그것이 start 이고 end 는 빈 문자열로 두세요. place 는 회의를 한 곳입니다(회의록의 회의장소 — 결제한 식당 · 카페가 아닙니다).\n"
        "  content 는 회의록의 논의 내용을 2~4문단으로 정리합니다(합쳐서 공백 빼고 20자 이상). 식사 · 메뉴 · 결제 · 영수증 이야기는 넣지 마세요.\n"
        "  attendees 는 회의록 · 서명부에서 이름을 확인할 수 있는 사람만, 소속은 적힌 그대로(없으면 빈 문자열) 담으세요. "
        "no 는 그 사람의 학번 · 사번(숫자만)입니다 — 이름 옆이 아니어도 같은 줄(표의 다른 열 · 비고 · 서명부)에 적혀 있으면 읽고, "
        "적혀 있지 않거나 누구 것인지 분명하지 않으면 빈 문자열입니다 — 지어내지 마세요.\n"
        "- spent 는 회의록 · 결과보고(행사 결과)에 적힌, 이 회의 · 행사에 실제로 쓴(집행 · 사용 · 결제한) 회의비 금액(원, 숫자만)입니다. "
        "예산 · 계획(안) · 지원 금액 · 지원 한도 · 1인당 금액 · 공문에 적힌 금액은 쓴 금액이 아니니 넣지 마세요. "
        "금액이 여럿이면 합계, 적혀 있지 않으면 null 입니다 — 지어내지 마세요.\n"
        "- snack 은 이 결제가 식사가 아니라 다과(커피 · 음료 · 빵 · 과자)면 true, 식사면 false, 모르면 null 입니다.\n"
        "위 JSON 파일 하나만 저장하고 폴더 안의 파일은 고치거나 지우지 마세요. 반드시 한국어로 작성하세요.\n"
    )


def _text(value) -> str:
    return "" if value is None else str(value).strip()


def clean(data: dict) -> dict:
    """AI 결과를 앱이 쓰는 모양으로 — 금액은 정수, 글은 글, 모르는 값은 버린다."""
    out: dict = {"receipts": [], "meeting": None, "snack": None, "notes": _text(data.get("notes"))[:400]}
    for raw in data.get("receipts") or []:
        if not isinstance(raw, dict):
            continue
        amount = parse_amount(raw.get("amount"))
        currency = _text(raw.get("currency")).upper()[:8]
        foreign = currency not in ("", "KRW", "WON", "원", "₩")
        receipt = {"file": _text(raw.get("file")), "amount": amount if amount and amount > 0 and not foreign else None}
        for key in ("date", "time", "merchant", "address", "approvalNo", "items"):
            receipt[key] = _text(raw.get(key))[:200]
        if foreign:
            # 외화 영수증 — 원화 금액은 카드 결제 건(ERP 미청구 카드내역)에서. 가맹점 · 날짜로 고른다(card.pick)
            receipt["foreign"] = (currency + " " + _text(raw.get("foreignAmount") or raw.get("amount"))).strip()[:40]
        last = "".join(ch for ch in _text(raw.get("cardLast4")) if ch.isdigit())
        receipt["cardLast4"] = last[-4:] if len(last) >= 4 else ""
        out["receipts"].append(receipt)
    meeting = data.get("meeting")
    if isinstance(meeting, dict):
        m = {key: _text(meeting.get(key))[:300] for key in ("file", "date", "start", "end", "place", "agenda")}
        content = meeting.get("content")
        content = [content] if isinstance(content, str) else content if isinstance(content, list) else []
        m["content"] = [_text(p)[:1200] for p in content if _text(p)]
        m["attendees"] = []
        for person in meeting.get("attendees") or []:
            if isinstance(person, dict) and _text(person.get("name")):
                m["attendees"].append({"org": _text(person.get("org"))[:80], "name": _text(person.get("name"))[:40],
                                       "no": idnums.clean(person.get("no"))})
        if any(m[key] for key in ("date", "start", "place", "agenda", "content", "attendees")):
            out["meeting"] = m
    spent = data.get("spent")
    if isinstance(spent, dict):
        amount = parse_amount(spent.get("amount"))
        if amount and amount > 0:
            out["spent"] = {"file": _text(spent.get("file"))[:200], "amount": amount}
    snack = data.get("snack")
    out["snack"] = snack if isinstance(snack, bool) else None
    return out


def found_text(data: dict) -> str:
    """기록 · 화면에 남길 한 줄 — 값(이름 · 금액)은 적지 않는다."""
    return card_mod.ai_found_text(data)


def read(folder: str, files: list[str], model: str | None = None) -> dict:
    """결제 건 폴더 하나를 Claude Code 로 읽는다. 실패하면 BackendError(kind 'login' · 'limit' · 'balance' 면 남은 건도 그만)."""
    exe = find_claude()
    if not exe:
        raise BackendError("claude 명령을 찾을 수 없음")
    files = media_files(files)
    if not files:
        raise BackendError("읽을 파일이 없음")
    model = settings.load().minutes_model if model is None else model
    tmp = tempfile.mkdtemp(prefix="card_")
    json_path = os.path.join(tmp, "card.json")
    unpacked, origin = unpack_documents(files, tmp)
    # 작업 폴더는 임시 폴더 — 결제 건 폴더는 읽기만(--add-dir). 전에는 작업 폴더가 결제 건 폴더라 AI 가 문서를 풀면 그 파일이 증빙 폴더에 남았다
    cli_args = [
        "-p", build_prompt(folder, files, json_path, picture_hints(files), unpacked=unpacked, work=tmp),
        "--output-format", "json",
        "--permission-mode", "acceptEdits",
        "--allowedTools", "Read,Glob,Grep,Write,Edit,Bash,PowerShell",
        "--add-dir", folder,
    ]
    if model:
        cli_args += ["--model", model]
    try:
        r = subprocess.run(claude_command(exe, cli_args), **_run_kwargs(tmp, TIMEOUT_SEC))
    except FileNotFoundError:
        shutil.rmtree(tmp, ignore_errors=True)
        raise BackendError("claude 실행 파일을 열 수 없음")
    except subprocess.TimeoutExpired:
        shutil.rmtree(tmp, ignore_errors=True)
        raise BackendError("시간 초과")
    except Exception as error:  # noqa: BLE001
        shutil.rmtree(tmp, ignore_errors=True)
        log("카드 AI 읽기 실행 오류\n" + traceback.format_exc())
        raise BackendError("실행 오류: " + str(error)[:60])
    data = None
    if not os.path.exists(json_path):
        found = glob.glob(os.path.join(tmp, "*.json"))
        json_path = found[0] if found else ""
    if json_path and os.path.exists(json_path):
        try:
            text = _read_text(json_path)
        except Exception:  # noqa: BLE001
            text = ""
        try:
            data = json.loads(text)
        except ValueError:
            data = _extract_json(text)
    if data is None:
        outer = _extract_json(r.stdout)
        if isinstance(outer, dict) and outer.get("result"):
            data = _extract_json(str(outer.get("result")))
    shutil.rmtree(tmp, ignore_errors=True)
    if not isinstance(data, dict):
        # stdout 에는 영수증 · 회의록 글(가맹점 · 참석자 이름)이 섞일 수 있어 남기지 않는다 — 까닭 한 줄과 stderr 앞부분만
        log("카드 AI 읽기 결과 없음: rc=%s · %s\nstderr=%s" % (r.returncode, _failure_reason(r), (r.stderr or "")[:600]))
        raise BackendError(_failure_reason(r))
    return clean(relative_files(data, folder, origin))


def relative_files(data: dict, folder: str, origin: dict[str, str] | None = None) -> dict:
    """AI 가 적은 파일 경로를 결제 건 폴더 안의 상대 경로로 — 앱이 꺼내 준 본문 글 · 그림이면 그 원래 문서로(card._ai_path 가 폴더 안 파일만 받는다)."""
    by_name = {os.path.normcase(os.path.basename(p)): src for p, src in (origin or {}).items()}
    base = os.path.normcase(os.path.normpath(folder))

    def fix(value):
        text = str(value or "").strip()
        if not text:
            return value
        src = by_name.get(os.path.normcase(re.split(r"[\\/]", text)[-1]))
        if src:
            text = src
        full = os.path.normcase(os.path.normpath(text))
        if os.path.isabs(text) and full.startswith(base + os.sep):
            return os.path.relpath(os.path.normpath(text), os.path.normpath(folder))
        return text

    for receipt in data.get("receipts") or []:
        if isinstance(receipt, dict):
            receipt["file"] = fix(receipt.get("file"))
    for key in ("meeting", "spent"):
        if isinstance(data.get(key), dict):
            data[key]["file"] = fix(data[key].get("file"))
    return data
