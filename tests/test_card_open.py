"""카드청구 화면을 앱이 못 띄웠을 때 — 한 번 더 해 보고, 노란 띠에 까닭을 보이고, [계속] 만 눌러도 앱이 다시 띄워 본다(2026-12-15).

담당자: 로그인만 하면 앱이 [카드청구] 로 들어갔는데 이번에는 '카드청구 작성 화면이 없습니다' 띠만 떴다 — "지금 왜 이렇게 된거죠".
띠에 까닭이 없어 무엇이 막혔는지 알 수 없었다."""
from __future__ import annotations

from claim_downloader import navigate
from claim_downloader import session as session_mod
from claim_downloader.claims import card, card_erp


class _Settings:
    auto_new_sheet = True
    project_no = "202408470003"


def _session(monkeypatch):
    s = object.__new__(session_mod.ErpSession)
    logs: list[str] = []
    s.log = logs.append
    s._wait = lambda _s: None
    s.hands_on = False

    class Page:
        context = object()

        def on(self, *_a):
            pass

        def remove_listener(self, *_a):
            pass

        def wait_for_timeout(self, _ms):
            pass

    s.page = Page()
    s._load_settings = lambda: _Settings()
    s.go_to_claims = lambda project: (True, "목록까지 왔습니다")
    monkeypatch.setattr(session_mod.ErpSession, "browser_open", property(lambda self: True))
    return s, logs


def test_the_app_tries_once_more_after_bringing_the_list_to_front(monkeypatch):
    s, logs = _session(monkeypatch)
    tries = []
    shown = []
    monkeypatch.setattr(navigate, "logged_out", lambda c: False)
    monkeypatch.setattr(navigate, "list_frame", lambda c, p="": object())
    monkeypatch.setattr(navigate, "show_list", lambda c, p, log, wait: shown.append(p) or (object(), ""))
    frame = object()

    def fake_open(context, log, wait, project, replace_empty=False):
        tries.append(project)
        if len(tries) == 1:
            return False, "[카드청구] 를 눌렀지만 25초 안에 새 카드청구 화면이 뜨지 않았습니다", None
        return True, "새 카드청구서", frame

    monkeypatch.setattr(navigate, "open_card_sheet", fake_open)
    monkeypatch.setattr(card_erp, "wait_for_card_form", lambda c, w, tries=12: ("page", frame))
    page, got, note = s._fresh_card_sheet(None, None, "202408470003")
    assert got is frame and note == "" and len(tries) == 2 and shown == ["202408470003"]
    assert any("한 번 더" not in line and "뜨지 않았습니다" in line for line in logs)


def test_a_typed_screen_is_not_tried_again_and_logged_out_says_so(monkeypatch):
    s, logs = _session(monkeypatch)
    tries = []
    monkeypatch.setattr(navigate, "logged_out", lambda c: False)
    monkeypatch.setattr(navigate, "list_frame", lambda c, p="": object())
    monkeypatch.setattr(navigate, "show_list", lambda c, p, log, wait: (object(), ""))
    monkeypatch.setattr(navigate, "open_card_sheet",
                        lambda *a, **k: tries.append(1) or (False, "카드청구 화면에 저장하지 않은 입력(청구액)이 있어 새 카드청구 화면을 띄우지 않았습니다", None))
    _page, got, note = s._fresh_card_sheet(None, None, "202408470003")
    assert got is None and len(tries) == 1 and "저장하지 않은 입력" in note
    # 로그인 화면이면 누르지 않고 '로그인하세요'
    monkeypatch.setattr(navigate, "logged_out", lambda c: True)
    tries.clear()
    _page, got, note = s._fresh_card_sheet(None, None, "202408470003")
    assert got is None and not tries and "로그인돼 있지 않습니다" in note


def _sheet():
    item = card.CardItem(folder="a", name="가", code="03", amount=10000)
    return card.CardJob(folder="f", sheets=[card.CardSheet("03", None, None, items=[item])])


def test_the_band_shows_why_and_continue_alone_lets_the_app_try_again(monkeypatch):
    s, logs = _session(monkeypatch)
    job = _sheet()
    asked = []
    frame = object()
    found = {"n": 0}
    monkeypatch.setattr(s, "card_members", lambda j, p="": [], raising=False)
    monkeypatch.setattr(s, "_duplicate_check", lambda *a, **k: "", raising=False)
    monkeypatch.setattr(navigate, "logged_out", lambda c: False)
    monkeypatch.setattr(navigate, "list_frame", lambda c, p="": object())
    monkeypatch.setattr(navigate, "frame_project", lambda f: "202408470003")
    monkeypatch.setattr(card_erp, "wait_for_card_form", lambda c, w, tries=12: (None, None))

    def fresh(page, frm, project):
        found["n"] += 1
        if found["n"] == 1:
            return None, None, "결의서 목록(과제정보 → 청구서)이 열려 있지 않아 카드청구 화면을 띄우지 못했습니다"
        return s.page, frame, ""

    monkeypatch.setattr(s, "_fresh_card_sheet", fresh, raising=False)
    ran = []
    monkeypatch.setattr(card_erp, "run", lambda page, frm, *a, **k: ran.append(frm) or card_erp.CardReport(dry_run=False))
    monkeypatch.setattr(s, "watch_screens", lambda *_a: None, raising=False)
    s.should_stop = lambda: False
    s.fill_card(job, 0, dry_run=False, ask=lambda m: asked.append(m) or True, project_no="202408470003")
    # 띠에 못 띄운 까닭 · '그냥 [계속]' 안내 — [계속] 하자 앱이 다시 띄워 넣기로 갔다
    assert len(asked) == 1 and "결의서 목록(과제정보 → 청구서)이 열려 있지 않아" in asked[0] and "그냥 [계속]" in asked[0]
    assert ran == [frame] and found["n"] == 2


def _typed_screen(monkeypatch, s, frame, link, owners):
    """새 카드청구 화면에 사람이 하던 줄(저장하지 않은 입력 · 붙은 증빙)이 남아 있어 앱이 [카드청구] 를 못 누른 때."""
    monkeypatch.setattr(s, "card_members", lambda j, p="": [], raising=False)
    monkeypatch.setattr(s, "_duplicate_check", lambda *a, **k: "", raising=False)
    monkeypatch.setattr(navigate, "frame_project", lambda f: "202408470003")
    monkeypatch.setattr(card_erp, "wait_for_card_form", lambda c, w, tries=12: (s.page, frame))
    monkeypatch.setattr(card_erp, "_link", lambda f, element_id: link)
    monkeypatch.setattr(card_erp, "sheet_owner", lambda f, sheet, summary: owners.pop(0) if owners else (True, "새 카드청구서"))
    monkeypatch.setattr(s, "watch_screens", lambda *_a: None, raising=False)
    s.should_stop = lambda: False


def test_a_leftover_line_on_the_new_card_screen_is_asked_once_and_stop_stops(monkeypatch):
    s, logs = _session(monkeypatch)
    frame, asked, ran = object(), [], []
    _typed_screen(monkeypatch, s, frame, "회의일자:20261120 회의장소:가나", [(True, "새 카드청구서")])
    monkeypatch.setattr(s, "_fresh_card_sheet",
                        lambda page, frm, project: (page, frm, "카드청구 화면에 저장하지 않은 입력(청구액 · 청구내역)이 있어 새 카드청구 화면을 띄우지 않았습니다"),
                        raising=False)
    monkeypatch.setattr(card_erp, "run", lambda page, frm, *a, **k: ran.append(frm) or card_erp.CardReport(dry_run=False))
    report = s.fill_card(_sheet(), 0, dry_run=False, ask=lambda m: asked.append(m) or False, project_no="202408470003")
    assert len(asked) == 1 and "[저장] 하지 않은 줄" in asked[0] and not ran
    assert "[저장] 하지 않은 줄이 있어 멈춤" in report.blocked


def test_after_the_person_saves_that_line_the_app_opens_a_fresh_card_screen(monkeypatch):
    s, logs = _session(monkeypatch)
    frame, fresh_frame, ran, calls = object(), object(), [], []
    _typed_screen(monkeypatch, s, frame, "회의일자:20261120",
                  [(True, "새 카드청구서"), (False, "카드청구 화면이 이미 저장된 다른 청구서입니다")])

    def fresh(page, frm, project):
        calls.append(frm)
        if len(calls) == 1:
            return page, frm, "카드청구 화면에 저장하지 않은 입력(청구액 · 청구내역)이 있어 새 카드청구 화면을 띄우지 않았습니다"
        return page, fresh_frame, ""

    monkeypatch.setattr(s, "_fresh_card_sheet", fresh, raising=False)
    monkeypatch.setattr(card_erp, "run", lambda page, frm, *a, **k: ran.append(frm) or card_erp.CardReport(dry_run=False))
    s.fill_card(_sheet(), 0, dry_run=False, ask=lambda m: True, project_no="202408470003")
    assert len(calls) == 2 and ran == [fresh_frame]
