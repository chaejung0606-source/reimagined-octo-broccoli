"""회의록 작업 스레드.

회의 1건에 수십 초~수 분(Claude Code 가 20~35턴)이 걸린다. 화면 스레드에서 돌리면 창이 얼어
담당자는 앱이 죽은 줄 안다. ui/worker.py 와 같은 방식이다 — 명령은 큐로 넘기고 결과는 Qt
시그널로 돌아온다. 다만 브라우저 스레드(worker.py)와 섞지 않는다: 회의록은 브라우저와 무관하고,
Playwright 동기 API 는 시작한 스레드에서만 쓸 수 있다.

백엔드는 minutes/backends 에서 key 로 고른다. 이 파일은 규약(base.py)만 안다 — 백엔드가 늘어도
고치지 않는다.

외부참석자 명단(minutes/externals.py)은 [작업 시작] 때마다 구글 시트의 '외부참석자' 탭에서 다시 읽는다(시트를 못 읽으면 지난번 사본) —
담당자가 명단을 늘려 가며 쓴다("명단은 위 3명부터 시작해서 알려줄게요", 2026-12-14). 시트 부르기도 이 스레드에서 한다(화면이 얼지 않게).
회의 폴더마다의 외부참석자는 [작업 시작] 전에 화면에서 담당자가 정해 run(chosen) 으로 넘긴다 — 이 스레드는 묻지 않고 이어 만든다(앱이 스스로 사람을 넣지 않는다).
앱에서 더한 사람(엑셀 불러오기 · 지정 창에 적은 사람 — externals.add)은 명단을 읽기 전에 시트에 먼저 적는다(externals_add, 2026-12-15).
"""
from __future__ import annotations

import queue
import threading
import traceback
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

from .. import parking_sheet
from ..minutes import backends, externals, logbook, process


@dataclass
class PoolInfo:
    """화면 ② 의 '외부참석자' 줄에 보일 것 — 이름은 담지 않는다(수 · 때 · 까닭만)."""
    count: int = 0
    read_at: str = ""
    gid: str = ""
    sheet_url: str = ""
    note: str = ""           # 이번에 시트를 못 읽은 까닭(지난번 사본을 쓴다) · 연결 안 됨
    connected: bool = False
    pending: int = 0         # 앱에서 더했는데 시트에 아직 적지 못한 사람 수(이 PC 의 사본에는 있다)


def read_pool() -> tuple[externals.Pool, PoolInfo]:
    """시트에서 명단을 읽어 사본으로 — 못 읽으면 지난번 사본을 쓰고 까닭을 note 로."""
    config = parking_sheet.load_config()
    waiting = externals.load().added
    people = None
    if waiting and config.connected:              # 앱에서 더한 사람을 먼저 시트에 — 같은 사람은 스크립트가 다시 적지 않는다
        put = parking_sheet.add_externals([[p.name, p.org] for p in waiting], config)
        if put.ok:
            logbook.log("외부참석자 명단: 앱에서 더한 %d명을 구글 시트에 적음(새 줄 %s)" % (len(waiting), put.note or "0"))
            people = put                          # 적은 뒤의 명단이 같이 온다 — 다시 읽지 않는다
        else:
            logbook.log("외부참석자 명단: 앱에서 더한 %d명을 시트에 적지 못했습니다 — %s" % (len(waiting), put.note))
    if people is None:
        people = parking_sheet.read_externals(config)
    if people.ok:
        pool = externals.remember(people.rows, people.gid)
        logbook.log("외부참석자 명단: 구글 시트에서 %d명 읽음" % len(pool.people))
        note = "" if pool.people else "구글 시트 '외부참석자' 탭이 비어 있습니다 — 이름 · 소속을 적으세요"
    else:
        pool = externals.load()
        logbook.log("외부참석자 명단을 시트에서 읽지 못했습니다%s — %s" % (
            f"(지난번 사본 {len(pool.people)}명을 씁니다)" if pool.people else "", people.note))
        note = people.note
    return pool, PoolInfo(len(pool.people), pool.read_at, pool.gid, people.sheet_url or config.sheet_url, note, config.connected,
                          len(pool.added))


class MinutesWorker(QObject):
    log = Signal(str)
    started = Signal(int)                   # 회의 번호 — 작성 시작
    done = Signal(int, object)              # 회의 번호, minutes.MeetingResult
    skipped = Signal(int, str)              # 회의 번호, 건너뛴 이유(login · limit · balance)
    stopped = Signal(int)                   # 회의 번호 — 사람이 멈춰 하지 않음
    finished = Signal(str, int, int)        # 치명 종류("" 이면 정상), 성공 수, 실패 수
    busy = Signal(bool, str)
    error = Signal(str)
    pool = Signal(object)                   # PoolInfo — 외부참석자 명단을 읽은 뒤

    def __init__(self) -> None:
        super().__init__()
        self._queue: queue.Queue = queue.Queue()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="minutes", daemon=True)
        self._thread.start()

    # ── 화면 스레드에서 부르는 것 ──────────────────────────────────────────
    def run(self, meeting_dirs: list[str], key: str, chosen: dict | None = None) -> None:
        """chosen: {회의 폴더: [externals.Person, …]} — 화면에서 정한 외부참석자(빈 목록이면 회의 자료대로)."""
        self._stop.clear()
        self._queue.put(("run", (list(meeting_dirs), key, dict(chosen or {}))))

    def refresh_pool(self) -> None:
        """② 의 [다시 읽기] — 외부참석자 명단만 시트에서 다시 읽는다."""
        self._queue.put(("pool", ()))

    def request_stop(self) -> None:
        """지금 쓰는 회의를 마치고 멈춘다. 돌고 있는 CLI 를 끊으면 반쪽짜리 결과가 남는다."""
        self._stop.set()

    def shutdown(self, timeout: float = 3.0) -> None:
        self.request_stop()
        self._queue.put(None)
        self._thread.join(timeout)

    # ── 작업 스레드 ─────────────────────────────────────────────────────
    def _loop(self) -> None:
        logbook.set_echo(self.log.emit)
        while True:
            command = self._queue.get()
            if command is None:
                return
            name, args = command
            try:
                getattr(self, "_do_" + name)(*args)
            except Exception as error:  # noqa: BLE001 — 스레드가 죽으면 화면이 '작업 중' 에 멈춘다
                logbook.log("회의록 작업 오류\n" + traceback.format_exc())
                self.error.emit(str(error).splitlines()[0] if str(error) else type(error).__name__)
            finally:
                self.busy.emit(False, "")

    def _do_pool(self) -> None:
        self.busy.emit(True, "외부참석자 명단을 읽는 중…")
        self.pool.emit(read_pool()[1])

    def _do_run(self, meeting_dirs: list[str], key: str, chosen: dict | None = None) -> None:
        backend = backends.get(key)
        self.busy.emit(True, "회의록을 만드는 중…")
        logbook.log("회의록 작업 시작: %d건 · %s" % (len(meeting_dirs), backend.label))
        pool, info = read_pool()
        self.pool.emit(info)
        picker = externals.Picker(pool, chosen=chosen)
        stop, ok_count, fail_count = "", 0, 0
        for index, event, payload in process.run(meeting_dirs, backend, should_stop=self._stop.is_set, externals=picker):
            if event == "start":
                self.started.emit(index)
            elif event == "done":
                if payload.ok:
                    ok_count += 1
                else:
                    fail_count += 1
                    stop = payload.kind or stop
                self.done.emit(index, payload)
            elif event == "skip":
                self.skipped.emit(index, payload)
            elif event == "stopped":
                self.stopped.emit(index)
        logbook.log("회의록 작업 끝: 성공 %d · 실패 %d%s" % (ok_count, fail_count, (" · 중단 " + stop) if stop else ""))
        self.finished.emit(stop, ok_count, fail_count)
