"""증빙 창 자동 탐색 — 미실측 증빙 창(카드청구 (97) 학회참가 · (85) 소모성물품 …)을 앱이 직접 열어 보고 창마다 화면 구조를 남긴다.
**아무것도 저장하지 않는다.**

담당자 2026-12-14 "학회 등록 창의 화면 구조 브라우저 열어줄테니깐 자동 탐색해주세요". 클라우드의 Claude 는 ERP 에 닿지 못하고 담당자 브라우저를
움직일 연결도 없다(원격 폴더 없음). 그래서 앱이 한다 — 담당자는 앱 브라우저에서 로그인만 하고 화면 구조 저장 업무의 [증빙 창 자동 탐색] 을 누른다:

  ① 고른 과제의 새 카드청구 화면(결의서 목록의 [카드청구] — 이미 허락된 단추) → ② 비목을 골라 가며 청구구분 (code) 가 살아나는 비목에서 그 라디오
  → ③ 보이는 증빙 단추([등록] · [신규등록] · [불러오기])를 하나씩 눌러 뜬 창마다
       처음 모양 → [검색] · [조회] 를 누른 결과 → [등록](학회 · 행사 등록 창을 여는 것) → [행 추가](사람 찾기 창) 를 차례로 눌러 보고 남긴다.
     증빙 창을 결제 건 없이 열 수 없으면(ERP 알림) 미청구 카드내역 [조회] 로 결제 건 하나를 고른 뒤 다시.
  ④ 앱이 연 창은 모두 닫는다(창 닫기 — ERP 단추가 아님). 카드청구 화면은 저장하지 않은 채 둔다.

누르지 않는 것: 저장 · 등록(저장) · 삭제 · 취소 · 신청 · 확인 · 선택 · 닫기 · 출력 · 첨부 같은 글자(NEVER), 결과 목록의 줄.
[등록] 을 눌러 뜬 창(학회 등록 칸)은 읽기만 하고 그 안에서는 아무것도 누르지 않는다 — 같은 창이 등록 칸으로 바뀌었으면 그 창의 탐색을 거기서 멈춘다.
그 사이 ERP 확인 창은 '취소'(session._on_dialog — 앱이 브라우저를 쓰는 동안은 닫는다), 알림 글은 기록에 남는다.

이 모듈은 차례 · 화면 스크립트만(Qt · Playwright 없음). 창 열기 · 남기기는 부르는 쪽(session.explore_evidence)이 넘긴다.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from . import card, card_erp
from .schema import CATEGORY_CODES

# 증빙 단추 — (85) [등록] · (17) [신규등록] · [불러오기](실측 14절). 보이는 것만 차례로 누른다.
EVIDENCE_IDS = ("btn_addEvid", "btn_addEvid2", "btn_addEvid3")
TRIES = 16                      # 누른 뒤 새 창 · 바뀐 모양을 0.25초마다 — 4초
SETTLE = 1.2                    # 바뀐 뒤 다 그려지기를
MAX_SNAPS = 24                  # 한 번 탐색에서 남길 화면 수 — 보내지 않은 화면이 끝없이 쌓이지 않게
MAX_DEPTH = 2                   # [검색] · [행 추가] 로 뜬 창에 몇 단계까지 들어가 보나(증빙 창 → 학회 찾기 창 → 그 안의 창)
# 탐색하지 않는 청구구분 — (17) 회의록등록은 실측했고 (90) 기타는 증빙 창이 없다
SKIP_CODES = ("17", "90")

EVIDENCE_LIST_JS = """(ids) => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const txt = e => (e.innerText || e.textContent || e.value || '').replace(/\\s+/g, ' ').trim();
  return ids.map(id => { const el = Array.from(document.querySelectorAll('[id="' + id + '"]')).find(vis);
    return el ? {id, text: txt(el), disabled: !!el.disabled} : null; }).filter(Boolean);
}"""
CLICK_EVIDENCE_JS = """(id) => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  if (!['btn_addEvid', 'btn_addEvid2', 'btn_addEvid3'].includes(id)) return {ok: false, why: '증빙 단추가 아님'};
  const el = Array.from(document.querySelectorAll('[id="' + id + '"]')).find(vis);
  if (!el) return {ok: false, why: '단추가 보이지 않음'};
  if (el.disabled) return {ok: false, why: '비활성'};
  el.click();
  return {ok: true};
}"""
OPTIONS_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const all = Array.from(document.querySelectorAll('[id="PAY_EXP_CD"]'));
  const el = all.find(vis) || all[0];
  return el ? Array.from(el.options).map(o => (o.textContent || '').replace(/\\s+/g, ' ').trim()).filter(t => t && t !== '선택') : [];
}"""

# 창 안에서 눌러 볼 것 — 글자(없으면 value · alt · title)가 꼭 맞는 짧은 단추 · 링크 · 그림만. 둘러싼 묶음이 아니라 가장 안쪽 것.
_TARGET_SNIPPET = """
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const label = e => ((e.innerText || e.textContent || '').trim() || e.value || e.getAttribute('alt') || e.getAttribute('title') || '')
    .replace(/[\\s\\[\\]()<>·:]/g, '');
  const KINDS = {
    search: t => /^(학회|행사|학술대회|대회)?(검색|조회|찾기)$/.test(t),
    register: t => /^(신규|학회|행사|학술대회|대회|세미나|학회정보|행사정보)?등록$/.test(t),
    rowadd: t => /^(행|참여자|참여인력|참석자|인원)추가$/.test(t),
  };
  const IDS = {search: /(^|_)(btn_?)?(search|srch|inquiry)$/i, register: /^btn_?(reg|regist|insert|new)$/i, rowadd: /rowadd/i};
  const NEVER = /(저장|삭제|취소|신청|승인|제출|초기화|확인|선택|닫기|출력|엑셀|다운|업로드|첨부|변경|수정|반려|요청|복사|불러오기|로그아웃)/;
  const clickable = e => ['A', 'BUTTON'].includes(e.tagName) || (e.tagName === 'INPUT' && /^(button|submit|image)$/i.test(e.type))
    || e.hasAttribute('onclick') || (e.tagName === 'IMG' && !!e.closest('a,button,[onclick]'));
  const kindOf = e => {
    const t = label(e);
    if (t.length > 12 || NEVER.test(t)) return '';
    for (const k of Object.keys(KINDS)) if (KINDS[k](t)) return k;
    if (!t) for (const k of Object.keys(IDS)) if (IDS[k].test(e.id || '')) return k;
    return '';
  };
  const all = Array.from(document.querySelectorAll('a,button,input,img,span,div,td,li')).filter(e => vis(e) && clickable(e) && kindOf(e));
  const found = all.filter(e => !all.some(o => o !== e && e.contains(o) && kindOf(o) === kindOf(e)));
"""
TARGETS_JS = "() => {" + _TARGET_SNIPPET + """
  const out = {search: [], register: [], rowadd: []};
  for (const e of found) out[kindOf(e)].push((label(e) || e.id || e.tagName).slice(0, 20));
  return out;
}"""
CLICK_TARGET_JS = "(kind) => {" + _TARGET_SNIPPET + """
  // 글자가 보이는 단추가 먼저 — 그림뿐인 돋보기(거래처 · 날짜 찾기)보다 창의 [검색] 이 맞다
  const worded = e => ((e.innerText || e.textContent || '').trim() || e.value) ? 0 : 1;
  const el = found.filter(e => kindOf(e) === kind).sort((a, b) => worded(a) - worded(b))[0];
  if (!el) return {ok: false};
  const what = label(el) || el.id || el.tagName;
  (el.tagName === 'IMG' && !el.hasAttribute('onclick') ? el.closest('a,button,[onclick]') : el).click();
  return {ok: true, what};
}"""
KIND_NAMES = {"search": "[검색 · 조회]", "register": "[등록]", "rowadd": "[행 추가]"}


@dataclass
class Report:
    code: str
    name: str = ""
    captures: int = 0
    steps: list[str] = field(default_factory=list)
    stopped: str = ""                     # 끝까지 못 간 까닭(남긴 화면은 그대로 쓸 수 있다)

    def lines(self) -> list[str]:
        head = (f"({self.code}) {self.name} 증빙 창 — 화면 {self.captures}개를 남겼습니다"
                + (" (아무것도 저장하지 않았습니다)" if self.captures else ""))
        return [head] + [f"· {s}" for s in self.steps] + ([f"⚠ {self.stopped}"] if self.stopped else [])


Snap = Callable[[str, list, object], bool]          # (무엇, 창들, 남길 프레임 고르기 또는 None) → 남겼는지


def choices() -> list[tuple[str, str]]:
    """탐색할 수 있는 청구구분 — (번호, 이름). (97) 학회참가가 먼저."""
    codes = sorted((c for c in card.REQ_DIV_NAMES if c not in SKIP_CODES), key=lambda c: (c != "97", c != "85", int(c)))
    return [(c, card.REQ_DIV_NAMES[c]) for c in codes]


def category_order(options: list[str]) -> list[str]:
    """비목 보기를 고를 차례 — 학회 · 행사 비용이 대개 드는 교육·연구프로그램개발·운영비 먼저, 나머지는 보기 차례."""
    first = CATEGORY_CODES["03"].replace(" ", "")
    return sorted(options, key=lambda o: o.replace(" ", "") != first)


def _evaluate(where, js, *args):
    try:
        return where.evaluate(js, *args)
    except Exception:  # noqa: BLE001 — 닫힌 창 · 불러오는 중
        return None


def _alive(page) -> bool:
    try:
        return not page.is_closed()
    except Exception:  # noqa: BLE001
        return False


def _frames(page) -> list:
    try:
        return list(page.frames)
    except Exception:  # noqa: BLE001
        return []


def signature(page) -> str:
    """창 모양(모든 프레임) — 값은 보지 않는다(screen_watch 와 같은 셈)."""
    from ..screen_watch import SIGNATURE_JS
    return "/".join(str(_evaluate(fr, SIGNATURE_JS) or "?") for fr in _frames(page)) or "?"


def _new_pages(context, before: list) -> list:
    try:
        return [p for p in context.pages if p not in before and _alive(p)]
    except Exception:  # noqa: BLE001
        return []


def _settled(context, page, before_pages: list, before_sig: str, wait) -> tuple[list, bool]:
    """누른 뒤 — 새 창이 뜨거나 이 창 모양이 바뀌기를 기다린다. (새 창들, 이 창이 바뀌었는지)."""
    for _ in range(TRIES):
        wait(0.25)
        if _new_pages(context, before_pages) or not _alive(page) or signature(page) != before_sig:
            break
    wait(SETTLE)
    return _new_pages(context, before_pages), _alive(page) and signature(page) != before_sig


def _close(pages: list) -> None:
    for page in pages:
        try:
            if _alive(page):
                page.close()               # 창 닫기 — ERP 의 [닫기] 단추가 아니다
        except Exception:  # noqa: BLE001
            pass


class _Run:
    def __init__(self, context, code: str, log, wait, snap: Snap, should_stop):
        self.context, self.code, self.log, self.wait, self._snap, self.should_stop = context, code, log, wait, snap, should_stop
        self.report = Report(code=code, name=card.REQ_DIV_NAMES.get(code, ""))

    def snap(self, what: str, pages: list, keep_frame=None) -> None:
        if self.report.captures >= MAX_SNAPS:
            return
        if self._snap(f"({self.code}) {self.report.name} · {what}", pages, keep_frame):
            self.report.captures += 1

    def step(self, text: str) -> None:
        self.report.steps.append(text)
        self.log("증빙 창 자동 탐색: " + text)

    def stopped(self) -> bool:
        return bool(self.should_stop and self.should_stop())

    # ── 창 안 ──────────────────────────────────────────────────────────
    def targets(self, page) -> dict:
        out = {"search": [], "register": [], "rowadd": []}
        for fr in _frames(page):
            found = _evaluate(fr, TARGETS_JS) or {}
            for key in out:
                out[key] += list(found.get(key) or [])
        return out

    def push(self, page, kind: str, what: str) -> tuple[list, bool, bool]:
        """창(page) 안의 kind 단추를 하나 누르고 남긴다. (새 창들, 이 창이 바뀌었는지, 눌렀는지)."""
        before_pages, before_sig = list(self.context.pages), signature(page)
        for fr in _frames(page):
            done = _evaluate(fr, CLICK_TARGET_JS, kind) or {}
            if done.get("ok"):
                break
        else:
            return [], False, False
        new, changed = _settled(self.context, page, before_pages, before_sig, self.wait)
        label = KIND_NAMES[kind] + (f" '{done.get('what')}'" if done.get("what") else "")
        if new:
            self.step(f"{what}에서 {label} → 새 창 {len(new)}개")
            self.snap(f"{what} {label} 을 누른 뒤 뜬 창", new)
        elif _alive(page):
            self.step(f"{what}에서 {label} → " + ("창 모양이 바뀜" if changed else "모양 그대로(결과 없음일 수 있음)"))
            self.snap(f"{what} {label} 을 누른 뒤", [page])
        else:
            self.step(f"{what}에서 {label} → 창이 닫힘")
        return new, changed, True

    def explore_window(self, page, what: str, depth: int = 0, first: bool = True) -> None:
        """창 하나 — 처음 모양 → [검색] → [등록] → [행 추가]. 각 단계 뒤 남긴다.
        [검색] · [행 추가] 로 새 창이 뜨면(학회 찾기 창 · 사람 찾기 창) 그 창도 같은 차례로 한 단계 더 들어가 본다(MAX_DEPTH 까지).
        [등록] 으로 뜬 창(학회 등록 칸)은 남기기만 하고 그 안에서는 아무것도 누르지 않는다 — 그 창의 [등록] · [저장] 은 저장이다."""
        if first:
            self.snap(f"{what} — 처음", [page])
        found = self.targets(page)
        self.step(f"{what}: 눌러 볼 단추 — " + " · ".join(f"{KIND_NAMES[k]} {len(v)}개" for k, v in found.items())
                  + (" (" + ", ".join(sum(found.values(), [])[:6]) + ")" if any(found.values()) else ""))
        for kind in ("search", "register", "rowadd"):
            if self.stopped() or not _alive(page) or not found.get(kind):
                continue
            new, changed, pressed = self.push(page, kind, what)
            if not pressed:
                continue
            if kind != "register" and depth < MAX_DEPTH:
                for window in new:
                    if _alive(window) and not self.stopped():
                        self.explore_window(window, f"{what} › {KIND_NAMES[kind]} 창", depth + 1, first=False)
            _close(new)                                    # 뜬 창은 읽은 뒤 닫는다
            if kind == "register" and changed and not new:
                # 같은 창이 등록 칸으로 바뀌었다 — 그 안에는 저장 단추뿐일 수 있어 여기서 멈춘다
                self.step(f"{what}: 같은 창이 등록 칸으로 바뀌어 그 창의 탐색은 여기까지")
                return
            if kind == "search" and changed:
                found = self.targets(page)                 # 결과가 그려진 뒤 — [등록] · [행 추가] 가 새로 보일 수 있다

    # ── 작성 화면 ─────────────────────────────────────────────────────
    def choose_category(self, frame) -> str:
        """청구구분 (code) 가 살아나는 비목을 찾아 그 라디오를 켠다. 고른 비목(못 고르면 '')."""
        why = ""
        for option in category_order(list(_evaluate(frame, OPTIONS_JS) or [])):
            done = card_erp._set(frame, "select", "PAY_EXP_CD", option)
            if not done.get("ok"):
                why = f"비목 '{option}': {done.get('why', '')}"
                continue
            for _ in range(8):
                if (_evaluate(frame, card_erp.REQ_DIV_JS) or {}).get("enabled"):
                    break
                self.wait(0.25)
            hit = _evaluate(frame, card_erp.REQ_DIV_CLICK_JS, self.code) or {}
            if hit.get("ok"):
                self.wait(0.8)
                return option
            why = str(hit.get("why") or "")
            if "없음" in why:
                break                                       # 이 화면에 그 청구구분이 아예 없다
        self.report.stopped = f"청구구분 ({self.code}) 를 고르지 못했습니다" + (f" — {why}" if why else "")
        return ""

    def pick_payment(self, frame) -> bool:
        """미청구 카드내역에서 남은 금액이 있는 결제 건 하나를 고른다(증빙 창이 결제 건 없이 안 열릴 때만). 저장하지 않는다."""
        import datetime as dt
        today = dt.date.today()
        searched, why = card_erp.search(frame, today - dt.timedelta(days=120), today, self.log, self.wait)
        payments = card_erp.read_payments(frame, self.wait) if searched else []
        usable = [p for p in payments if p.index >= 0 and (p.balance is None or p.balance > 0)]
        if not usable:
            self.step("미청구 카드내역에 고를 결제 건이 없음" + (f" ({why})" if why else ""))
            return False
        done, why = card_erp.pick_row(frame, usable[0].index, self.wait)
        if done:
            self.wait(1.0)
            self.step(f"결제 건 하나를 골랐습니다(미청구 {len(usable)}건 중 첫째 — 저장하지 않음)")
        else:
            self.step("결제 건을 고르지 못함: " + why)
        return done

    def open_evidence(self, page, frame, button: dict) -> tuple[object, list, bool]:
        """증빙 단추를 눌러 뜬 창. (창 또는 None, 그 밖에 뜬 창들, 작성 화면 모양이 바뀌었는지).
        ERP 가 이름 붙은 창(window.open 의 둘째 값)을 다시 쓰면 새 창 없이 이미 열린 창의 내용만 바뀐다 — 그 창도 뜬 창으로 본다."""
        before_pages, before_sig = list(self.context.pages), signature(page)
        others = {p: signature(p) for p in before_pages if p is not page and _alive(p)}
        done = _evaluate(frame, CLICK_EVIDENCE_JS, button["id"]) or {}
        if not done.get("ok"):
            self.step(f"증빙 {button.get('text') or button['id']} 을 누르지 못함: {done.get('why', '')}")
            return None, [], False
        new, changed = _settled(self.context, page, before_pages, before_sig, self.wait)
        if not new:
            new = [p for p, sig in others.items() if _alive(p) and signature(p) != sig]
        return (new[0] if new else None), new[1:], changed


def run(context, code: str, find_form: Callable[[], tuple], log: Callable[[str], None], wait: Callable[[float], None],
        snap: Snap, should_stop: Callable[[], bool] | None = None) -> Report:
    """새 카드청구 화면이 앞에 떠 있을 때 부른다(find_form → (창, 프레임)). 남긴 화면 수 · 한 일 · 멈춘 까닭."""
    run_ = _Run(context, str(code), log, wait, snap, should_stop)
    report = run_.report
    start_pages = list(context.pages)
    page, frame = find_form()
    if frame is None:
        report.stopped = "카드청구 작성 화면을 찾지 못했습니다"
        return report
    try:
        category = run_.choose_category(frame)
        if not category:
            run_.snap("청구구분을 고르지 못한 작성 화면", [page], card_erp._matches)
            return report
        run_.step(f"비목 '{category}' · 청구구분 ({code}) {report.name} 를 골랐습니다")
        run_.snap(f"청구구분 ({code}) 를 고른 작성 화면", [page], card_erp._matches)
        buttons = [b for b in (_evaluate(frame, EVIDENCE_LIST_JS, list(EVIDENCE_IDS)) or []) if not b.get("disabled")]
        if not buttons:
            report.stopped = f"청구구분 ({code}) 를 골라도 증빙 단추가 보이지 않습니다 — 이 청구구분은 증빙 창 없이 넣는 것일 수 있습니다"
            return report
        run_.step("보이는 증빙 단추: " + ", ".join(b.get("text") or b["id"] for b in buttons))
        picked = False
        for button in buttons:
            if run_.stopped():
                report.stopped = "멈춤 요청"
                break
            name = f"증빙 {button.get('text') or button['id']} 창"
            popup, extra, changed = run_.open_evidence(page, frame, button)
            if popup is None and not picked:
                # 결제 건을 먼저 골라야 열리는 창일 수 있다 — 고른 뒤 한 번 더
                run_.step(f"{name}이 뜨지 않아 결제 건을 고른 뒤 다시 눌러 봅니다")
                picked = True
                if run_.pick_payment(frame):
                    run_.snap("결제 건을 고른 작성 화면", [page], card_erp._matches)
                    popup, extra, changed = run_.open_evidence(page, frame, button)
            if popup is None:
                run_.step(f"{name}이 뜨지 않음" + (" — 작성 화면 모양이 바뀜(창 대신 같은 화면에 칸이 열렸을 수 있음)" if changed else ""))
                if changed:
                    run_.snap(f"{name} 단추를 누른 뒤 작성 화면", [page], card_erp._matches)
                continue
            run_.step(f"{name}이 떴습니다")
            if extra:
                run_.snap(f"{name}과 함께 뜬 창", extra)
            run_.explore_window(popup, name)
            _close([popup] + extra)
    finally:
        _close(_new_pages(context, start_pages))           # 앱이 연 창은 모두 닫는다 — 카드청구 화면은 저장하지 않은 채
    return report
