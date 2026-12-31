"""증빙 다운로드 — 받는 중 [이 건 넘기기] · 표에서 고른 결의서 '앞으로 받지 않기'(담당자 2026-12-21).

1. 받는 중 이 건 넘기기: 오래 걸리거나 멈춘 건을 그만 받고 다음 건부터. 넘긴 건은 '넘김' 으로 남고 다음 [받기] 에서 다시 받는다.
2. 이 결의서는 앞으로도 받지 않기: 표에서 고른 건을 받지 않는 결의서 목록에 넣어 다음부터 목록에 나오지 않게 — 그 결의서 하나만.

ERP 화면 조작(process)은 가짜로 바꿔 끼우고, erp.process_one 의 기다림은 실제 Chromium 의 모의 화면(결의서 목록 → 상세 → OZ 보고서 창)으로 본다.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

from claim_downloader import archive, erp, progress, purchase, session as session_mod, settings, skiplist
from claim_downloader.claims.skip import SKIP_CHOICE, SkipItem
from conftest import make_row
from test_session import _ok, _session


# ── 앞으로 받지 않기(skiplist.add_manual) ──────────────────────────────────
def test_manual_entry_leaves_out_only_that_resolution(isolated_home):
    """사람이 고른 결의서는 그 결의서 하나만 뺀다 — 결의서구분 통째로 빼기(kinds)에 세지 않는다. '청구' 가 든 구분이어도 넣는다(사람이 골랐다)."""
    picked = make_row(docNo="202408470003-20261008-1", seq="11", gubun="일반대체", cont="예산 대체")
    assert skiplist.add_manual(picked, "202408470003") == (True, "")
    assert skiplist.add_manual(picked, "202408470003") == (False, "이미 목록에 있음")
    claim = make_row(docNo="202408470003-20261009-2", seq="12", gubun="일반청구")
    assert skiplist.add_manual(claim, "202408470003")[0]
    items = skiplist.load()
    assert all(skiplist.is_manual(i) for i in items) and skiplist.kinds(items) == []
    # 같은 구분의 다른 결의서는 그대로 받는다
    other = make_row(docNo="202408470003-20261010-3", seq="13", gubun="일반대체")
    assert skiplist.kind_of(skiplist.kinds(items), other) == "" and not skiplist.matches(items, other)
    assert skiplist.matches(items, picked) and skiplist.matches(items, claim)
    # 청구서출력이 없어 받기가 넣은 것은 전처럼 구분 통째로
    assert skiplist.add(make_row(docNo="202408470003-20261011-4", seq="14", gubun="예산잔액조정"), "청구서출력 없음", "202408470003")[0]
    assert skiplist.kinds(skiplist.load()) == ["예산잔액조정"]
    # 다운로드 현황 — 까닭이 다르다
    done: set[str] = set()
    assert progress.claim_mark(picked, done)[1].startswith(skiplist.MANUAL_REASON)
    assert "청구서출력이 없어" in progress.claim_mark(make_row(docNo="202408470003-20261012-5", gubun="예산 잔액조정"), done)[1]
    # 목록 창에서 하나씩 뺀다
    assert skiplist.remove(skiplist.find(skiplist.load(), picked))
    assert not skiplist.matches(skiplist.load(), picked) and skiplist.matches(skiplist.load(), claim)
    assert not skiplist.remove({"docNo": "없는 것"})


def test_manual_entry_needs_something_to_recognise_it_by(isolated_home):
    ok, why = skiplist.add_manual(make_row(docNo="", seq=""), "")
    assert not ok and "알아볼 수 없음" in why
    assert skiplist.add_manual(make_row(docNo="", seq="7"), "202408470003")[0]         # 문서번호가 없으면 과제번호 + 결의번호로
    assert skiplist.matches(skiplist.load(), make_row(docNo="", seq="7"), "202408470003")


def test_chosen_resolution_is_not_opened_while_downloading(isolated_home, monkeypatch):
    """받는 중에 표에서 '앞으로 받지 않기' 로 고른 결의서는 그 건에 닿을 때 열지 않고 넘긴다."""
    calls = []

    def process(page, row, *rest):
        calls.append(row["docNo"])
        return _ok(page, row, *rest)

    s, logs, _ = _session(process, monkeypatch=monkeypatch)
    skiplist.add_manual(make_row(docNo="B", gubun="일반청구"), "")
    items = []
    summary = s.download([make_row(docNo="A"), make_row(docNo="B", gubun="일반청구"), make_row(docNo="C", gubun="일반청구")],
                         on_item=lambda *a: items.append(a))
    assert calls == ["A", "C"] and [r["docNo"] for r in summary.unwanted] == ["B"]
    assert (1, "unwanted", skiplist.MANUAL_REASON) in items
    assert any("받지 않기로 고른 결의서라 열지 않고 넘깁니다" in line for line in logs)
    assert skiplist.kinds(skiplist.load()) == []          # '일반청구' 구분을 통째로 빼지 않았다 — C 는 받았다


# ── 받는 중 이 건 넘기기(session.download) ─────────────────────────────────
def test_skip_while_downloading_moves_to_the_next_item(isolated_home, monkeypatch):
    """[이 건 넘기기] 를 누르면 받던 건은 '넘김' — 받은 기록에 적지 않아 다음 받기에서 다시 받고, 다음 건은 그대로 받는다."""
    s = None
    seen = []

    def process(page, row, out_root, name_format, wait_sec, log, should_skip=None):
        seen.append(row["docNo"])
        if row["docNo"] == "A":
            s.skip_request = 0                 # 화면에서 [이 건 넘기기](ui/worker.request_skip) — 받던 건 번호 0
            assert should_skip()
            raise SkipItem()                   # erp.process_one 이 기다리는 자리에서 일으키는 것
        assert not should_skip()
        return _ok(page, row, out_root, name_format, wait_sec, log)

    s, logs, asked = _session(process, monkeypatch=monkeypatch)
    items = []
    summary = s.download([make_row(docNo="A"), make_row(docNo="B")], on_item=lambda *a: items.append(a))
    assert seen == ["A", "B"] and asked == []
    assert [r["docNo"] for r in summary.skipped] == ["A"] and summary.ok == 1 and summary.failed == []
    assert (0, "skipped", progress.SKIPPED_TEXT) in items and (1, "done", "B.pdf") in items
    assert archive.load_done(settings.done_path()) == {"B"}
    assert any("↷ 넘김" in line for line in logs) and any("넘김 1건" in line for line in logs)
    # 다운로드 현황 — 다음 받기에서 받을 것(△)으로
    entry = progress._load()[progress.CLAIM][""]["A"]
    assert entry["claim"] == progress.MARK_WAIT and entry["detail"] == progress.SKIPPED_TEXT


def test_a_late_skip_does_not_skip_the_next_item(isolated_home, monkeypatch):
    """누르는 사이 받던 건이 끝나 다음 건으로 넘어갔으면 — 다음 건은 넘기지 않는다(번호로 넘긴다)."""
    s = None

    def process(page, row, out_root, name_format, wait_sec, log, should_skip=None):
        result = _ok(page, row, out_root, name_format, wait_sec, log)
        if row["docNo"] == "A":
            s.skip_request = 0                 # A 를 다 받은 뒤에 눌렀다
        else:
            assert not should_skip()
        return result

    s, _, _ = _session(process, monkeypatch=monkeypatch)
    summary = s.download([make_row(docNo="A"), make_row(docNo="B")])
    assert summary.ok == 2 and summary.skipped == []


def test_skip_from_the_relogin_banner_does_not_retry_the_same_item(isolated_home, monkeypatch):
    """상세화면이 멈춰 다시 로그인을 물을 때 띠의 [이 건 넘기기 · 다음 건 먼저] — 같은 건을 다시 하지 않고 다음 건부터."""
    s = None
    calls = []

    def flaky(page, row, *rest):
        calls.append(row["docNo"])
        if row["docNo"] == "A":
            raise TimeoutError("상세화면(청구서출력)이 안 뜸")
        return _ok(page, row, *rest)

    asked = []

    def ask(message):
        asked.append(message)
        s.skip_request = 0                     # ui/pages/download._skip_from_banner — request_skip 뒤 answer_relogin(True)
        return True

    s, _, _ = _session(flaky, monkeypatch=monkeypatch)
    s.ask_relogin = ask
    items = []
    summary = s.download([make_row(docNo="A"), make_row(docNo="B")], on_item=lambda *a: items.append(a))
    assert calls == ["A", "B"] and len(asked) == 1 and SKIP_CHOICE in asked[0]
    assert [r["docNo"] for r in summary.skipped] == ["A"] and summary.ok == 1 and summary.failed == []
    assert (0, "skipped", progress.SKIPPED_TEXT) in items


def test_skip_pressed_while_a_freeze_was_waiting_is_honoured(isolated_home, monkeypatch):
    """기다리다 끊긴(Timeout) 사이 [이 건 넘기기] 를 눌렀으면 — ERP 를 새로 열어 다시 하지 않는다."""
    s = None

    def flaky(page, row, *rest):
        if row["docNo"] == "A":
            s.skip_request = 0
            raise TimeoutError("보고서 저장 단추가 안 뜸 (Timeout 360초)")
        return _ok(page, row, *rest)

    s, _, asked = _session(flaky, monkeypatch=monkeypatch)
    summary = s.download([make_row(docNo="A"), make_row(docNo="B")])
    assert asked == [] and s.page.gotos == 0
    assert [r["docNo"] for r in summary.skipped] == ["A"] and summary.ok == 1


def test_process_without_should_skip_still_works(isolated_home, monkeypatch):
    """화면 조작을 갈아 끼운 것이 should_skip 을 모르면 넘기지 않고 전처럼 부른다(session._takes)."""
    s, _, _ = _session(lambda page, row, *rest: _ok(page, row, *rest), monkeypatch=monkeypatch)
    assert s.download([make_row(docNo="A")]).ok == 1
    assert session_mod._takes(erp.process_one, "should_skip") and not session_mod._takes(lambda *a: None, "should_skip")


# ── 구매요청(계약) 서류도 넘긴다(purchase.run) ─────────────────────────────
def test_purchase_case_skip_stops_between_files_and_is_not_remembered(isolated_home, tmp_path):
    """구매 건은 파일과 파일 사이에서 그만둔다 — 받은 파일은 그대로, 받은 기록에는 적지 않아 다음 받기에서 다시 연다. 검사처리도 하지 않는다."""
    result = purchase.CaseResult("202606170005", "노트북", "202408470003", folder=str(tmp_path))
    saved = []
    calls = {"n": 0}

    def skip():
        calls["n"] += 1
        return calls["n"] > 1                  # 첫 파일을 받은 뒤 [이 건 넘기기]

    original = purchase._save
    purchase._save = lambda page, base, href, dest, log, frame=None: (saved.append(dest.name) or ("saved", 3))
    try:
        purchase._save_files(None, "", [{"name": "견적서.pdf", "href": "x"}, {"name": "규격서.pdf", "href": "y"}],
                             tmp_path, result, lambda m: None, should_skip=skip)
    finally:
        purchase._save = original
    assert saved == ["견적서.pdf"] and result.skipped and result.ok
    assert result.summary().startswith("넘김")
    summary = purchase.PurchaseSummary(cases=[result])
    assert summary.ok == 0 and summary.failed == [] and summary.skipped == [result]
    purchase.remember_done([result], tmp_path)
    assert result.req_no not in purchase.load_done()
    # 다운로드 현황 — 받을 것(△)으로
    progress.record_purchase_results([result])
    entry = progress._load()[progress.PURCHASE]["202408470003"]["202606170005"]
    assert entry["request"] == progress.MARK_WAIT and entry["inspect"] == progress.MARK_WAIT and entry["detail"] == progress.SKIPPED_TEXT


def test_purchase_run_reports_a_skipped_case(isolated_home, tmp_path, monkeypatch):
    """purchase.run — 넘긴 건은 '넘김' 으로 알리고 실패로 세지 않는다. 다음 건은 그대로 받는다."""
    targets = [purchase.as_target({"req_no": "202606170005", "req_dt": "2026-06-17", "title": "노트북", "prj_no": "202408470003"}),
               purchase.as_target({"req_no": "202606180001", "req_dt": "2026-06-18", "title": "모니터", "prj_no": "202408470003"})]
    monkeypatch.setattr(purchase, "open_list", lambda *a: (object(), ""))
    monkeypatch.setattr(purchase, "ensure_range", lambda *a, **k: (True, ""))
    monkeypatch.setattr(purchase, "free_space", lambda *a: None)
    monkeypatch.setattr(purchase, "inspect_cases", lambda *a, **k: None)
    skip_for = {0}

    def receive(context, page, frame, target, out_root, log, wait, should_skip=None):
        result = purchase.CaseResult(target["req_no"], target["cont"], target["project"], folder=str(tmp_path))
        result.skipped = bool(should_skip and should_skip())
        return result, frame

    monkeypatch.setattr(purchase, "receive_case", receive)
    notes = []
    summary = purchase.run(None, None, targets, str(tmp_path), lambda m: None, lambda s: None,
                           lambda i, st, d: notes.append((i, st)), should_skip=lambda i: i in skip_for)
    assert [c.req_no for c in summary.skipped] == ["202606170005"] and summary.failed == []
    assert (0, "skipped") in notes and (1, "done") in notes


# ── erp.process_one — 실제 Chromium 의 모의 화면 ─────────────────────────────
DOC = "산학-20261008-0001"


def _routes(config: dict):
    filler = "청구서 상세 내용입니다. " * 20
    grid = f"""<html><body>
<div class="jgrid-viewport" style="height:300px;overflow:auto">
 <div class="jgrid-row" r="0"><input type="checkbox"><span class="k_ROW_NO">1</span><span class="k_REQ_DOC_NO">101</span>
  <span class="k_DOC_NO" title="{DOC}">{DOC}</span></div>
</div>
<button id="btnDetail" onclick="if(window.DETAIL) location.href='http://erp.test/detail.html'">상세조회/변경</button>
<script>window.DETAIL = {str(config['detail']).lower()};</script>
</body></html>"""
    detail = f"""<html><body><p>{filler} 문서번호 {DOC} 입금처 가나</p>
<span onclick="window.open('http://erp.test/oz.html','oz')">청구서출력</span>
<a href="#" onclick="location.href='http://erp.test/grid.html';return false;">목록</a></body></html>"""
    oz = """<html><body><script>
setTimeout(() => { const b = document.createElement('input'); b.type = 'button'; b.className = 'btnSAVEAS'; b.value = '저장';
  b.onclick = () => { const d = document.createElement('div'); d.className = 'ozbasedlg';
    d.innerHTML = '<select><option value="1">x</option><option value="3">pdf</option></select><button>확인</button>';
    document.body.appendChild(d);
    d.querySelector('button').onclick = () => { const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob(['%PDF-1.4\\n%test\\n'], {type: 'application/pdf'})); a.download = 'r.pdf';
      document.body.appendChild(a); a.click(); }; };
  document.body.appendChild(b); }, DELAY);
</script></body></html>""".replace("DELAY", str(config["report_ms"]))
    pages = {"/main.html": '<html><body><iframe src="http://erp.test/grid.html" style="width:900px;height:500px"></iframe></body></html>',
             "/grid.html": grid, "/detail.html": detail, "/oz.html": oz}

    def handle(route):
        path = "/" + route.request.url.split("erp.test/", 1)[1].split("?", 1)[0]
        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=pages.get(path, "<html></html>"))
    return handle


def _run_mock(tmp_path, config: dict, should_skip):
    import os
    sync_api = pytest.importorskip("playwright.sync_api")
    out = tmp_path / "out"
    out.mkdir()
    try:
        with sync_api.sync_playwright() as p:
            path = "/opt/pw-browsers/chromium"
            browser = p.chromium.launch(executable_path=path if os.path.exists(path) else None)
            context = browser.new_context(accept_downloads=True)
            context.route("http://erp.test/**", _routes(config))
            page = context.new_page()
            page.goto("http://erp.test/main.html")
            for _ in range(40):
                if erp.grid_frame(page):
                    break
                page.wait_for_timeout(250)
            row = make_row(docNo=DOC, seq="101", no="1")
            started = time.time()
            outcome: dict = {}
            try:
                outcome["result"] = erp.process_one(page, row, str(out), "date_code", 0, lambda m: None,
                                                    should_skip=lambda: should_skip(context))
            except SkipItem:
                outcome["skipped"] = True
            outcome["seconds"] = time.time() - started
            outcome["pages"] = len(context.pages)
            outcome["grid"] = erp.grid_frame(page) is not None
            browser.close()
    except Exception as error:  # noqa: BLE001 — 브라우저가 없는 곳(CI)
        if "Executable doesn't exist" in str(error) or "browser" in str(error).lower() and "launch" in str(error).lower():
            pytest.skip(f"브라우저 없음: {str(error).splitlines()[0][:80]}")
        raise
    outcome["files"] = sorted(str(f.relative_to(out)) for f in out.rglob("*") if f.is_file())
    return outcome


def test_report_waits_still_save_the_pdf(isolated_home, tmp_path):
    """기다림을 0.5초씩 나눠도(넘기기를 보려고) 보고서 저장은 전과 같다 — 저장 단추 → PDF 형식 → 받기 → '목록' 으로 돌아감."""
    outcome = _run_mock(tmp_path, {"detail": True, "report_ms": 400}, lambda context: False)
    assert "result" in outcome, outcome
    _code, dest = outcome["result"]
    assert Path(dest).read_bytes().startswith(b"%PDF-") and outcome["grid"] and outcome["pages"] == 1
    assert len(outcome["files"]) == 1


def test_skip_while_the_report_is_being_made(isolated_home, tmp_path):
    """보고서를 만드는 동안(저장 단추가 아직 안 뜸) [이 건 넘기기] — 보고서 창을 닫고 '목록' 으로 돌아가 SkipItem. 파일은 쓰지 않는다.
    전에는 wait_for_selector 가 6분까지 이 스레드를 묶었다."""
    outcome = _run_mock(tmp_path, {"detail": True, "report_ms": 120000},
                        lambda context: any("oz.html" in pg.url for pg in context.pages))
    assert outcome.get("skipped") and outcome["seconds"] < 20, outcome
    assert outcome["pages"] == 1 and outcome["grid"] and outcome["files"] == []


def test_skip_while_the_detail_screen_does_not_come(isolated_home, tmp_path):
    """상세화면이 안 뜨는 동안 — 60초를 다 기다리지 않고 넘긴다."""
    clock = {"start": None}

    def later(context):
        clock["start"] = clock["start"] or time.time()
        return time.time() - clock["start"] > 2
    outcome = _run_mock(tmp_path, {"detail": False, "report_ms": 0}, later)
    assert outcome.get("skipped") and outcome["seconds"] < 15, outcome
    assert outcome["grid"] and outcome["files"] == []


# ── 받기 화면 ─────────────────────────────────────────────────────────────
def _claim(no: str, doc: str, gubun: str = "일반대체") -> dict:
    return {"no": no, "seq": no, "project": "202408470003", "cont": f"내용 {no}", "amt": "1000", "expDt": "2026-10-01",
            "docNo": doc, "gubun": gubun, "state": "승인"}


def test_download_screen_skip_button_and_unwanted_rows(tmp_path, monkeypatch):
    from test_download_words import _page, _purchase_target
    from test_log_button import _close, _qt_app
    _qt_app()
    from claim_downloader.session import RunSummary
    from claim_downloader.targets import Selection
    from claim_downloader.ui.pages import download as download_page

    page = _page(tmp_path, claims=True, purchases=True)
    asked_skip, answered = [], []
    monkeypatch.setattr(page.worker, "request_skip", lambda i: asked_skip.append(i))
    monkeypatch.setattr(page.worker, "answer_relogin", lambda ok: answered.append(ok))
    monkeypatch.setattr(page.worker, "download", lambda targets, project="": None)
    monkeypatch.setattr(download_page.QMessageBox, "question", lambda *a, **k: download_page.QMessageBox.Yes)
    try:
        page._on_listed(Selection(targets=[_claim("1", "D-1"), _claim("2", "D-2", "일반청구"), _claim("3", "D-3"), _purchase_target("4")]))
        # 앞으로 받지 않기 — 고른 청구서 줄만(구매 줄 · 받는 중 줄은 아님)
        page.table.selectRow(2)
        page._sync_buttons()
        assert page.unwant_button.isVisible() or not page.isVisible()
        assert page.unwant_button.isEnabled()
        page._mark_unwanted()
        assert page._status[2] == "unwanted" and skiplist.matches(skiplist.load(), _claim("3", "D-3"))
        assert skiplist.kinds(skiplist.load()) == [] and "받지 않기로 한 1건" in page.counts.text()
        page.table.selectRow(3)                       # 구매 줄
        assert page._unwantable(page._picked_rows()) == []
        # 받는 중 — 지금 받는 건을 넘긴다
        page._busy = True
        page._download(limit=0)
        assert page._running_rows == [0, 1, 3]
        page._on_item(0, "running", "")
        page._sync_buttons()
        assert page.skip_button.isEnabled()
        page._skip_current()
        assert asked_skip == [0] and not page.skip_button.isEnabled()      # 같은 건을 두 번 넘기지 않는다
        page._on_item(0, "skipped", progress.SKIPPED_TEXT)
        assert page._status[0] == "skipped" and page._run_skipped == 1 and "넘김 1건" in page.progress.text()
        page._on_item(1, "running", "")
        assert page.skip_button.isEnabled()                                # 다음 건은 다시 넘길 수 있다
        # 다시 로그인 띠 — 물음에 [이 건 넘기기] 가 들 때만 그 단추
        page._on_item(1, "retry", "ERP 를 새로 여는 중")
        page._on_relogin("상세화면이 멈춰 ERP 를 새로 열었습니다." + session_mod.DOWNLOAD_SKIP_NOTE)
        assert not page.skip_banner_button.isHidden()
        page._skip_from_banner()
        assert asked_skip == [0, 1] and answered == [True] and page.banner.isHidden()
        page._on_relogin("ERP 에 일반청구 작성 화면이 열려 있습니다.")
        assert page.skip_banner_button.isHidden()
        page._on_item(1, "skipped", progress.SKIPPED_TEXT)
        page._busy = False
        page._on_finished(RunSummary(ok=1, skipped=[_claim("1", "D-1"), _claim("2", "D-2")]))
        assert "넘김 2건" in page._guide
        # 넘긴 건은 남은 대상 — 다음 [받기] 에서 다시
        assert {0, 1} <= set(page._remaining()) and 2 not in page._remaining()
        # 받지 않는 결의서 창에서 하나씩 뺀다
        captured = {}
        monkeypatch.setattr(download_page, "show_report", lambda parent, **kw: captured.update(kw) or False)
        page._show_unwanted()
        assert captured["rows"][0].cells[0] == "받지 않기로 고름" and captured["edit_text"] == "고른 결의서 목록에서 빼기"
        fresh = captured["on_edit"](0)
        assert fresh.status == "목록에서 뺌" and skiplist.load() == []
    finally:
        _close(page)


def test_download_screen_keeps_not_received_documents_in_the_table(tmp_path, monkeypatch):
    """담당자 2026-12-22 "반납요구서, 간접비 징수 등 … 목록에서 삭제하지 말고 그냥 다운받지 않았다고 표시" — 받을 건 뒤에 '받지 않음' 줄로
    까닭과 함께 남고, [받기] · 건수 · 앞으로 받지 않기 · 남은 건에는 들지 않는다."""
    from test_download_words import _page
    from test_log_button import _close, _qt_app
    _qt_app()
    from claim_downloader.targets import Selection
    from claim_downloader.ui.pages import download as download_page

    page = _page(tmp_path, claims=True, purchases=False)
    sent = []
    monkeypatch.setattr(page.worker, "download", lambda targets, project="": sent.append([t["no"] for t in targets]))
    monkeypatch.setattr(download_page.QMessageBox, "question", lambda *a, **k: download_page.QMessageBox.Yes)
    returned = dict(_claim("8", "D-8", "반납요구"), why="결의서구분 '반납요구' — 반납 · 자금대체는 받지 않음")
    levy = dict(_claim("9", "D-9", "징수결의"), expDt="", why="지출예정일 없음 — 받지 않음")
    try:
        page._on_listed(Selection(targets=[_claim("1", "D-1"), _claim("2", "D-2")], skipped=3, unwanted=[returned, levy]))
        assert page.table.rowCount() == 4 and page._status == ["waiting", "waiting", "unwanted", "unwanted"]
        assert page.table.item(2, download_page.COL_STATUS).text() == "받지 않음"
        assert "반납" in page.table.item(2, download_page.COL_FILE).text() and "지출예정일" in page.table.item(3, download_page.COL_FILE).text()
        assert page.counts.text() == "받을 청구서 2건 · 받지 않음 2건(표에 남김) · 이미 받아 둔 3건 제외"
        assert page._remaining() == [0, 1]
        page.table.selectRow(2)
        assert page._unwantable(page._picked_rows()) == []                 # 이미 '받지 않음' 인 줄은 고를 수 없다
        page._download(limit=0)
        assert sent == [["1", "2"]] and page._running_rows == [0, 1]
        # 받을 건이 없어도 받지 않는 결의서는 표에 보인다
        page._busy = False
        page._on_listed(Selection(targets=[], skipped=3, unwanted=[returned]))
        assert page.table.rowCount() == 1 and page.list_stack.currentIndex() == 1
        assert page.counts.text() == "받을 청구서 0건 · 받지 않음 1건(표에 남김) · 이미 받아 둔 3건 제외"
        assert "받지 않는 결의서 1건은 표에 '받지 않음' 으로" in page._guide and page._remaining() == []
    finally:
        _close(page)
