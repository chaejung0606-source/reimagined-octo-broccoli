"""첨부만 다시 올리기(claims/reattach.py · navigate.open_saved_sheet · session.reattach_files) — 담당자 요청 2026-10-23.

실제 ERP 없이 돈다. 작성 화면은 evaluate 가 JS 상수를 알아보고 반응하는 가짜 프레임 — 청구내역 줄(○)을 누르면 입력 칸에 그 줄의 값과 첨부
목록이 들어오고, 보기를 모두 골라 '삭제' 하면 목록이 비고, [저장] 은 줄을 고친다(adds_row 면 ERP 가 새 줄로 저장하는 경우).
한 줄이 안 되면 묻지 않고 그 줄을 다시 해 보고(ROW_ATTEMPTS), 그래도 안 되면 그 줄만 '실패' 로 두고 다음 줄로 가는 것(담당자 2026-12-14),
다시 누르면 이미 올린 줄은 건너뛰는 것도 본다.
"""
from __future__ import annotations

import os

import pytest

from claim_downloader import navigate
from claim_downloader.claims import attach, form, kinds, reattach, scholarship
from test_scholarship import make_ga  # noqa: F401 — 가짜 명단


class FakeSheet:
    """임시저장된 청구서의 작성 화면 — 청구내역 줄 둘(실측 ⑤ 모양), 줄마다 첨부 목록."""

    def __init__(self, rows=None, files=None, opens=True, deletes=True, saves=True, adds_row=False, multiple=True, req_cnt="336",
                 open_fails=0, bad_rows=(), save_errors=0, messages=None):
        self.rows = list(rows if rows is not None else ["1 장학금 02_2026년도 7월 (가)형 근로장학금_가나다 300,000",
                                                       "2 장학금 02_2026년도 7월 (가)형 근로장학금_라마바 240,000"])
        self.amounts = ["300,000", "240,000"]
        self.files = {i: list(f) for i, f in enumerate(files if files is not None else [["옛공문.pdf", "옛명단.pdf"], ["옛공문.pdf"]])}
        self.opens, self.deletes, self.saves, self.adds_row, self.multiple = opens, deletes, saves, adds_row, multiple
        self.open_fails = open_fails            # 처음 N 번은 ○ 를 눌러도 입력 칸이 안 채워짐(ERP 가 늦거나 일시 오류)
        self.bad_rows = set(bad_rows)           # 이 줄은 몇 번을 눌러도 안 열림
        self.save_errors = save_errors          # 처음 N 번의 [저장] 은 ERP 가 Database 오류로 거절(2026-12-14 실제 알림)
        self.messages = messages if messages is not None else []
        self.v = {"REQ_CNT": req_cnt, "APPR_DIV_CD": "40", "REQ_SEQ_NO": "TMP_REQ_1", "MOD_YN": "N",
                  "REQ_PTCL": "", "REQ_AMT": "", "RCV_NM": "", "PROC_TYP_CD": "P10"}
        self.current = -1
        self.list: list[str] = []
        self.clicks: list[str] = []
        self.saved: list[tuple[int, list[str]]] = []
        self.selected = 0

    def evaluate(self, js, arg=None):
        if js is form.PROBE_JS:
            return True
        if js is form.STATE_JS:
            out = {}
            for i in arg:
                info = {"tag": "input", "value": str(self.v.get(i, ""))}
                if i == "fileList":
                    info["options"] = list(self.list)
                out[i] = info
            return out
        if js is scholarship.SHEET_ROWS_JS:
            return list(self.rows)
        if js is reattach.OPEN_ROW_JS:
            self.clicks.append(f"○{arg}")
            if arg >= len(self.rows):
                return {"ok": False, "why": "줄이 %d개뿐" % len(self.rows)}
            if self.open_fails > 0:
                self.open_fails -= 1
            elif self.opens and arg not in self.bad_rows:
                self.load(arg)
            return {"ok": True, "text": self.rows[arg]}
        if js is reattach.SELECT_ALL_FILES_JS:
            self.selected = len(self.list) if self.multiple else min(1, len(self.list))
            return {"ok": True, "count": len(self.list), "selected": self.selected, "names": list(self.list)}
        if js is reattach.CLICK_FILE_DELETE_JS:
            self.clicks.append("삭제")
            if self.deletes:
                self.list = self.list[self.selected:] if self.multiple else self.list[1:]
            return {"ok": True}
        if js is form.SET_TEXT_JS:
            self.v[arg[0]] = arg[1]
            self.clicks.append("넣기:%s=%s" % tuple(arg))
            return {"ok": True}
        if js is form.CLICK_SAVE_JS:
            self.clicks.append("저장:" + arg)
            if self.save_errors > 0:
                self.save_errors -= 1
                self.messages.append("Database 를 처리하던중 정의되지 않은 오류가 발생하였습니다.")
            elif self.saves:
                self.saved.append((self.current, list(self.list)))
                if self.adds_row:
                    self.rows.append("%d 장학금 %s %s" % (len(self.rows) + 1, self.v["REQ_PTCL"], self.v["REQ_AMT"]))
                else:
                    self.files[self.current] = list(self.list)
                # 저장하면 프레임이 다시 열린다(실측 ⑤) — 입력 칸이 비고 임시 번호가 바뀐다
                self.v.update(REQ_SEQ_NO="TMP_REQ_%d" % (len(self.saved) + 1), REQ_PTCL="", REQ_AMT="", RCV_NM="")
                self.list, self.current = [], -1
            return {"ok": True}
        raise AssertionError("모르는 JS: " + str(js)[:60])

    def load(self, n):
        """사람이 ○ 를 눌렀을 때(또는 앱이) ERP 가 입력 칸에 그 줄을 넣는 것."""
        self.current = n
        self.v.update(REQ_PTCL=self.rows[n].split(" ", 2)[2].rsplit(" ", 1)[0], REQ_AMT=self.amounts[n], RCV_NM="학생")
        self.list = list(self.files.get(n, []))


@pytest.fixture
def job(tmp_path):
    folder = tmp_path / "7월"
    folder.mkdir()
    make_ga(folder / "2026학년도 (가)형 근로장학금 지급내역.xlsx")
    (folder / "공통증빙").mkdir()
    (folder / "공통증빙" / "공문.pdf").write_bytes(b"%PDF")
    (folder / "공통증빙" / "명단.pdf").write_bytes(b"%PDF")
    (folder / "개별증빙").mkdir()
    (folder / "개별증빙" / "가나다.pdf").write_bytes(b"%PDF")
    j = scholarship.load_job(str(folder))
    j.project_no = "202408470003"
    return j


def _upload_fake(frame, calls):
    def upload(page, fr, files, log, wait=None, messages=None):
        calls.append([os.path.basename(f) for f in files])
        fr.list = fr.list + [os.path.basename(f) for f in files]
        return attach.AttachReport(ok=True, files=list(files), uploaded=len(files))
    return upload


# ── 계획 ─────────────────────────────────────────────────────────────
def test_plan_for_roster_job_uses_common_and_person_files(job):
    plan = reattach.plan_for_job(job)
    assert plan.summary == job.main_summary and plan.kind == kinds.SCHOLARSHIP and plan.job is job and not plan.problems
    assert [r.label for r in plan.rows] == ["가나다", "라마바"]
    assert [r.names for r in plan.rows] == [["공문.pdf", "명단.pdf", "가나다.pdf"], ["공문.pdf", "명단.pdf"]]
    assert plan.rows[0].summary.endswith("_가나다") and plan.files_total() == 5
    assert "줄 2개" in " ".join(plan.summary_lines())
    # 체크를 풀면 빠진다
    job.selected[1] = False
    assert [r.label for r in reattach.plan_for_job(job).rows] == ["가나다"]


def test_plan_for_takes_only_roster_jobs(tmp_path, job):
    """일반 · 세금계산서 종류는 2026-10-28 걷어냈다 — 명단 청구만 계획을 만들고, 카드 · 명단을 못 읽은 폴더는 까닭만."""
    folder = tmp_path / "정수기"
    folder.mkdir()
    assert reattach.plan_for(kinds.CARD, str(folder)).problems and not reattach.plan_for(kinds.CARD, str(folder)).rows
    assert reattach.plan_for(kinds.SCHOLARSHIP, str(folder), job=None).problems
    plan = reattach.plan_for(kinds.SCHOLARSHIP, job.folder, job=job, project_no="202408470003")
    assert [r.label for r in plan.rows] == ["가나다", "라마바"] and not plan.problems


def test_dry_run_touches_nothing(job):
    plan = reattach.plan_for_job(job)
    report = reattach.run(None, None, plan, lambda m: None, dry_run=True)
    assert report.dry_run and [r.status for r in report.results] == ["planned", "planned"] and report.lines()[0].startswith("첨부만 다시 올리기 — 미리 보기")
    job.person_files, job.common_files = {}, []
    plan = reattach.plan_for_job(job)
    assert plan.problems and [r.status for r in reattach.run(None, None, plan, lambda m: None, dry_run=True).results] == ["skipped", "skipped"]


# ── 실행 ─────────────────────────────────────────────────────────────
def test_run_clears_uploads_and_saves_each_matched_row(job, monkeypatch):
    frame = FakeSheet()
    uploads: list[list[str]] = []
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, uploads))
    plan = reattach.plan_for_job(job)
    logs: list[str] = []
    seen: list[tuple[int, str]] = []
    report = reattach.run(object(), frame, plan, logs.append, ask=lambda m: False, wait=lambda s: None, dry_run=False,
                          on_row=lambda i, st, n: seen.append((i, st)), req_cnt="336", state="임시저장")
    assert [r.status for r in report.results] == ["saved", "saved"] and report.saved == 2 and not report.stopped and not report.blocked
    assert [r.sheet_row for r in report.results] == [0, 1]
    assert [r.removed for r in report.results] == [2, 1] and [r.uploaded for r in report.results] == [3, 2]
    assert uploads == [["공문.pdf", "명단.pdf", "가나다.pdf"], ["공문.pdf", "명단.pdf"]]
    assert frame.clicks == ["○0", "삭제", "저장:저장", "○1", "삭제", "저장:저장"]
    assert frame.files == {0: ["공문.pdf", "명단.pdf", "가나다.pdf"], 1: ["공문.pdf", "명단.pdf"]}     # 옛 파일은 없고 새 파일만
    assert (0, "erp") in seen and (0, "saved") in seen and (1, "saved") in seen
    assert not report.review_items()
    assert "저장 2/2줄" in report.lines()[0] and "결의번호 336" in report.lines()[0]


def test_single_select_list_is_emptied_one_by_one(job, monkeypatch):
    frame = FakeSheet(multiple=False)
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, wait=lambda s: None, dry_run=False)
    assert report.saved == 2 and frame.clicks.count("삭제") == 3 and report.results[0].removed == 2


def _no_ask(message):
    raise AssertionError("넣는 중에는 묻지 않는다: " + message[:60])


def test_row_that_opens_late_is_retried_and_saved(job, monkeypatch):
    """○ 를 눌러도 입력 칸이 안 채워지면(ERP 가 늦음) 묻지 않고 줄을 새로 열어 다시 — 두 번째에 열리면 저장하고 다음 줄로."""
    frame = FakeSheet(open_fails=1)
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    logs: list[str] = []
    report = reattach.run(object(), frame, reattach.plan_for_job(job), logs.append, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert [r.status for r in report.results] == ["saved", "saved"] and not report.stopped and report.failed == 0
    assert frame.clicks[:2] == ["○0", "○0"] and frame.clicks.count("저장:저장") == 2
    assert any("2번째 시도에서 저장됨" in item for item in report.results[0].review)
    assert any("1번째 시도 안 됨" in line and "다시 합니다" in line for line in logs)


def test_row_that_keeps_failing_is_failed_and_the_next_rows_go_on(job, monkeypatch):
    """한 줄이 ROW_ATTEMPTS 번 해 봐도 안 되면 그 줄만 '실패' — 멈추지 않고 다음 줄을 한다(담당자 2026-12-14 "그걸또 멈췄다가 처음부터 다시해야하고")."""
    frame = FakeSheet(bad_rows={0})
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert [r.status for r in report.results] == ["failed", "saved"] and not report.stopped
    # 줄마다 ROW_ATTEMPTS 번, 끝에서 한 번 더(다시 ROW_ATTEMPTS 번)
    assert frame.clicks.count("○0") == 2 * reattach.ROW_ATTEMPTS and "삭제" in frame.clicks and len(frame.saved) == 1
    assert "줄 다시 열기" in report.results[0].note and f"{reattach.ROW_ATTEMPTS}번 해 봄" in report.results[0].note
    assert "끝에서 한 번 더 해도 안 됨" in report.results[0].note
    assert frame.files[0] == ["옛공문.pdf", "옛명단.pdf"]          # 못 연 줄은 건드리지 않았다
    lines = report.lines()
    assert "실패 1줄" in lines[0] and reattach.RERUN_NOTE in lines and report.failed == 1
    # 다시 해 보는 사이에 [멈추기] 를 누르면 거기서 멈춘다
    frame = FakeSheet(bad_rows={0})
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    presses = iter([False, True])
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False,
                          should_stop=lambda: next(presses, True))
    assert [r.status for r in report.results] == ["stopped", "waiting"] and report.stopped and frame.clicks.count("○0") == 1


def test_database_error_on_save_presses_save_again_on_the_same_screen(job, monkeypatch):
    """[저장] 을 ERP 가 Database 오류로 거절하면 같은 화면에서 [저장] 을 다시 누른다 — 2026-12-14 실제: 담당자가 손으로 다시 누르자 같은 첨부
    그대로 저장됐다. 줄을 새로 열거나 다시 올리지 않고, 파일 이름도 줄이지 않는다(이름 길이 탓이 아니었다)."""
    messages: list[str] = []
    frame = FakeSheet(save_errors=1, messages=messages)
    uploads: list[list[str]] = []
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, uploads))
    logs: list[str] = []
    waits: list[float] = []
    report = reattach.run(object(), frame, reattach.plan_for_job(job), logs.append, ask=_no_ask, wait=waits.append, dry_run=False,
                          messages=messages)
    assert [r.status for r in report.results] == ["saved", "saved"]
    assert frame.clicks == ["○0", "삭제", "저장:저장", "저장:저장", "○1", "삭제", "저장:저장"]     # 다시 열지도 · 다시 올리지도 않음
    assert len(uploads) == 2 and frame.files[0] == ["공문.pdf", "명단.pdf", "가나다.pdf"]
    assert reattach.SAVE_AGAIN_WAIT in waits and any("같은 화면에서 [저장] 을 다시 누릅니다" in line for line in logs)
    assert any("2번째 눌러 저장됨" in line for line in report.results[0].detail) and not report.results[0].review


def test_database_error_that_persists_reopens_the_row(job, monkeypatch):
    """같은 화면에서 SAVE_AGAIN 번 더 눌러도 거절되면 그때 줄을 새로 열어 다시 올린다."""
    messages: list[str] = []
    frame = FakeSheet(save_errors=1 + reattach.SAVE_AGAIN, messages=messages)
    uploads: list[list[str]] = []
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, uploads))
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False,
                          messages=messages)
    assert [r.status for r in report.results] == ["saved", "saved"]
    assert frame.clicks[:2 + 1 + reattach.SAVE_AGAIN + 1] == ["○0", "삭제"] + ["저장:저장"] * (1 + reattach.SAVE_AGAIN) + ["○0"]
    assert len(uploads) == 3 and frame.files[0] == ["공문.pdf", "명단.pdf", "가나다.pdf"]      # 앞 시도의 파일이 섞이지 않았다
    assert any("2번째 시도에서 저장됨" in item and "Database" in item for item in report.results[0].review)


def test_screen_changed_after_database_error_is_not_saved_again_in_place(job, monkeypatch):
    """거절된 뒤 입력 칸이 이 줄이 아니게 됐으면(화면이 다시 뜸) 그 자리에서 다시 누르지 않고 줄을 새로 연다."""
    messages: list[str] = []
    frame = FakeSheet(save_errors=1, messages=messages)
    real = frame.evaluate

    def evaluate(js, arg=None):
        out = real(js, arg)
        if js is form.CLICK_SAVE_JS and any("Database" in m for m in messages):
            frame.v["REQ_PTCL"] = ""                 # ERP 가 화면을 다시 띄워 입력 칸이 빔
        return out
    frame.evaluate = evaluate
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    logs: list[str] = []
    report = reattach.run(object(), frame, reattach.plan_for_job(job), logs.append, ask=_no_ask, wait=lambda s: None, dry_run=False,
                          messages=messages)
    assert [r.status for r in report.results] == ["saved", "saved"] and frame.clicks[:4] == ["○0", "삭제", "저장:저장", "○0"]
    assert any("입력 칸이 바뀌어" in line for line in logs)


def test_failed_rows_are_tried_once_more_at_the_end(job, monkeypatch):
    """줄마다 ROW_ATTEMPTS 번 해 봐도 안 된 줄은 끝에서 잠시 쉬고 한 번 더 — 2026-12-14 실제: 26줄 중 둘이 세 번 다 안 됐다(ERP 쪽 일시 오류).
    담당자가 다시 누르지 않아도 그 줄이 저장된다."""
    frame = FakeSheet(open_fails=reattach.ROW_ATTEMPTS)          # 첫 줄은 처음 세 번 안 열리고 그 뒤엔 열림
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    logs: list[str] = []
    waits: list[float] = []
    seen: list[tuple[int, str]] = []
    report = reattach.run(object(), frame, reattach.plan_for_job(job), logs.append, ask=_no_ask, wait=waits.append, dry_run=False,
                          on_row=lambda i, st, n: seen.append((i, st)))
    assert [r.status for r in report.results] == ["saved", "saved"] and report.failed == 0 and not report.stopped
    assert [c for c in frame.clicks if c.startswith("○")] == ["○0"] * reattach.ROW_ATTEMPTS + ["○1", "○0"]
    assert report.results[0].note == "끝에서 한 번 더 해 저장됨" and not report.results[0].review
    assert waits.count(1) == reattach.LAST_PASS_WAIT and any("한 번 더 해 봅니다" in line for line in logs)
    assert seen[-1] == (0, "saved") and reattach.RERUN_NOTE not in report.lines()
    # 다시 누르면 두 줄 다 이미 올린 줄
    frame = FakeSheet()
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    again = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert [r.status for r in again.results] == ["done", "done"]


def test_delete_or_upload_failure_fails_the_row_without_asking(job, monkeypatch):
    frame = FakeSheet(deletes=False)
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert [r.status for r in report.results] == ["failed", "failed"] and not report.stopped and not frame.saved
    assert "첨부문서 지우기" in report.results[0].note
    frame = FakeSheet()
    tries = {"n": 0}

    def flaky(page, fr, files, log, wait=None, messages=None):
        tries["n"] += 1
        if tries["n"] == 1:
            return attach.AttachReport(ok=False, files=list(files), note="팝업이 열리지 않았습니다")
        fr.list = fr.list + [os.path.basename(f) for f in files]
        return attach.AttachReport(ok=True, files=list(files), uploaded=len(files))
    monkeypatch.setattr(attach, "upload", flaky)
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert report.saved == 2 and tries["n"] == 3 and frame.files[0] == ["공문.pdf", "명단.pdf", "가나다.pdf"]


def test_rows_failing_one_after_another_stop_the_run(tmp_path, monkeypatch):
    """줄마다 다시 해 봐도 FAIL_STREAK 줄이 잇달아 안 되면 줄 탓이 아니다(로그인 풀림 · 서버 오류) — 멈추고 남은 줄은 그대로."""
    folder = tmp_path / "많은줄"
    (folder / "공통증빙").mkdir(parents=True)
    (folder / "공통증빙" / "공문.pdf").write_bytes(b"%PDF")
    plan = reattach.Plan(folder=str(folder), kind=kinds.SCHOLARSHIP, summary="02_x", mode=reattach.FOLDER,
                         common=[str(folder / "공통증빙" / "공문.pdf")])
    n = reattach.FAIL_STREAK + 2
    frame = FakeSheet(rows=[f"{i + 1} 장학금 02_x_사람{i} 100" for i in range(n)], files=[["옛.pdf"]] * n, opens=False)
    frame.amounts = ["100"] * n
    monkeypatch.setattr(reattach, "read_rows", lambda fr, rows, wait, log, stop: [
        reattach.RowInfo(index=i, text=rows[i], ok=True, ptcl=f"02_x_사람{i}", amount="100", name=f"사람{i}") for i in range(len(rows))])
    report = reattach.run(object(), frame, plan, lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    statuses = [r.status for r in report.results]
    assert statuses == ["failed"] * reattach.FAIL_STREAK + ["waiting"] * 2 and report.stopped
    assert any("잇달아" in note for note in report.notes)


def test_rerun_skips_rows_already_saved_unless_files_change_or_redo(job, monkeypatch):
    """다시 누르면 이미 올린 줄(폴더 파일이 그대로)은 건너뛰고 실패한 줄만 — 파일을 바꾸거나 [올린 줄도 다시 올리기] 면 다시 올린다."""
    frame = FakeSheet(bad_rows={1})
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    first = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert [r.status for r in first.results] == ["saved", "failed"]
    stored = (reattach._done_path()).read_text(encoding="utf-8")
    assert "가나다" not in stored and "근로장학금" not in stored      # 해시만 — 이름 · 적요가 남지 않는다

    frame = FakeSheet()
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    seen: list[tuple[int, str]] = []
    again = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False,
                         on_row=lambda i, st, n: seen.append((i, st)))
    assert [r.status for r in again.results] == ["done", "saved"] and again.already == 1 and again.saved == 1
    assert "○0" not in frame.clicks and frame.clicks[0] == "○1" and (0, "done") in seen
    assert "이미 올림 1줄" in again.lines()[0] and again.results[0].label_text == "이미 올림"

    # 공통증빙 파일을 고치면 모든 줄을 다시
    (job.folder and open(os.path.join(job.folder, "공통증빙", "공문.pdf"), "ab")).write(b"x")
    frame = FakeSheet()
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    changed = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert [r.status for r in changed.results] == ["saved", "saved"]

    # [올린 줄도 다시 올리기]
    frame = FakeSheet()
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    plan = reattach.plan_for_job(job)
    plan.redo = True
    redo = reattach.run(object(), frame, plan, lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert [r.status for r in redo.results] == ["saved", "saved"] and "○0" in frame.clicks
    # 다른 청구서(결의번호)면 기억은 쓰지 않는다
    frame = FakeSheet(req_cnt="999")
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    other = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert [r.status for r in other.results] == ["saved", "saved"]


def test_save_that_adds_a_row_stops_run(job, monkeypatch):
    """[저장] 이 고치지 않고 새 줄을 더하면(실측 전) — 그 줄에서 멈추고 사람이 지운다(앱은 줄의 [삭제] 를 누르지 않는다)."""
    frame = FakeSheet(adds_row=True)
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, wait=lambda s: None, dry_run=False)
    assert [r.status for r in report.results] == ["failed", "waiting"] and report.stopped
    assert "2 → 3" in report.results[0].note and "새 줄" in report.results[0].note and len(frame.saved) == 1


def test_save_failure_and_missing_rows_are_reported(job, monkeypatch):
    frame = FakeSheet(saves=False)
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, wait=lambda s: None, dry_run=False)
    assert [r.status for r in report.results] == ["failed", "failed"] and "[저장]" in report.results[0].note and not report.stopped
    # 청구내역에 없는 사람은 건너뛰고 다음 사람으로
    frame = FakeSheet(rows=["1 장학금 02_2026년도 7월 (가)형 근로장학금_라마바 240,000"], files=[["x.pdf"]])
    frame.amounts = ["240,000"]
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, wait=lambda s: None, dry_run=False)
    assert [r.status for r in report.results] == ["skipped", "saved"] and "청구내역에 이 줄" in report.results[0].note
    # 저장된 줄이 없으면 하지 않는다
    frame = FakeSheet(rows=[])
    report = reattach.run(object(), frame, reattach.plan_for_job(job), lambda m: None, wait=lambda s: None, dry_run=False)
    assert report.blocked and "저장된 줄이 없습니다" in report.blocked and frame.clicks == []


def test_row_loaded_compares_summary_or_row_text():
    frame = FakeSheet()
    assert reattach.row_loaded(frame, "02_x_가나다", frame.rows[0]) == (False, "입력 칸의 적요가 비어 있음")
    frame.load(0)
    assert reattach.row_loaded(frame, "02_2026년도 7월 (가)형 근로장학금_가나다", frame.rows[0])[0]
    assert reattach.row_loaded(frame, "02_다른 적요_홍길동", frame.rows[0])[0]            # 계획과 달라도 줄 글자와 같으면 열린 것
    ok, why = reattach.row_loaded(frame, "02_다른 적요", "9 전혀 다른 줄")
    assert not ok and "다름" in why
    frame.v["REQ_AMT"] = "0"
    assert reattach.row_loaded(frame, "02_2026년도 7월 (가)형 근로장학금_가나다", frame.rows[0]) == (False, "입력 칸의 청구액이 비어 있음")


def test_row_loaded_rejects_another_course_row_of_the_same_claim():
    """담당자 실제(2026-10-26): TA 학생의 교과목 줄 셋은 적요 앞 글자가 같다 — 연 줄의 입력 칸 적요가 그 줄의 (잘린) 글자와 이어져야 열린 것."""
    main = "02_2026년도 9월 (나)형 근로장학금"
    frame = FakeSheet(rows=[f"1 장학금 {main}(진규정_데이터보안활용혁신융합진로설계) 300,000",
                            f"2 장학금 {main}(진규정_첨단ICT 기술이해) 300,000"])
    frame.load(1)                                                   # 입력 칸에는 첨단ICT 줄이 들어왔다
    sheet_text = f"2 장학금 진규정 300,000 {main}(진규정_첨단ICT 기술이 ..."
    assert reattach.row_loaded(frame, f"{main}(진규정_첨단ICT 기술이해)", sheet_text)[0]
    # 계획은 데이터보안 줄인데 열린 것은 첨단ICT 줄 — 앞 20자가 같아도 '다름'
    wrong_sheet = f"1 장학금 진규정 300,000 {main}(진규정_데이터보안활용 ..."
    ok, why = reattach.row_loaded(frame, f"{main}(진규정_데이터보안활용혁신융합진로설계)", wrong_sheet)
    assert not ok and "다름" in why


def test_match_rows_for_ta_plan_uses_visible_course(tmp_path):
    """계획(사람마다 줄) ↔ 청구내역 — 잘린 적요의 교과목 앞부분으로 맞춘다(sheet_check 와 같은 규칙)."""
    from claim_downloader.claims import roster
    people = [roster.Person("진규정", "202630756", course="데이터보안활용혁신융합진로설계", amount=300000),
              roster.Person("진규정", "202630756", course="첨단ICT 기술이해", amount=300000)]
    j = scholarship.Job(folder=str(tmp_path), roster=roster.Roster(path="", people=people), selected=[True, True],
                        main_summary="02_2026년도 9월 (나)형 근로장학금", common_files=[str(tmp_path / "공문.pdf")])
    plan = reattach.plan_for_job(j)
    main = j.main_summary
    rows = [f"1 진규정 300,000 {main}(진규정_첨단ICT 기술이 ...", f"2 진규정 300,000 {main}(진규정_데이터보안활용 ..."]
    assert reattach.match_rows(plan, rows) == {0: [1], 1: [0]}


# ── 결의서내역에서 그 청구서 열기 ─────────────────────────────────────
class _Grid:
    def __init__(self):
        self.page = object()


def _patch_list(monkeypatch, rows, opened_after_click=True, seq="336"):
    grid = _Grid()
    calls: list[str] = []
    monkeypatch.setattr(navigate, "show_list", lambda ctx, project, log, wait: (grid, ""))
    monkeypatch.setattr(navigate.erp, "collect_all", lambda fr: rows)
    monkeypatch.setattr(navigate.erp, "select_row", lambda page, fr, target: calls.append("줄:" + target["seq"]) or True)
    state = {"clicked": False}

    def evaluate(frame, js, *args):
        if js is navigate.CLICK_DETAIL_JS:
            calls.append("상세조회")
            state["clicked"] = True
            return {"ok": True}
        return 1
    monkeypatch.setattr(navigate, "_evaluate", evaluate)
    form_frame = type("F", (), {})()

    def find_form(ctx):
        if state["clicked"] and opened_after_click:
            return "창", form_frame
        return None, None
    from claim_downloader.claims import form as form_mod
    monkeypatch.setattr(form_mod, "find_form", find_form)
    monkeypatch.setattr(form_mod, "describe_frames", lambda ctx: "창 1개")
    monkeypatch.setattr(navigate, "_sheet_state", lambda f: {"REQ_CNT": seq} if f is form_frame else {})
    return calls, form_frame


def test_open_saved_sheet_picks_the_draft_and_presses_detail(monkeypatch):
    rows = [{"seq": "335", "cont": "02_2026년도 7월 (가)형 근로장학금", "state": "승인", "amt": "540000"},
            {"seq": "336", "cont": "02_2026년도  7월 (가)형 근로장학금", "state": "임시저장", "amt": "540000"},
            {"seq": "337", "cont": "09_다른 것", "state": "보완요청", "amt": "1000"}]
    calls, form_frame = _patch_list(monkeypatch, rows)
    logs: list[str] = []
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_2026년도 7월 (가)형 근로장학금", logs.append, lambda s: None)
    assert frame is form_frame and row["seq"] == "336" and why == "" and calls == ["줄:336", "상세조회"]
    assert any("[상세조회/변경]" in line for line in logs) and any("작성 화면이 떴습니다" in line for line in logs)
    # 보완요청도 된다
    _patch_list(monkeypatch, rows, seq="337")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "09_다른 것", lambda m: None, lambda s: None)
    assert row["seq"] == "337" and frame is not None


def test_open_saved_sheet_refuses_when_none_or_many(monkeypatch):
    rows = [{"seq": "335", "cont": "02_x", "state": "승인", "amt": "1"}]
    calls, _f = _patch_list(monkeypatch, rows)
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_x", lambda m: None, lambda s: None)
    assert frame is None and "진행구분이 임시저장 · 보완 이(가) 아닙니다" in why and "결의번호 335(승인)" in why and calls == []
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "없는 적요", lambda m: None, lambda s: None)
    assert frame is None and "청구서가 없습니다" in why
    rows = [{"seq": "1", "cont": "02_x", "state": "임시저장", "amt": "1"}, {"seq": "2", "cont": "02_x", "state": "임시저장", "amt": "1"}]
    calls, _f = _patch_list(monkeypatch, rows)
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_x", lambda m: None, lambda s: None)
    assert frame is None and "2개입니다" in why and calls == []
    # 눌렀는데 작성 화면이 안 뜨면 까닭
    rows = [{"seq": "1", "cont": "02_x", "state": "임시저장", "amt": "1"}]
    calls, _f = _patch_list(monkeypatch, rows, opened_after_click=False)
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_x", lambda m: None, lambda s: None)
    assert frame is None and "뜨지 않았습니다" in why and calls == ["줄:1", "상세조회"]


def test_open_saved_sheet_reuses_the_open_form(monkeypatch):
    rows = [{"seq": "336", "cont": "02_x", "state": "임시저장", "amt": "1"}]
    calls, form_frame = _patch_list(monkeypatch, rows)
    from claim_downloader.claims import form as form_mod
    monkeypatch.setattr(form_mod, "find_form", lambda ctx: ("창", form_frame))        # 이미 떠 있다
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_x", lambda m: None, lambda s: None)
    assert frame is form_frame and calls == []                                           # 아무것도 누르지 않는다


# ── session ───────────────────────────────────────────────────────────
def test_session_reattach_blocks_on_typed_sheet_and_runs_otherwise(monkeypatch, job):
    from claim_downloader import session as session_mod
    s = session_mod.ErpSession(lambda m: None, lambda m: True, should_stop=lambda: False, process=lambda *a: None)
    s.page = type("P", (), {"context": object()})()
    monkeypatch.setattr(type(s), "browser_open", property(lambda self: True))
    plan = reattach.plan_for_job(job)
    assert s.reattach_files(plan, dry_run=True).dry_run
    from claim_downloader.claims import form as form_mod
    monkeypatch.setattr(form_mod, "wait_for_form", lambda ctx, tries=12, log=None, **kw: (None, "frame"))
    monkeypatch.setattr(s, "_typed_sheet", lambda f: ["청구액"])
    report = s.reattach_files(plan, dry_run=False)
    assert report.blocked and "저장하지 않은 입력" in report.blocked
    monkeypatch.setattr(s, "_typed_sheet", lambda f: [])
    monkeypatch.setattr(navigate, "open_saved_sheet", lambda *a, **k: (None, None, {}, "청구서가 없습니다"))
    assert s.reattach_files(plan, dry_run=False).blocked == "청구서가 없습니다"

    class Page:
        def __init__(self):
            self.handlers = []

        def on(self, name, fn):
            self.handlers.append(name)

        def remove_listener(self, name, fn):
            self.handlers.remove(name)

        def wait_for_timeout(self, ms):
            pass
    page = Page()
    monkeypatch.setattr(navigate, "open_saved_sheet", lambda *a, **k: (page, "frame", {"seq": "336", "state": "임시저장"}, ""))
    seen = {}

    def fake_run(pg, fr, pl, log, **kw):
        seen.update(kw)
        return reattach.ReattachReport(dry_run=False, plan=pl, req_cnt=kw["req_cnt"], state=kw["state"])
    monkeypatch.setattr(reattach, "run", fake_run)
    report = s.reattach_files(plan, dry_run=False, ask=lambda m: True, on_row=lambda *a: None)
    assert report.req_cnt == "336" and report.state == "임시저장" and seen["dry_run"] is False and page.handlers == []


# ── 화면 ─────────────────────────────────────────────────────────────
def test_claim_page_roster_folder_has_no_reattach_choice_anymore(tmp_path, monkeypatch):
    """첨부만 다시 올리기는 ① 의 넷째 카드다(담당자 2026-12-11 "장학금, 카드 등 처럼 따로 카드를") — 명단 폴더의 오른쪽 칸 위 '할 일' 칸
    (2026-10-23)은 걷어냈다. 명단 폴더의 큰 단추는 늘 새 청구서에 넣기. 넣기 전 중복 확인 띠의 [첨부만 다시 올리기] 는 그대로(아래 테스트)."""
    from test_log_button import _close, _qt_app, _wait
    app = _qt_app()
    from claim_downloader.ui.pages import claim as claim_page
    from claim_downloader.ui.worker import SessionWorker

    folder = tmp_path / "7월"
    folder.mkdir()
    make_ga(folder / "2026학년도 (가)형 근로장학금 지급내역.xlsx")
    (folder / "공통증빙").mkdir()
    (folder / "공통증빙" / "공문.pdf").write_bytes(b"%PDF")
    worker = SessionWorker()
    page = claim_page.ClaimPage(worker=worker)
    try:
        assert page.add_folder(str(folder), kinds.SCHOLARSHIP)
        assert _wait(app, lambda: page._jobs and page._jobs[0] is not None, 10)
        page._sync_buttons()
        assert not hasattr(page, "row_action") and not hasattr(claim_page, "ACTION_REATTACH")
        assert page.fill_button.text().startswith("미리 보기") and "첨부" not in page.fill_button.text()
        assert page.step_put.title.text().startswith("ERP 에 넣으세요")
        assert kinds.REATTACH in page.kind_cards
    finally:
        _close(page)
        app.processEvents()


def test_open_saved_sheet_accepts_url_or_summary_when_req_cnt_is_missing(monkeypatch):
    """담당자 실제 2026-10-23: 보완요청 결의번호 223 을 열자 작성 프레임은 떴는데 숨은 #REQ_CNT 가 그 번호가 아니라 멈췄다 —
    주소의 REQ_CNT=223 이나(결의번호 칸이 없으면) 새로 뜬 화면의 대표적요로도 그 청구서로 본다. 다른 번호면 여전히 아니다."""
    rows = [{"seq": "223", "cont": "09_정수기 임차료(9월)", "state": "보완요청", "amt": "7800000"}]
    calls, form_frame = _patch_list(monkeypatch, rows, seq="")
    form_frame.url = "https://erp/rexpe_0084_01.act?PRJ_NO=202408470003&REQ_CNT=223&APPR_DIV_CD=45"
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "09_정수기 임차료(9월)", lambda m: None, lambda s: None)
    assert frame is form_frame and why == "" and calls == ["줄:223", "상세조회"]
    # 주소에도 없으면 — 눌러서 새로 뜬 화면의 대표적요로
    calls, form_frame = _patch_list(monkeypatch, rows, seq="")
    form_frame.url = "https://erp/rexpe_0084_01.act?PRJ_NO=202408470003"
    monkeypatch.setattr(navigate, "_appl_cont", lambda f: "09_정수기  임차료(9월)")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "09_정수기 임차료(9월)", lambda m: None, lambda s: None)
    assert frame is form_frame and why == ""
    # 대표적요도 다르면 모름 — 까닭에 본 값
    monkeypatch.setattr(navigate, "_appl_cont", lambda f: "02_다른 청구서")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "09_정수기 임차료(9월)", lambda m: None, lambda s: None)
    assert frame is None and "02_다른 청구서" in why and "뜨지 않았습니다" in why
    # 다른 결의번호의 화면은 아니다
    calls, form_frame = _patch_list(monkeypatch, rows, seq="224")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "09_정수기 임차료(9월)", lambda m: None, lambda s: None)
    assert frame is None and "결의번호 224 의 것" in why


def test_open_saved_sheet_accepts_the_visible_request_info_cell(monkeypatch):
    """담당자 그림(2026-10-23): 보완요청 청구서의 '신청정보' 칸에 `223 2026-10-19 …` 가 보인다 — 숨은 칸 · 주소에 없어도 그것으로 알아본다."""
    rows = [{"seq": "223", "cont": "02_x", "state": "보완요청", "amt": "1"}]
    calls, form_frame = _patch_list(monkeypatch, rows, seq="")
    form_frame.url = "https://erp/rexpe_0084_01.act?PRJ_NO=1"
    monkeypatch.setattr(navigate, "_shown_req_cnt", lambda f: "223")
    monkeypatch.setattr(navigate, "_appl_cont", lambda f: "")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_x", lambda m: None, lambda s: None)
    assert frame is form_frame and why == ""
    monkeypatch.setattr(navigate, "_shown_req_cnt", lambda f: "224")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_x", lambda m: None, lambda s: None)
    assert frame is None and "결의번호 224 의 것" in why


def test_reattach_retries_when_file_delete_empties_the_amount(monkeypatch, job):
    """담당자 그림 2026-10-23: 첨부문서를 '삭제' 한 뒤 청구액 칸이 비어 보였다 — 앱은 값을 넣지 않고(청구내역은 사람 몫) 줄을 새로 열어 다시 한다."""
    job.selected[1] = False
    plan = reattach.plan_for_job(job)
    frame = FakeSheet(files=[["옛.pdf"], []])
    orig_clear = reattach.clear_files
    empties = {"n": 1}

    def clearing(fr, wait, log):
        ok = orig_clear(fr, wait, log)
        if empties["n"] > 0:
            empties["n"] -= 1
            fr.v["REQ_AMT"] = ""        # ERP 가 삭제 뒤 청구액을 비운 듯(처음 한 번)
        return ok
    monkeypatch.setattr(reattach, "clear_files", clearing)
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, plan, lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert report.saved == 1 and frame.clicks.count("○0") == 2
    assert any("청구액 칸이 비어 있음" in r for r in report.results[0].review)
    assert not any(c.startswith("넣기:") for c in frame.clicks)
    # 늘 비면 그 줄은 실패(앞에서 저장한 줄이라 [올린 줄도 다시 올리기] 로)
    empties["n"] = 99
    plan.redo = True
    frame = FakeSheet(files=[["옛.pdf"], []])
    monkeypatch.setattr(attach, "upload", _upload_fake(frame, []))
    report = reattach.run(object(), frame, plan, lambda m: None, ask=_no_ask, wait=lambda s: None, dry_run=False)
    assert report.saved == 0 and "청구액" in (report.results[0].note or "") and not frame.saved


def test_open_saved_sheet_accepts_a_fresh_sheet_whose_hidden_number_differs(monkeypatch):
    """담당자 실제 2026-10-23 16:16 · 16:42: 보완요청 결의번호 223 줄을 [상세조회/변경] 으로 열자 작성 화면의 숨은 #REQ_CNT · 주소가 323 이었다
    (그 화면의 '신청정보' 는 223 — 담당자 그림). '신청정보' 를 못 읽어도, 그 번호가 결의서내역의 다른 줄이 아니고 눌러서 새로 뜬 화면의 대표적요가 같으면
    같은 청구서의 다른 번호로 보고 기록에 적는다. 목록의 다른 줄 번호면 다른 청구서라 여전히 멈춘다."""
    rows = [{"seq": "223", "cont": "02_2026년도 9월 (나)형 근로장학금", "state": "보완요청", "amt": "7800000"},
            {"seq": "224", "cont": "09_다른 것", "state": "승인", "amt": "1"}]
    calls, form_frame = _patch_list(monkeypatch, rows, seq="323")
    form_frame.url = "https://erp/rexpe_0084_01.act?PRJ_NO=202408470003&REQ_CNT=323&APPR_DIV_CD=45"
    monkeypatch.setattr(navigate, "_shown_req_cnt", lambda f: "")
    monkeypatch.setattr(navigate, "_appl_cont", lambda f: "02_2026년도 9월 (나)형  근로장학금")
    logs: list[str] = []
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_2026년도 9월 (나)형 근로장학금", logs.append, lambda s: None)
    assert frame is form_frame and why == "" and calls == ["줄:223", "상세조회"]
    assert any("숨은 결의번호(#REQ_CNT · 주소)는 323" in line and "대표적요" in line for line in logs)
    # '신청정보' 로 알아봤을 때도 숨은 번호를 기록에 적는다
    calls, form_frame = _patch_list(monkeypatch, rows, seq="323")
    monkeypatch.setattr(navigate, "_shown_req_cnt", lambda f: "223")
    logs.clear()
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_2026년도 9월 (나)형 근로장학금", logs.append, lambda s: None)
    assert frame is form_frame and why == "" and any("323" in line and "신청정보" in line for line in logs)
    # 대표적요가 다르면 모름 — 까닭에 '결의서내역에 없는 번호' 와 본 대표적요
    calls, form_frame = _patch_list(monkeypatch, rows, seq="323")
    monkeypatch.setattr(navigate, "_shown_req_cnt", lambda f: "")
    monkeypatch.setattr(navigate, "_appl_cont", lambda f: "02_다른 청구서")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_2026년도 9월 (나)형 근로장학금", lambda m: None, lambda s: None)
    assert frame is None and "결의번호 323 의 것" in why and "결의서내역에 없는 번호" in why and "02_다른 청구서" in why
    # 숨은 번호가 목록의 다른 줄(224)과 겹쳐도 그 줄의 대표적요가 다르고 이 화면의 대표적요가 같으면 이 청구서다 — 숨은 번호는 목록의 결의번호와
    # 다른 차례라 겹칠 수 있다(2026-12-14 카드청구서 478 · 목록 32)
    calls, form_frame = _patch_list(monkeypatch, rows, seq="224")
    monkeypatch.setattr(navigate, "_appl_cont", lambda f: "02_2026년도 9월 (나)형 근로장학금")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_2026년도 9월 (나)형 근로장학금", lambda m: None, lambda s: None)
    assert frame is form_frame and why == ""
    # 그 다른 줄도 대표적요가 같으면(같은 대표적요의 승인된 청구서) 어느 것인지 몰라 멈춘다
    same_rows = [rows[0], dict(rows[1], cont="02_2026년도 9월 (나)형 근로장학금")]
    calls, form_frame = _patch_list(monkeypatch, same_rows, seq="224")
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_2026년도 9월 (나)형 근로장학금", lambda m: None, lambda s: None)
    assert frame is None and "결의번호 224 의 것" in why and "결의서내역의 다른 줄" in why
    # 이미 떠 있던 화면(누르기 전)은 대표적요만으로는 그 청구서로 보지 않는다 — 신청정보나 번호로만
    from claim_downloader.claims import form as form_mod
    calls, form_frame = _patch_list(monkeypatch, rows, seq="323")
    monkeypatch.setattr(navigate, "_shown_req_cnt", lambda f: "")
    monkeypatch.setattr(form_mod, "find_form", lambda ctx: ("창", form_frame))
    monkeypatch.setattr(navigate, "_sheet_state", lambda f: {"REQ_CNT": "323", "REQ_SEQ_NO": "TMP_1"})
    page, frame, row, why = navigate.open_saved_sheet(object(), "202408470003", "02_2026년도 9월 (나)형 근로장학금", lambda m: None, lambda s: None)
    assert frame is None and "누르기 전" not in why and "결의번호 323 의 것" in why and calls == ["줄:223", "상세조회"]


def test_claim_page_band_offers_reattach_and_starts_it_when_the_fill_stops(tmp_path, monkeypatch):
    """담당자 2026-10-23: 보완요청이 온 명단 폴더로 [ERP 에 넣기] 를 누르자 중복 확인 띠('이미 있습니다 — 결의번호 223(보완요청)')에 막혔다 —
    "그냥 장학금 청구하는 것처럼 파일만 다시 올려달라고". 띠에 [첨부만 다시 올리기] 가 보이고, 누르면 넣기를 멈춘 뒤 같은 폴더로 첨부만 다시 올리기를
    확인 창 없이 · '미리 보기만' 과 상관없이 · 브라우저 바쁨 표시가 남아 있어도 시작한다. 다른 물음(소득자 못 찾음)에는 그 단추가 없다."""
    from test_log_button import _close, _qt_app, _wait
    app = _qt_app()
    from claim_downloader.ui.pages import claim as claim_page
    from claim_downloader.ui.worker import SessionWorker
    from claim_downloader.claims import scholarship as sch

    folder = tmp_path / "9월"
    folder.mkdir()
    make_ga(folder / "2026학년도 (가)형 근로장학금 지급내역.xlsx")
    (folder / "공통증빙").mkdir()
    (folder / "공통증빙" / "공문.pdf").write_bytes(b"%PDF")
    (folder / "개별증빙").mkdir()
    (folder / "개별증빙" / "가나다.pdf").write_bytes(b"%PDF")
    worker = SessionWorker()
    page = claim_page.ClaimPage(worker=worker)
    answers: list[bool] = []
    started: list[tuple] = []
    shown: list[dict] = []
    monkeypatch.setattr(worker, "answer_relogin", lambda ok: answers.append(ok))
    monkeypatch.setattr(worker, "reattach_files", lambda plan, dry_run=True: started.append((plan, dry_run)))
    monkeypatch.setattr(claim_page, "show_report", lambda parent, **kw: shown.append(kw) or True)

    def no_warning(*a, **k):
        raise AssertionError("경고 창이 떠서는 안 된다")
    monkeypatch.setattr(claim_page.QMessageBox, "warning", no_warning)
    try:
        assert page.add_folder(str(folder), kinds.SCHOLARSHIP)
        assert _wait(app, lambda: page._jobs and page._jobs[0] is not None, 10)
        page._erp_row = 0
        page._erp_running = True
        page._browser_open = True
        page._on_sch_ask("ERP 결의서내역에 대표적요 '02_x' 청구서가 이미 있습니다 — 결의번호 223(보완요청 · 7,800,000원).\n"
                         "첨부문서만 바꾸려는 것이면(보완요청 · 임시저장) " + reattach.REATTACH_CHOICE + " — …")
        assert page.ask_banner.isVisibleTo(page) and page.reattach_now_button.isVisibleTo(page)
        page._answer_reattach()
        assert answers == [False] and page._reattach_pending == 0 and not page.reattach_now_button.isVisibleTo(page)
        page._browser_busy = True                                   # 넣기가 막 멈춘 뒤 — 바쁨 표시가 아직 남아 있어도 보낸다
        assert page.dry_run.isChecked()                             # '미리 보기만' 이 켜져 있어도 실제로
        page._on_sch_done(sch.ScholarshipReport(dry_run=False, blocked="ERP 결의서내역에 대표적요가 같은 청구서가 있어 멈춤"))
        assert len(started) == 1 and started[0][1] is False and shown == []     # 확인 창 없이 바로
        assert started[0][0].rows and page._erp_running and page._reattach_pending == -1
        assert started[0][0].mode == reattach.ROSTER and started[0][0].job is page._jobs[0]     # 명단 폴더는 명단 계획 그대로
        # 중복 확인이 아닌 물음에는 그 단추가 없다
        page._on_sch_ask("소득자를 찾지 못했습니다 — ERP 에서 고른 뒤 [계속]")
        assert page.ask_banner.isVisibleTo(page) and not page.reattach_now_button.isVisibleTo(page)
        page._answer(False)
        # 띠에서 [여기서 멈추기] 를 눌렀으면 첨부 다시 올리기로 가지 않는다 — 전처럼 까닭 창
        page._erp_running = True
        monkeypatch.setattr(claim_page.QMessageBox, "warning", lambda *a, **k: shown.append({"warning": a[2]}))
        page._on_sch_done(sch.ScholarshipReport(dry_run=False, blocked="멈춤"))
        assert len(started) == 1 and shown and "warning" in shown[-1]
    finally:
        _close(page)
        app.processEvents()


def test_session_reattach_tries_the_other_running_projects_when_the_folder_has_none(monkeypatch, job):
    """담당자 실제 2026-10-23 17:18: 폴더에 과제가 없어 마지막 과제 202409710003(대응자금)의 결의서내역에서 찾아 '없습니다' — 청구서 223 은
    202408470003 에 있었다. 과제가 비어 있으면 오늘이 기간에 든 다른 과제도 차례로 본다. 폴더에 과제가 있으면 그 과제만."""
    from claim_downloader import session as session_mod
    from claim_downloader import settings as settings_mod
    s = session_mod.ErpSession(lambda m: None, lambda m: True, should_stop=lambda: False, process=lambda *a: None,
                               load_settings=lambda: settings_mod.Settings(project_no="202409710003"))
    s.page = type("P", (), {"context": object()})()
    monkeypatch.setattr(type(s), "browser_open", property(lambda self: True))
    from claim_downloader.claims import form as form_mod
    monkeypatch.setattr(form_mod, "wait_for_form", lambda ctx, tries=12, log=None, **kw: (None, None))
    monkeypatch.setattr(s, "_typed_sheet", lambda f: [])
    monkeypatch.setattr(navigate, "choices", lambda selected, **kw: [("202409710003", "대응자금"), ("202408470003", "사업비")])

    class Page:
        def on(self, name, fn):
            pass

        def remove_listener(self, name, fn):
            pass

        def wait_for_timeout(self, ms):
            pass
    page = Page()
    tried: list[str] = []

    def open_saved_sheet(ctx, project, summary, log, wait, states=(), seq=""):
        tried.append(project)
        if project == "202408470003":
            return page, "frame", {"seq": "223", "state": "보완요청"}, ""
        return None, None, {}, f"과제 {project} 의 결의서내역(2건)에 대표적요 '{summary}' 청구서가 없습니다"
    monkeypatch.setattr(navigate, "open_saved_sheet", open_saved_sheet)
    seen = {}

    def fake_run(pg, fr, pl, log, **kw):
        seen.update(kw)
        return reattach.ReattachReport(dry_run=False, plan=pl, req_cnt=kw["req_cnt"], state=kw["state"])
    monkeypatch.setattr(reattach, "run", fake_run)
    job.project_no = ""
    plan = reattach.plan_for_job(job)
    assert plan.project_no == "" and "비어 있음" in " ".join(plan.summary_lines())
    report = s.reattach_files(plan, dry_run=False)
    assert not report.blocked and seen["req_cnt"] == "223" and tried == ["202409710003", "202408470003"]
    # 폴더에 과제가 있으면 그 과제만 본다 — 없으면 그대로 멈춤
    tried.clear()
    job.project_no = "202409710003"
    report = s.reattach_files(reattach.plan_for_job(job), dry_run=False)
    assert report.blocked and "청구서가 없습니다" in report.blocked and tried == ["202409710003"]
    # 다른 과제에 둘 이상이면 그 까닭으로 멈춘다
    tried.clear()
    job.project_no = ""

    def many(ctx, project, summary, log, wait, states=(), seq=""):
        tried.append(project)
        if project == "202408470003":
            return None, None, {}, "진행구분이 임시저장 · 보완 인 대표적요 '…' 청구서가 2개입니다"
        return None, None, {}, f"과제 {project} 의 결의서내역(2건)에 대표적요 '{summary}' 청구서가 없습니다"
    monkeypatch.setattr(navigate, "open_saved_sheet", many)
    report = s.reattach_files(reattach.plan_for_job(job), dry_run=False)
    assert report.blocked and "2개입니다" in report.blocked and "없습니다" in report.blocked and tried == ["202409710003", "202408470003"]
