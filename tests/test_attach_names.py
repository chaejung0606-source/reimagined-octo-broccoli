"""첨부 파일 이름이 ERP 가 받아 준 것이 확인된 길이를 넘으면 줄인 사본으로 올리기 (attach.erp_name) · 파일등록 창이 [업로드] 를 거절하면 바로 돌아오기.
2026-12-14 실제: 115바이트 이름의 줄이 [저장] 에서 'Database 를 처리하던중 정의되지 않은 오류' 로 거절됐지만 담당자가 [저장] 을 다시 누르자
같은 이름 그대로 저장됐다 — 그 길이까지는 그대로 올린다. 이름 · 학번은 가짜다."""
from __future__ import annotations

import os
import tempfile

import pytest

from claim_downloader.claims import attach, form

# 실제 기록의 모양 그대로(이름 · 학번만 가짜) — 앞은 받아 준 것이 확인된 가장 긴 이름(CP949 115바이트), 뒤는 그보다 긴 이름(127바이트 — 모름)
ACCEPTED = "2026-447 [지원금 신청]근로장학금_2026학년도 2학기 TA근로 (2026년 11월분)(자료구조기초및활용)_(홍길동_202412345).pdf"
TOO_LONG = "2026-506 [지원금 신청]근로장학금_2026학년도 2학기 TA근로 (2026년 11월분)(데이터보안활용혁신융합진로설계)_(홍길동_202612345).pdf"


def test_names_the_erp_accepted_are_kept_and_longer_ones_are_shortened_keeping_who_and_which_course():
    assert attach.name_fits(ACCEPTED) and attach.erp_name(ACCEPTED) == ACCEPTED       # 받아 준 길이는 그대로
    assert attach.erp_name("짧은 이름.pdf") == "짧은 이름.pdf"
    assert not attach.name_fits(TOO_LONG)
    short = attach.erp_name(TOO_LONG)
    assert attach.name_fits(short) and short != TOO_LONG
    assert short.startswith("2026-506") and short.endswith("(데이터보안활용혁신융합진로설계)_(홍길동_202612345).pdf")   # 문서번호 · 교과목 · 이름 · 학번은 남김
    # 교과목이 아주 길어도 받아 주는 길이 안으로 — 덜어 내는 것은 가운데 낱말
    longer = TOO_LONG.replace("데이터보안활용혁신융합진로설계", "데이터보안활용혁신융합진로설계와실습및캡스톤디자인")
    out = attach.erp_name(longer)
    assert attach.name_fits(out) and out.endswith("(데이터보안활용혁신융합진로설계와실습및캡스톤디자인)_(홍길동_202612345).pdf")
    # 띄어쓰기 없는 긴 이름 · 영문 — 그래도 길이 안으로, 확장자는 그대로
    for name in ("가" * 90 + ".pdf", "a" * 200 + ".PDF"):
        out = attach.erp_name(name)
        assert attach.name_fits(out) and os.path.splitext(out)[1] == os.path.splitext(name)[1]


def test_two_long_names_that_shorten_to_the_same_name_do_not_collide():
    used: set[str] = set()
    first = attach.erp_name("가" * 90 + ".pdf", used)
    used.add(first.lower())
    second = attach.erp_name("가" * 90 + ".pdf", used)
    assert second != first and second.endswith("_2.pdf") and attach.name_fits(second)
    # 줄일 필요가 없는 이름은 겹쳐도 그대로(전처럼)
    assert attach.erp_name("통장사본.pdf", {"통장사본.pdf"}) == "통장사본.pdf"


def test_save_rejected_by_the_erp_database_says_what_to_check():
    class Frame:
        """[저장] 을 눌러도 화면이 그대로인 작성 화면(ERP 가 거절)."""
        def evaluate(self, js, arg=None):
            if js == form.CLICK_SAVE_JS:
                return {"ok": True}
            ids = arg if isinstance(arg, list) else []
            values = {"REQ_PTCL": "02_x", "REQ_AMT": "450,000", "RCV_NM": "홍길동", "MOD_YN": "N", "PROC_TYP_CD": "P10"}
            return {i: {"value": values.get(i, ""), "visible": True, "options": []} for i in ids} if ids else {}

    messages = ["수정하시겠습니까?", "Database 를 처리하던중 정의되지 않은 오류가 발생하였습니다."]
    report = form.save_draft(Frame(), lambda m: None, list(messages), wait=lambda s: None, tries=2)
    assert not report.ok and "Database 오류" in report.note and "일시 오류" in report.note and "[로그 보내기]" in report.note
    assert "이름" not in report.note           # 이름 길이 탓이 아니었다(같은 이름이 다시 눌러 저장됨)


FORM_PAGE = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<select id="fileList" multiple size="6"></select>
<a href="javascript:" onclick="window.open('http://erp.test/attach', 'att', 'width=500,height=400')">첨부</a>
<script>function doUploadAttfile(names){ const sel = document.getElementById('fileList');
  names.forEach(n => { const o = document.createElement('option'); o.text = n; sel.add(o); }); }</script>
</body></html>"""

# 파일등록 창(rcomm_0089_01.act 의 모양 — CLAUDE.md 14절 ③ · ③-2): 숨은 #ATTFILE · 고른 파일마다 filechkKey 줄 · [업로드] 가 opener 로 이름을 넘기고 닫힘.
# 대괄호가 든 이름이면 실제처럼 '파일명의 특수문자는 제거됩니다.' 를 띄운다.
ATTACH_PAGE = """<!doctype html><html><head><meta charset="utf-8"></head><body>
<input type="file" id="ATTFILE" name="ATTFILE" style="display:none">
<input type="hidden" id="CALLBACK_FN" value="ctl.doUploadAttfile">
<table id="rows"></table>
<a href="javascript:" id="btn_upload" onclick="up()">업로드</a>
<script>
const names = [];
document.getElementById('ATTFILE').addEventListener('change', e => {
  const f = e.target.files[0]; if (!f) return;
  if (/[\\[\\]]/.test(f.name)) alert('파일명의 특수문자는 제거됩니다.');
  names.push(f.name);
  const tr = document.createElement('tr'); tr.innerHTML = '<td><input type="checkbox" name="filechkKey"></td><td></td>';
  tr.cells[1].textContent = f.name; document.getElementById('rows').appendChild(tr);
});
function up(){ setTimeout(() => { window.opener.doUploadAttfile(names.slice()); window.close(); }, 200); }
</script></body></html>"""


def test_long_name_is_uploaded_under_the_short_name_and_the_folder_file_is_left_as_is(tmp_path):
    """실제 Chromium — 파일등록 창에 들어간 이름이 줄인 이름이고, 폴더의 파일은 그대로, 임시 사본은 치워진다."""
    sync_api = pytest.importorskip("playwright.sync_api")
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    folder = tmp_path / "개별증빙"
    folder.mkdir()
    long_file = folder / TOO_LONG
    ok_file = folder / ACCEPTED
    plain = folder / "통장사본.pdf"
    for f in (long_file, ok_file, plain):
        f.write_bytes(b"%PDF-1.4 " + f.name.encode("utf-8"))
    pages = {"http://erp.test/form": FORM_PAGE, "http://erp.test/attach": ATTACH_PAGE}
    before = set(n for n in os.listdir(tempfile.gettempdir()) if n.startswith(attach.SCRATCH_PREFIX))
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8",
                                                                            body=pages[route.request.url]))
            page = context.new_page()
            page.goto("http://erp.test/form")
            lines: list[str] = []
            wait = lambda s: page.wait_for_timeout(int(s * 1000))  # noqa: E731
            report = attach.upload(page, page.main_frame, [str(long_file), str(ok_file), str(plain)], lines.append, wait=wait)
            shown = page.evaluate("() => Array.from(document.querySelectorAll('#fileList option')).map(o => o.text)")
            browser.close()
    except Exception as error:  # noqa: BLE001
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip("브라우저 없음")
        raise
    assert report.ok and report.uploaded == 3
    short = attach.erp_name(TOO_LONG)
    assert shown == [short, ACCEPTED, "통장사본.pdf"]                       # ERP 에 들어간 이름 — 긴 것만 줄임
    assert report.renamed == [(TOO_LONG, short)]
    assert "줄인 이름으로 올렸습니다" in report.review() and short in report.review()
    assert any("이름이 길어 줄여 올림" in line for line in report.lines())
    assert sorted(os.listdir(folder)) == sorted([TOO_LONG, ACCEPTED, "통장사본.pdf"])   # 폴더의 파일은 그대로
    assert long_file.read_bytes().endswith(TOO_LONG.encode("utf-8"))
    after = set(n for n in os.listdir(tempfile.gettempdir()) if n.startswith(attach.SCRATCH_PREFIX))
    assert after <= before                                                   # 임시 사본은 치움
    assert "파일명의 특수문자는 제거됩니다." in report.messages


# [업로드] 를 ERP 가 거절하는 파일등록 창 — 2026-12-14 실제: '첨부파일 저장 중 오류가 발생하였습니다.' 를 띄우고 창은 그대로 열려 있다
REFUSING_PAGE = ATTACH_PAGE.replace(
    "function up(){ setTimeout(() => { window.opener.doUploadAttfile(names.slice()); window.close(); }, 200); }",
    "function up(){ setTimeout(() => alert('첨부파일 저장 중 오류가 발생하였습니다.'), 300); }")


def test_refused_upload_returns_at_once_with_the_erp_message(tmp_path):
    """실제 Chromium — 거절 알림이 오면 창이 닫히기를 90초 기다리지 않고 그 알림을 까닭으로 돌려준다(전에는 줄마다 1분 반을 헛기다렸다)."""
    import time
    sync_api = pytest.importorskip("playwright.sync_api")
    assert REFUSING_PAGE != ATTACH_PAGE
    executable = os.environ.get("CHROMIUM_PATH", "/opt/pw-browsers/chromium")
    folder = tmp_path / "개별증빙"
    folder.mkdir()
    file = folder / "통장사본.pdf"
    file.write_bytes(b"%PDF-1.4")
    pages = {"http://erp.test/form": FORM_PAGE, "http://erp.test/attach": REFUSING_PAGE}
    try:
        with sync_api.sync_playwright() as p:
            browser = p.chromium.launch(executable_path=executable if os.path.exists(executable) else None)
            context = browser.new_context()
            context.route("http://erp.test/**", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8",
                                                                            body=pages[route.request.url]))
            page = context.new_page()
            page.goto("http://erp.test/form")
            wait = lambda s: page.wait_for_timeout(int(s * 1000))  # noqa: E731
            started = time.monotonic()
            report = attach.upload(page, page.main_frame, [str(file)], lambda m: None, wait=wait)
            took = time.monotonic() - started
            browser.close()
    except Exception as error:  # noqa: BLE001
        if "Executable doesn't exist" in str(error) or "BrowserType.launch" in str(error):
            pytest.skip("브라우저 없음")
        raise
    assert not report.ok and "거절" in report.note and "첨부파일 저장 중 오류" in report.note
    assert took < 20


def test_stale_scratch_folders_are_swept_but_fresh_ones_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    old = tmp_path / (attach.SCRATCH_PREFIX + "old")
    fresh = tmp_path / (attach.SCRATCH_PREFIX + "fresh")
    other = tmp_path / "other_old"
    for d in (old, fresh, other):
        d.mkdir()
        (d / "a.pdf").write_bytes(b"x")
    now = os.path.getmtime(fresh)
    os.utime(old, (now - attach.SCRATCH_KEEP - 10, now - attach.SCRATCH_KEEP - 10))
    os.utime(other, (now - attach.SCRATCH_KEEP - 10, now - attach.SCRATCH_KEEP - 10))
    attach._sweep_scratch(now)
    assert not old.exists() and fresh.exists() and other.exists()
