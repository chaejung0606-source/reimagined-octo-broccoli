"""첨부 — 작성 화면의 '첨부' 를 눌러 파일등록 팝업(rcomm_0089_01.act)을 열고, 파일을 넣은 뒤 [업로드] 를 누른다.

실측(CLAUDE.md 14절 '장학금' ③ · ③-2, 2026-10-14): 팝업은 별도 창. 숨은 `#ATTFILE`(input type=file) 하나와 `#btn_upload`,
`#CALLBACK_FN`=ctl.doUploadAttfile 이 있고, '파일 첨부' 로 파일을 고르면 행 체크 `input[name=filechkKey]` 가 파일마다 하나 생긴다.
`#ATTFILE` 이 여러 파일을 한 번에 받는지는 미확인이라 **한 개씩** 넣고 체크 수가 1 늘기를 기다린 뒤 다음 파일을 넣는다.
다 넣으면 [업로드] → 창이 닫히고 작성 화면 `#fileList` 의 보기 수가 그만큼 늘어야 한다. 아니면 사람에게 넘긴다.

OS 파일 대화상자 없이 넣는 길이 Playwright 의 set_input_files 다 — 이 앱에서 그것을 쓰는 곳은 **이 파일뿐**이다
(tests/test_safety.py). 누르는 것은 '첨부'(작성 화면, 글자가 정확히 '첨부' 인 보이는 링크) 와 [업로드](btn_upload) 뿐 —
`#btn_del` '삭제' · `#allCheck` · `#btn_file` 은 누르지 않는다. Playwright 를 들여오지 않는다.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from .form import read_state
from .payee import CLICK_ID_JS, close_stale, find_popup, opened_from, owner_mark, remember_owner, wait_closed, wait_until

OPEN_TEXT = "첨부"                 # 작성 화면의 링크 — id 가 없어 글자로. '첨부문서'(라벨) · '첨부 문서'(표 머리글)와 섞이지 않게 정확히 같은 것만
UPLOAD_BUTTON_ID = "btn_upload"
FILE_INPUT_SELECTOR = "#ATTFILE"
ROW_CHECK_SELECTOR = "input[name=filechkKey]"
FORBIDDEN_IDS = ("btn_del", "allCheck", "btn_file", "btn_mobile_file")
SKIP_SUFFIXES = (".zip", ".7z", ".rar", ".lnk", ".db", ".ini", ".tmp")

POPUP_PROBE_JS = """() => !!(document.querySelector('#ATTFILE') && document.querySelector('#btn_upload')
  && document.querySelector('#CALLBACK_FN'))"""

# 글자가 정확히 같은 링크 중 **보이는 것** 하나를 누른다 — 두 탭(일반청구·인건비)에 '첨부' 가 하나씩 있다(실측 ①)
CLICK_TEXT_JS = """(text) => {
  const norm = s => (s || '').replace(/\\s+/g, '');
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const all = Array.from(document.querySelectorAll('a, button, span[onclick]')).filter(e => norm(e.textContent) === norm(text));
  const hits = all.filter(vis);
  if (hits.length !== 1) return {ok: false, why: hits.length ? '같은 글자의 단추가 여럿' : (all.length ? '단추가 보이지 않음' : '단추가 없음')};
  hits[0].click();
  return {ok: true};
}"""

ROW_COUNT_JS = "() => document.querySelectorAll('input[name=filechkKey]').length"
# 파일등록 창의 거절 알림 — '첨부파일 저장 중 오류가 발생하였습니다.'(2026-12-14 실제). '파일명의 특수문자는 제거됩니다.' 는 거절이 아니다
UPLOAD_REFUSED = re.compile(r"오류|실패|error", re.I)

# 파일 이름 길이 — ERP 가 받아 준 것이 확인된 가장 긴 이름(2026-12-14 첨부만 다시 올리기 결의번호 316: CP949 115바이트 · UTF-8 147바이트 —
# '2026-447 [지원금 신청]근로장학금_2026학년도 2학기 TA근로 (2026년 11월분)(자료구조기초및활용)_(이름_학번).pdf')까지만 그대로 올린다.
# 그 이름의 줄은 앱의 [저장] 이 'Database 를 처리하던중 정의되지 않은 오류가 발생하였습니다.' 로 거절됐지만 담당자가 손으로 [저장] 을 다시 누르자
# 같은 첨부 그대로 저장됐다(13:54 → 14:05) — Database 오류는 이름 길이 탓이 아니라 ERP 쪽 일시 오류였다(같은 이름이 한 번은 거절되고 한 번은 저장됨,
# reattach 가 [저장] 을 다시 누른다). 그보다 긴 이름은 받아 주는지 모르니(정확한 한도는 모른다) 가운데 낱말을 덜어 낸 **사본**으로 올린다 — 폴더의 파일은 그대로다.
NAME_LIMITS = (("cp949", 115), ("utf-8", 147))
# 덜어 낼 낱말 — 대괄호 · 괄호 묶음은 통째로, 그 밖은 띄어쓰기 · 밑줄 사이 낱말 하나씩
_TOKEN = re.compile(r"[(\[][^)\]]*[)\]]?|[^\s_(\[]+|[\s_]+")


def _size(name: str, codec: str) -> int:
    total = 0
    for ch in name:
        try:
            total += len(ch.encode(codec))
        except UnicodeEncodeError:     # CP949 에 없는 글자 — 넉넉히 셈
            total += 3
    return total


def name_fits(name: str, limits=NAME_LIMITS) -> bool:
    """ERP 가 받아 준 길이 안의 파일 이름인지."""
    return all(_size(name, codec) <= limit for codec, limit in limits)


def erp_name(name: str, used: set[str] | frozenset = frozenset(), limits=NAME_LIMITS) -> str:
    """ERP 에 올릴 파일 이름 — 받아 준 길이 안이면 그대로. 넘으면 맨 앞 낱말(문서번호 '2026-447' 같은 것)과 뒤쪽(교과목 · 이름 · 학번 —
    누구 것인지 알아보는 곳)을 두고 그 사이 낱말을 앞에서부터 덜어 낸다. 줄인 이름이 used(같은 줄에 먼저 올린 이름)와 겹치면 뒤에 _2 …
    줄일 필요가 없는 이름은 겹쳐도 그대로 둔다(전처럼)."""
    if name_fits(name, limits):
        return name
    stem, ext = os.path.splitext(name)
    out = name
    for n in range(1, 50):
        tail = "" if n == 1 else "_%d" % n
        out = _shorten(stem, ext, tail, limits)
        if out.lower() not in used:
            return out
    return out


def _shorten(stem: str, ext: str, tail: str, limits=NAME_LIMITS) -> str:
    head_match = re.match(r"\S{1,15}(?=\s)", stem)
    head = head_match.group(0) if head_match else ""
    tokens = _TOKEN.findall(stem[len(head):])
    joint = "_" if head else ""
    while tokens:
        body = "".join(tokens).strip(" _")
        out = (head + joint + body if head and body else head or body) + tail + ext
        if name_fits(out, limits):
            return out
        tokens.pop(0)
        while tokens and not tokens[0].strip(" _"):
            tokens.pop(0)
    # 낱말로 안 되면 맨 앞 낱말 · 확장자만 두고 뒤에서부터 글자를 자른다
    rest = head or stem
    while rest and not name_fits(rest + tail + ext, limits):
        rest = rest[:-1]
    return (rest or "첨부") + tail + ext


@dataclass
class AttachReport:
    ok: bool
    files: list[str] = field(default_factory=list)
    uploaded: int = 0
    note: str = ""
    messages: list[str] = field(default_factory=list)
    renamed: list[tuple[str, str]] = field(default_factory=list)     # (폴더의 파일 이름, ERP 에 올린 줄인 이름)

    def lines(self) -> list[str]:
        names = " · ".join(os.path.basename(f) for f in self.files) or "—"
        out = [f"✓ 첨부 {self.uploaded}개 올림: {names}"] if self.ok else \
            [f"✗ 첨부: {self.note or '올리지 못함'} ({names}) — '첨부' 로 직접 올려 주세요"]
        out.extend(f"  · 이름이 길어 줄여 올림: {old} → {new}" for old, new in self.renamed)
        return out

    def review(self) -> str:
        """'신청 전 확인할 것' 한 줄 — 줄여 올린 파일이 있을 때만."""
        if not self.renamed:
            return ""
        return (f"파일 이름이 ERP 가 받는 길이보다 길어 {len(self.renamed)}개를 줄인 이름으로 올렸습니다(파일 내용 · 폴더의 파일은 그대로) — "
                + " · ".join(new for _old, new in self.renamed))


def attachable(paths: list[str]) -> list[str]:
    """올릴 수 있는 파일만 — 압축·바로가기·시스템 파일은 뺀다. 없는 파일도 뺀다."""
    out = []
    for p in paths:
        if not os.path.isfile(p) or os.path.basename(p).startswith(("~$", ".")):
            continue
        if p.lower().endswith(SKIP_SUFFIXES):
            continue
        out.append(p)
    return out


def file_count(frame) -> int:
    """작성 화면 첨부문서 목록(#fileList, 보이는 쪽)의 보기 수."""
    state = read_state(frame, ["fileList"]).get("fileList") or {}
    return len(state.get("options") or [])


def open_popup(page, frame, log: Callable[[str], None]):
    popup = find_popup(page.context, POPUP_PROBE_JS)
    if popup is not None and not opened_from(popup, frame):
        # 앞 청구서에서 열린 파일등록 창 — 여기에 올리면 파일이 이 청구서가 아닌 곳으로 간다(payee.opened_from)
        close_stale(popup, log, "파일등록 창")
        popup = None
    if popup is not None:
        try:
            pending = int(popup.evaluate(ROW_COUNT_JS))
        except Exception:  # noqa: BLE001
            pending = 0
        if pending:
            # 앞에서 멈춘 시도의 파일이 남은 창 — 그대로 쓰면 앞 학생의 파일이 이 학생 줄에 올라간다(2026-10-14 점검)
            return None, f"열려 있는 파일등록 창에 아직 올리지 않은 파일이 {pending}개 있습니다 — 그 창을 닫은 뒤 다시 하세요"
        log("파일등록 팝업이 이미 열려 있어 그대로 씁니다")
        return popup, ""
    mark = owner_mark(frame)
    try:
        with page.expect_popup(timeout=8000) as info:
            result = frame.evaluate(CLICK_TEXT_JS, OPEN_TEXT)
            if not result.get("ok"):
                raise RuntimeError("'첨부' 를 누르지 못했습니다: " + str(result.get("why", "")))
        remember_owner(info.value, mark)
        return info.value, ""
    except Exception as error:  # noqa: BLE001
        return None, (str(error).splitlines()[0][:120] if str(error) else "팝업이 열리지 않았습니다")


SCRATCH_PREFIX = "coss_attach_"
SCRATCH_KEEP = 6 * 3600     # 멈춘 첨부의 사본은 이만큼 지나면 치운다(초)


def _sweep_scratch(now: float | None = None) -> None:
    """앞에서 멈춘 첨부가 남긴 줄인 이름의 사본 폴더 — 오래된 것만 치운다(사람이 그 창에서 [업로드] 할 틈은 둔다)."""
    now = time.time() if now is None else now
    root = tempfile.gettempdir()
    try:
        names = os.listdir(root)
    except OSError:
        return
    for name in names:
        path = os.path.join(root, name)
        try:
            if name.startswith(SCRATCH_PREFIX) and os.path.isdir(path) and now - os.path.getmtime(path) > SCRATCH_KEEP:
                shutil.rmtree(path, ignore_errors=True)
        except OSError:
            pass


def _closed(popup) -> bool:
    try:
        return bool(popup.is_closed())
    except Exception:  # noqa: BLE001
        return True


def close_popup(page, log: Callable[[str], None]) -> None:
    """앞 시도에서 열린 채 남은 파일등록 창을 닫는다 — 창을 닫을 뿐 ERP 단추는 누르지 않는다. 다시 할 때(첨부만 다시 올리기) 올리지 않은 파일이
    남은 창이면 open_popup 이 그 창을 쓰지 않고 멈추므로 먼저 치운다."""
    try:
        popup = find_popup(page.context, POPUP_PROBE_JS)
    except Exception:  # noqa: BLE001 — 브라우저가 없거나 닫힘
        return
    if popup is not None:
        close_stale(popup, log, "파일등록 창")


def upload(page, frame, paths: list[str], log: Callable[[str], None],
           wait: Callable[[float], None] = time.sleep, messages: list[str] | None = None) -> AttachReport:
    """파일들을 파일등록 팝업으로 올린다. 한 개씩 넣고 행이 생기는 것을 확인한 뒤 [업로드].
    ERP 가 [업로드] 를 거절하면(창의 알림 '첨부파일 저장 중 오류가 발생하였습니다.') 창이 닫히기를 90초 기다리지 않고 그 알림을 까닭으로 돌려준다."""
    messages = messages if messages is not None else []
    files = attachable(list(paths))
    report = AttachReport(ok=False, files=files, messages=messages)
    if not files:
        report.ok = True
        report.note = "올릴 파일 없음"
        return report
    before = file_count(frame)
    popup, why = open_popup(page, frame, log)
    if popup is None:
        report.note = why
        log("첨부 팝업: " + why)
        return report

    def on_dialog(dialog) -> None:
        messages.append(dialog.message.strip())
        log("첨부 팝업 알림: %s" % dialog.message.strip())
        try:
            dialog.accept()
        except Exception:  # noqa: BLE001
            pass

    popup.on("dialog", on_dialog)
    _sweep_scratch()
    scratch = ""      # 줄인 이름의 사본을 둘 임시 폴더 — 창이 닫힌 뒤 지운다(브라우저는 [업로드] 때 파일을 읽는다)
    used: set[str] = set()
    try:
        if not wait_until(lambda: popup.evaluate(POPUP_PROBE_JS) is True, wait, tries=40):
            report.note = "팝업이 파일등록 화면이 아닙니다"
            return report
        for index, path in enumerate(files):
            rows_before = int(popup.evaluate(ROW_COUNT_JS))
            name = erp_name(os.path.basename(path), used)
            used.add(name.lower())
            source = path
            try:
                if name != os.path.basename(path):
                    scratch = scratch or tempfile.mkdtemp(prefix=SCRATCH_PREFIX)
                    source = os.path.join(scratch, name)
                    shutil.copyfile(path, source)
                popup.set_input_files(FILE_INPUT_SELECTOR, source)
            except Exception as error:  # noqa: BLE001
                report.note = "파일을 넣지 못했습니다(%s): %s" % (os.path.basename(path), str(error).splitlines()[0][:80] if str(error) else "")
                return report
            # 큰 PDF 는 줄이 늦게 생긴다 — 5초는 짧았다
            if not wait_until(lambda: int(popup.evaluate(ROW_COUNT_JS)) > rows_before, wait, tries=60):
                report.note = "파일을 넣었는데 목록에 줄이 생기지 않음(%s)" % os.path.basename(path)
                return report
            if source != path:
                report.renamed.append((os.path.basename(path), name))
                log("  첨부 %d/%d: %s (이름이 길어 줄여 올림 — 원래 %d자)" % (index + 1, len(files), name, len(os.path.basename(path))))
            else:
                log("  첨부 %d/%d: %s" % (index + 1, len(files), name))
        clicked = popup.evaluate(CLICK_ID_JS, UPLOAD_BUTTON_ID)
        if not clicked.get("ok"):
            report.note = "[업로드] 를 누르지 못했습니다: " + str(clicked.get("why", ""))
            return report
        # 2026-12-14 실제: ERP 가 '첨부파일 저장 중 오류가 발생하였습니다.' 로 거절하면 창은 그대로 열려 있다 — 전에는 그래도 90초를 기다려
        # 줄마다 1분 반을 헛기다렸다. 거절 알림이 오면 조금만 더 보고(알림 뒤 닫히는 화면일 수도 있다) 그 알림을 까닭으로 돌려준다
        mark = len(messages)

        def refused() -> str:
            return next((m for m in messages[mark:] if UPLOAD_REFUSED.search(m)), "")

        if not wait_until(lambda: _closed(popup) or bool(refused()), wait, tries=180, step=0.5):
            report.note = "[업로드] 를 눌렀지만 팝업이 닫히지 않음"
            return report
        if not _closed(popup) and not wait_closed(popup, wait, seconds=3):
            report.note = "[업로드] 를 ERP 가 거절했습니다: " + refused()
            return report
        wait(0.5)
        after = file_count(frame)
        report.uploaded = after - before
        if report.uploaded >= len(files):
            report.ok = True
            log("첨부 %d개 올림 (첨부문서 %d → %d)" % (len(files), before, after))
        else:
            report.note = "작성 화면 첨부문서가 %d개만 늘었습니다(%d개 기대)" % (report.uploaded, len(files))
        return report
    finally:
        try:
            popup.remove_listener("dialog", on_dialog)
        except Exception:  # noqa: BLE001
            pass
        # 중간에 멈췄으면 열린 창에서 사람이 [업로드] 를 누를 수 있다 — 그때 사본이 있어야 하므로 남겨 두고 다음 첨부 때 치운다(_sweep_scratch)
        if scratch and (report.ok or _closed(popup)):
            shutil.rmtree(scratch, ignore_errors=True)
