"""미실측 창 화면 구조 저절로 남기기(screen_watch.py · session.watch_screens · screen_watch_tick) · 로그 보내기에 싣기(log_send).

담당자 2026-12-14: "(97) 학회참가 … 증빙에서 등록을 클릭해서 등록된 행사(학회)가 있는지 검색 …" → "화면저장코드가 없으면은 브라우저 로그인해줄테니깐
알아서 탐색해주세요". 카드청구가 미실측 증빙 창을 노란 띠로 넘기는 동안 앱이 ERP 팝업의 화면 구조를 바뀔 때마다 남기고, [로그 보내기] 가 함께 보낸다.
가짜 ERP 주소(knu-icf…)를 가로채 실제 Chromium 으로 본다. 실명 · 실제 화면은 없다.
"""
from __future__ import annotations

import io
import json
import os

import pytest

from claim_downloader import log_send, parking_sheet, screen_watch, settings
from claim_downloader.session import ErpSession

ERP = "https://knu-icf.kangwon.ac.kr"
CARD_FORM = ("<input id=PROC_TYP_CD value=P11><a id=btn_cardList>조회</a><input id=REQ_PTCL value=''>"
             "<a id=REQ_DIV_LNK>학회명:가나 학술대회</a>")
POPUP = "<h3 class=pop_tit>행사조회</h3><input id=EVENT_NM><a id=btn_search>검색</a><table><tr><th>행사명</th></tr></table>"


class FakeOpener:
    def __init__(self, answer):
        self.answer = answer
        self.bodies: list[dict] = []

    def __call__(self, request, timeout=0):
        self.bodies.append(json.loads(request.data.decode("utf-8")))
        return io.BytesIO(json.dumps(self.answer, ensure_ascii=False).encode("utf-8"))


def test_watch_waits_for_a_steady_new_screen_and_stops_at_the_limit():
    watch = screen_watch.Watch("시험")
    assert not watch.ready(("a",))            # 처음 본 모양 — 불러오는 중일 수 있다
    assert watch.ready(("a",))                # 1초 뒤에도 그대로 → 남길 차례
    watch.done(("a",))
    assert not watch.ready(("a",)) and not watch.ready(("a",))      # 이미 남긴 모양
    assert not watch.ready(("b",)) and watch.ready(("b",))
    watch.count = screen_watch.MAX_CAPTURES
    assert not watch.ready(("c",)) and not watch.ready(("c",))


def test_save_stops_when_too_much_is_unsent():
    assert screen_watch.save("COSS 업무데스크 화면 구조 하나") and screen_watch.count() == 1
    screen_watch.auto_path().write_text("x" * (screen_watch.FILE_LIMIT + 10), encoding="utf-8")
    assert not screen_watch.save("COSS 업무데스크 화면 구조 둘")
    screen_watch.clear()
    assert screen_watch.pending_text() == ""


def test_session_captures_popups_as_they_change_and_log_send_carries_them():
    sync_api = pytest.importorskip("playwright.sync_api")
    logs: list[str] = []
    try:
        with sync_api.sync_playwright() as p:
            path = "/opt/pw-browsers/chromium"
            browser = p.chromium.launch(executable_path=path if os.path.exists(path) else None)
            context = browser.new_context()
            context.route(ERP + "/**", lambda route: route.fulfill(
                content_type="text/html; charset=utf-8",
                body="<html><body>" + (POPUP if "rcomm_9999" in route.request.url else CARD_FORM) + "</body></html>"))
            main = context.new_page()
            main.goto(ERP + "/rderp_layoutMain.act")
            s = ErpSession(logs.append, lambda _m: False)
            s.browser, s.page, s._context = browser, main, context
            s.watch_screens("카드청구 (97) 학회참가 증빙 창 — 시험")
            s.screen_watch_tick()                                        # 팝업 없음
            with context.expect_page() as pop:
                main.evaluate("window.open('%s/rcomm_9999.act?x=1', 'p', 'width=500,height=400')" % ERP)
            popup = pop.value
            popup.wait_for_load_state()
            s.screen_watch_tick()
            assert screen_watch.count() == 0                            # 처음 본 모양은 기다린다
            s.screen_watch_tick()
            assert screen_watch.count() == 1
            s.screen_watch_tick()
            assert screen_watch.count() == 1                            # 그대로면 다시 남기지 않는다
            popup.evaluate("document.body.insertAdjacentHTML('beforeend', '<table><tr><td>가나 학술대회</td></tr><tr><td>다라 학회</td></tr></table>')")
            s.screen_watch_tick()
            s.screen_watch_tick()
            assert screen_watch.count() == 2                            # 검색 결과가 그려진 모양
            s.watch_screens("")                                         # 넘긴 뒤 — 작성 화면(붙은 증빙)도 한 번
            text = screen_watch.pending_text()
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "browserType.launch" in str(error):
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise
    assert screen_watch.count() == 3
    assert "rcomm_9999.act" in text and "EVENT_NM" in text and "REQ_DIV_LNK" in text
    assert "카드청구 (97) 학회참가 증빙 창" in text and "앱이 저절로 남김" in text
    assert "rderp_layoutMain" in text.split("작성 화면(넘긴 뒤)")[1]    # 마지막 것은 작성 화면 프레임
    assert settings.structure_book_path().read_text(encoding="utf-8").count("앱이 저절로 남김") == 3   # 늘 쓰던 모음에도
    assert any("화면 구조 저절로 남김" in line for line in logs) and any("3개 남김" in line for line in logs)

    # [로그 보내기] — 가린 기록 뒤에 붙여 보내고, 보내면 비운다
    settings.log_path().write_text("15:30:00 카드청구 시작\n", encoding="utf-8")
    opener = FakeOpener({"ok": True, "id": "20261214-1500-ab", "name": "시트", "url": "https://docs.google.com/x"})
    config = parking_sheet.Config(url="https://script.google.com/macros/s/abc/exec", token="tok", log_key="k" * 32)
    sent = log_send.send("일반청구", config=config, opener=opener)
    assert sent.ok
    joined = "".join(opener.bodies[0]["parts"])
    assert screen_watch.HEAD in joined and "EVENT_NM" in joined and "카드청구 시작" in joined
    assert screen_watch.pending_text() == ""


def test_failed_send_keeps_the_screens_for_next_time():
    screen_watch.save("COSS 업무데스크 화면 구조 (시험)")
    settings.log_path().write_text("15:30:00 기록\n", encoding="utf-8")
    config = parking_sheet.Config(url="https://script.google.com/macros/s/abc/exec", token="tok", log_key="k" * 32)
    sent = log_send.send("일반청구", config=config, opener=FakeOpener({"ok": False, "error": "토큰이 다릅니다"}))
    assert not sent.ok and screen_watch.HEAD in sent.text           # 못 보내면 복사할 글에 들어 있다
    assert screen_watch.count() == 1                                # 다음에 다시 보낸다


def test_card_erp_watches_while_handing_unmeasured_evidence_to_a_person():
    """card_erp 가 (97) · (85) · 그 밖의 증빙 창을 넘기는 동안 watch(이름) → 끝나면 watch('')."""
    from claim_downloader.claims import card, card_erp
    calls: list[str] = []
    with card_erp._watching(calls.append, "카드청구 (97) 학회참가 증빙 창 — 1021_(97)_가나"):
        calls.append("넘김")
    assert calls == ["카드청구 (97) 학회참가 증빙 창 — 1021_(97)_가나", "넘김", ""]

    class Frame:
        def __init__(self):
            self.linked = False

        def evaluate(self, js, *args):
            if js == card_erp.EVIDENCE_BUTTONS_JS:
                return True
            if js == card_erp.LINK_TEXT_JS:
                return "학회명:가나 학술대회" if self.linked else ""
            return None

    frame = Frame()
    asked: list[str] = []

    def ask(message):
        asked.append(message)
        frame.linked = True
        return True

    item = card.CardItem(folder="x", name="1021_(97)_가나 2026 등록비", req_div="97", title="가나 2026 등록비")
    item.conference = card.Conference(name="가나 2026", text="라마바_참가확인서.pdf")
    from claim_downloader.claims import participants as part_mod
    ok, why, needs = card_erp._conference_by_person(frame, item, ask, lambda _s: None, [part_mod.Member("라마바", "100001")])
    assert ok and needs and len(asked) == 1
    assert "학회명 '가나 2026'" in asked[0] and "참여인력만: 라마바(100001)" in asked[0] and "저절로 남깁니다" in asked[0]
