"""회의록 생성 화면 — 회의 폴더를 모아 [작업 시작] 하면 폴더마다 회의록(.hwpx)이 그 안에 생긴다.

할 차례인 단계만 위에서 아래로 떠오른다(ui/flow.py, 담당자 요청 2026-10-21 — "클릭해야 하는 이동 순서대로 하나 둘 떠오르게"):
    ① 회의 폴더 넣기(끌어다 놓기 · 버튼) → ② 확인하고 만들기(AI 플랫폼 · 회의 표 · [N건 작업 시작])
    → ③ 결과(표에서 회의록 더블클릭으로 열기)
① 은 폴더를 더 넣을 수 있게 펼친 채 둔다. 끝난 뒤 폴더를 더 넣으면 다시 ② 차례다.

옛 '회의록 자동 작성 도구' 의 흐름 그대로다. 출력 폴더를 따로 고르지 않는다 — 회의록은 그 회의
자료가 있는 폴더 안에 저장한다. 자료는 선택한 AI 플랫폼으로 전송되므로 화면에 적어 둔다.

AI 플랫폼은 설정(`minutes_backend`)에서 정하고 로그인은 위쪽 바 AI 단추에서 한다(2026-10-14) — 이 화면은
ui/ai_status.py 의 상태를 ② 에 보여 주기만 한다. Claude Code 가 없는 PC 에서는 화면은 보이되 ② 의 안내와 함께
[작업 시작] 이 비활성이다. 확인은 뒤 스레드에서 하므로 화면은 바로 뜬다. 다른 화면은 영향을 받지 않는다.
진행 기록 · 규칙 파일은 머리 오른쪽 [진행 기록] · [도구] 에 둔다 — 늘 펼쳐 두지 않는다.

외부참석자(담당자 2026-12-14 "회의록 생성할 때 이제 외부참석자가 필수" · "회의록을 만들기 전에 폴더별로 외부참석자를 먼저 지정하고 회의록을 만들기 시작,
여러개의 폴더의 경우 여러개의 폴더의 외부참석자를 지정하고 연속으로 회의록 제작"): [작업 시작] 을 누르면 아직 정하지 않은 회의 폴더마다 '외부참석자 지정'
창(ui/external_pick.py)이 차례로 떠 담당자가 실제로 참석한 사람을 구글 시트 '외부참석자' 탭(이름 · 소속)의 명단에서 고르거나 적고(회의 자료에 이미 있으면
'지정 안 함'), 다 정하면 회의록을 멈추지 않고 이어 만든다. 미리 정하려면 표에서 회의를 골라 [외부참석자 지정](여럿이면 같은 사람으로) · 표의 '외부참석자'
칸 두 번 누르기. 앱이 명단에서 스스로 넣지 않는다(minutes/externals.py). ② 에 명단 수 · [명단 열기] · [다시 읽기] · [엑셀에서 불러오기]
(시트 탭이 비었거나 스크립트가 옛 판이어도 이 PC 의 명단에 바로 넣어 지정 창에 보인다 — 2026-12-15).
"""
from __future__ import annotations

import os
import re

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ... import ai, parking_sheet, settings
from ...minutes import externals as minutes_externals
from ...minutes import rules
from ...minutes.backends import claude_cli
from .. import ai_status
from ..art import Art
from ..external_pick import ExternalPickDialog, import_people, pick_file
from ..log_button import LogSendButton, warn
from ..flow import CURRENT, HIDDEN, FlowArea, FlowStep, RestartButton
from ..flowlogic import MINUTES_ORDER, flow_states, minutes_stage
from ..minutes_worker import MinutesWorker, PoolInfo
from ..widgets import Card, ElideLabel, Pill, PillDelegate, WrapLabel, muted_label

# (머리글, 너비). None 이면 남는 폭을 채운다.
COLUMNS = [("상태", 104), ("회의 (폴더)", 320), ("생성된 회의록", 280), ("외부참석자", 240), ("보완요청", None)]
COL_STATUS, COL_DIR, COL_FILE, COL_EXT, COL_NOTE = 0, 1, 2, 3, 4

ROW_STATUS = {
    "waiting": ("대기", "neutral"),
    "running": ("작성 중", "info"),
    "done": ("완료", "success"),
    "failed": ("실패", "danger"),
    "skipped": ("건너뜀", "warning"),
    "stopped": ("안 함", "neutral"),
}

# 회의 폴더로 보지 않는 하위 폴더 — 앱이 만든 결과 · 담당자가 빼 둔 것(카드청구 · 출장증빙과 같은 규칙)
SKIP_SUBDIRS = ("업로드", "기타", "제외", "사용안함", "미사용", "안씀", "이전", "백업", "old", "backup")
# 앱이 만든 회의록 이름 — 'yyyy-mm-dd 요일 안건요약.hwpx'(13절, 같은 이름이 있으면 '-2')
MADE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\s+\S+.*\.(hwpx|docx)$", re.I)


def meeting_subdirs(parent: str) -> list[str]:
    try:
        names = sorted(os.listdir(parent))
    except OSError:
        return []
    return [os.path.join(parent, x) for x in names
            if os.path.isdir(os.path.join(parent, x)) and not x.startswith(".")
            and re.sub(r"\s+", "", x).lower() not in SKIP_SUBDIRS]


def _has_files(folder: str) -> bool:
    try:
        return any(os.path.isfile(os.path.join(folder, x)) and not x.startswith((".", "~$")) for x in os.listdir(folder))
    except OSError:
        return False


def existing_minutes(folder: str) -> str:
    """회의 폴더 바로 아래에 앱이 만든 회의록이 있으면 그 경로(가장 최근 것), 없으면 ''."""
    try:
        made = [os.path.join(folder, x) for x in os.listdir(folder) if MADE_RE.match(x)]
    except OSError:
        return ""
    return max(made, key=os.path.getmtime) if made else ""


GUIDE_START = ("표에서 회의를 확인하고 [작업 시작] 을 누르세요 — 외부참석자를 정하지 않은 회의는 먼저 묻고, 다 정하면 이어 만듭니다"
               "(표의 '외부참석자' 칸을 두 번 누르면 지금 정합니다). 회의 1건에 수십 초에서 몇 분이 걸립니다.")
GUIDE_RUNNING = "회의 1건에 수십 초에서 몇 분이 걸립니다. 다른 탭으로 가도 작업은 이어집니다."
NO_BACKEND = ("이 기능은 Claude Code 가 필요합니다. Claude Code 를 설치한 뒤 [다시 확인] 을 누르세요. "
              "설치했는데도 이 안내가 보이면 컴퓨터를 다시 시작해 보세요.")


class MinutesPage(QWidget):
    busy_changed = Signal(bool)     # 작업 중인지 — 작업 탭의 점이 본다
    need_settings = Signal()        # [설정에서 바꾸기] — AI 플랫폼은 설정에서 고른다
    need_sheet = Signal()           # 외부참석자 명단을 읽을 구글 시트가 연결돼 있지 않을 때 [설정 열기]

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("page")
        self.setAcceptDrops(True)
        self.worker = MinutesWorker()
        self._dirs: list[str] = []
        self._status: list[str] = []
        self._run_rows: list[int] = []        # 이번 작업에 보낸 회의 → 표의 행 (끝난 회의는 다시 보내지 않는다)
        self._results: dict[int, str] = {}
        self._chosen: dict[str, list] = {}     # 회의 폴더 → 정해 둔 외부참석자(externals.Person). 빈 목록 = 지정 안 함(회의 자료대로)
        self._busy = False
        self._running = False
        self._finished = False                # 한 번 돌고 끝났는지 — ③ 결과가 떠오른다(폴더를 더 넣으면 다시 ②)
        self._available: bool | None = None     # None 이면 아직 확인 중
        self._backend_state = ""
        self._backend_note = ""               # AI 를 쓸 수 없을 때 ② 아래에 보일 한 줄
        self._backend_key = ai.chosen("minutes")
        self._done_count = 0
        self._guide = GUIDE_START
        self._folders_open = False            # 폴더를 넣은 뒤 ① 을 다시 편 것([폴더 더 넣기]) — [작업 시작] 하면 다시 접는다

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 18, 24, 26)
        layout.setSpacing(12)
        layout.addLayout(self._build_head())
        self.step_folders = self._build_folders()
        self.step_make = self._build_make()
        self.step_result = self._build_result()
        self.steps = {"folders": self.step_folders, "make": self.step_make, "result": self.step_result}
        self.area = FlowArea()                 # 창이 낮으면 단계가 스크롤된다 — 표가 납작해지지 않게
        self.area.add(self.step_folders)
        self.area.add(self.step_make, 1)
        self.area.add(self.step_result)
        self.area.add(self._build_log(), 1)
        layout.addWidget(self.area, 1)

        w = self.worker
        w.log.connect(self._append_log)
        w.busy.connect(self._on_busy)
        w.started.connect(self._on_started)
        w.done.connect(self._on_done)
        w.skipped.connect(self._on_skipped)
        w.stopped.connect(self._on_stopped)
        w.finished.connect(self._on_finished)
        w.error.connect(self._on_error)
        w.pool.connect(self._show_pool)

        self._on_platform(self.platform.status())
        self._show_pool(self._cached_pool())
        self.worker.refresh_pool()             # 시트에서 명단을 다시 읽는다(뒤 스레드) — 그동안은 지난번 사본

    # ── 구성 ────────────────────────────────────────────────────────────
    def _build_head(self) -> QHBoxLayout:
        """머리 — 그림 · 제목 · 한 줄 설명 / 오른쪽에 지금 상태 · [진행 기록] · [도구]."""
        head = QHBoxLayout()
        head.setSpacing(10)
        head.addWidget(Art("meeting", 52), 0, Qt.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = QLabel("회의록 생성")
        title.setObjectName("pageTitle")
        texts.addWidget(title)
        self.page_desc = muted_label(
            "회의 자료 폴더마다 정산용 회의록(.hwpx)을 만들어 그 폴더 안에 저장합니다. "
            "자료는 선택한 AI 플랫폼으로 전송됩니다.")
        texts.addWidget(self.page_desc)
        head.addLayout(texts, 1)
        self.state_pill = Pill("준비", "neutral")
        head.addWidget(self.state_pill, 0, Qt.AlignVCenter)
        self.log_button = QPushButton("진행 기록")
        self.log_button.setObjectName("ghost")
        self.log_button.setCheckable(True)
        self.log_button.setToolTip("앱이 한 일을 차례로 적은 기록을 아래에 펼칩니다")
        self.log_button.toggled.connect(self._toggle_log)
        head.addWidget(self.log_button, 0, Qt.AlignVCenter)
        head.addWidget(LogSendButton("회의록 생성"), 0, Qt.AlignVCenter)
        tools = QPushButton("도구")
        tools.setObjectName("ghost")
        menu = QMenu(tools)
        rules_action = menu.addAction("규칙 파일 열기", self._open_rules)
        rules_action.setToolTip("회의록 작성 규칙(문체·판단 기준). 저장만 하면 다음 작업부터 반영됩니다.")
        menu.setToolTipsVisible(True)
        menu.addAction("로그 파일 열기", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(settings.log_path()))))
        tools.setMenu(menu)
        head.addWidget(tools, 0, Qt.AlignVCenter)
        return head

    def _build_folders(self) -> FlowStep:
        """① 회의 폴더 넣기 — 끌어다 놓기 칸 + 버튼. 폴더를 더 넣을 수 있게 펼친 채 둔다."""
        step = FlowStep("1", "회의 폴더를 넣으세요", edit_text="폴더 더 넣기")
        step.edit.connect(self._open_folders)
        self.drop_zone = QFrame()
        self.drop_zone.setObjectName("dropZone")
        row = QHBoxLayout(self.drop_zone)
        row.setContentsMargins(18, 10, 14, 10)
        row.setSpacing(12)
        row.addWidget(Art("archive", 52), 0, Qt.AlignVCenter)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        hint = QLabel("여기에 회의 폴더를 끌어다 놓으세요")
        hint.setObjectName("cardTitle")
        texts.addWidget(hint)
        texts.addWidget(muted_label("폴더 1개 = 회의 1건. 상위 폴더를 넣으면 그 안의 하위 폴더마다 1건으로 봅니다."))
        row.addLayout(texts, 1)
        self.add_one_button = QPushButton("회의 폴더 추가")
        self.add_one_button.setObjectName("primary")
        self.add_one_button.clicked.connect(self._add_one)
        self.add_parent_button = QPushButton("상위 폴더 추가")
        self.add_parent_button.clicked.connect(self._add_parent)
        for button in (self.add_one_button, self.add_parent_button):
            row.addWidget(button, 0, Qt.AlignVCenter)
        step.add(self.drop_zone)
        return step

    def _build_make(self) -> FlowStep:
        """② 확인하고 만들기 — AI 플랫폼 · 회의 표 · [N건 작업 시작]."""
        step = FlowStep("2", "회의를 확인하고 회의록을 만드세요", editable=False)
        self.clear_button = QPushButton("목록 비우기")
        self.clear_button.setObjectName("ghost")
        self.clear_button.clicked.connect(self._clear)
        step.add_side(self.clear_button)
        self.platform = ai_status.PlatformRow("minutes")
        self.platform.changed.connect(self._on_platform)
        self.platform.settings_requested.connect(self.need_settings.emit)
        step.add(self.platform)
        step.add(self._build_externals())
        step.add(self._build_table(), 1)
        row = QHBoxLayout()
        row.setSpacing(10)
        self.start_button = QPushButton("작업 시작")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self._start)
        row.addWidget(self.start_button)
        self.stop_button = QPushButton("멈추기")
        self.stop_button.setObjectName("danger")
        self.stop_button.setToolTip("지금 쓰는 회의를 마치고 멈춥니다")
        self.stop_button.clicked.connect(self._stop)
        row.addWidget(self.stop_button)
        self.progress = QProgressBar()
        self.progress.setObjectName("thinBar")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        row.addWidget(self.progress, 1, Qt.AlignVCenter)     # 남는 폭만큼 — 폭을 숫자로 박지 않는다
        self.progress_label = QLabel("0 / 0")
        self.progress_label.setObjectName("muted")
        row.addWidget(self.progress_label, 0, Qt.AlignVCenter)
        step.add_layout(row)
        return step

    def _build_externals(self) -> QWidget:
        """② 의 '외부참석자' 한 줄 — 명단 수 · 언제 읽었는지 · [명단 열기] · [다시 읽기]. 명단의 이름은 보이지 않는다(시트에서 본다)."""
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        label = QLabel("외부참석자")
        label.setObjectName("fieldLabel")
        row.addWidget(label)
        self.ext_pill = Pill("확인 중", "neutral")
        row.addWidget(self.ext_pill, 0, Qt.AlignVCenter)
        self.ext_note = ElideLabel("")
        self.ext_note.setObjectName("muted")
        row.addWidget(self.ext_note, 1)
        self.ext_open = QPushButton("명단 열기")
        self.ext_open.setObjectName("ghost")
        self.ext_open.clicked.connect(self._open_pool)
        row.addWidget(self.ext_open)
        self.ext_reload = QPushButton("다시 읽기")
        self.ext_reload.setObjectName("ghost")
        self.ext_reload.setToolTip("구글 시트 '외부참석자' 탭을 다시 읽습니다 — [작업 시작] 때도 저절로 다시 읽습니다")
        self.ext_reload.clicked.connect(self._reload_pool)
        row.addWidget(self.ext_reload)
        self.ext_import = QPushButton("엑셀에서 불러오기")
        self.ext_import.setObjectName("ghost")
        self.ext_import.setToolTip("이름 · 소속 칸이 있는 엑셀을 골라 외부참석자 명단에 넣습니다 — 이 PC 에 바로 넣고 구글 시트 '외부참석자' 탭에도 적습니다")
        self.ext_import.clicked.connect(self._import_pool)
        row.addWidget(self.ext_import)
        self.ext_assign = QPushButton("외부참석자 지정")
        self.ext_assign.setToolTip("표에서 고른 회의(여럿이면 같은 사람)의 외부참석자를 정합니다 — 고르지 않았으면 아직 정하지 않은 회의를 차례로 묻습니다.\n"
                                   "[작업 시작] 때도 정하지 않은 회의를 먼저 묻습니다")
        self.ext_assign.clicked.connect(self._assign_selected)
        row.addWidget(self.ext_assign)
        return box

    @staticmethod
    def _cached_pool() -> PoolInfo:
        pool, config = minutes_externals.load(), parking_sheet.load_config()
        return PoolInfo(len(pool.people), pool.read_at, pool.gid, config.sheet_url, "", config.connected, len(pool.added))

    def _show_pool(self, info: PoolInfo) -> None:
        self._pool_info = info
        if not info.connected:
            pill = ("시트 연결 안 됨", "warning")
            text = ("구글 시트가 연결돼 있지 않아 외부참석자 명단을 읽지 못합니다 — [설정 열기] → '구글 시트 연동'"
                    + (f" (이 PC 의 명단 {info.count}명을 씁니다)" if info.count else ""))
        elif info.count:
            pill = (f"명단 {info.count}명", "success")
            text = ("회의록을 만들기 전에 회의마다 실제로 참석한 외부참석자를 이 명단에서 고르거나 적습니다"
                    + (f" · {info.read_at[5:]} 읽음" if info.read_at else "")
                    + (f" · 시트에 아직 적지 못한 {info.pending}명은 이 PC 에만 있습니다" if info.pending else "")
                    + (f" · ⚠ {info.note}" if info.note else ""))
        else:
            pill = ("명단 없음", "warning")
            text = ((info.note + " — ") if info.note else "") + (
                "[엑셀에서 불러오기] 로 이름 · 소속이 든 엑셀을 고르거나 구글 시트 '외부참석자' 탭에 적은 뒤 [다시 읽기] 를 누르세요")
        self.ext_pill.set_status(*pill)
        self.ext_note.setText(text)
        self.ext_note.setToolTip(text)
        self.ext_open.setText("명단 열기" if info.connected else "설정 열기")
        self.ext_open.setToolTip("구글 시트의 '외부참석자' 탭을 엽니다 — 한 줄에 한 사람, 이름 · 소속" if info.connected
                                 else "설정의 '구글 시트 연동' 칸으로 갑니다")
        self.ext_reload.setEnabled(not self._running)
        self.ext_import.setEnabled(not self._running)

    def _open_pool(self) -> None:
        info = self._pool_info
        if not info.connected or not info.sheet_url:
            self.need_sheet.emit()
            return
        url = info.sheet_url.split("#")[0] + (f"#gid={info.gid}" if info.gid else "")
        QDesktopServices.openUrl(QUrl(url))

    def _reload_pool(self) -> None:
        if self._running:
            return
        self.ext_pill.set_status("읽는 중", "info")
        self.ext_reload.setEnabled(False)
        self.worker.refresh_pool()

    def _import_pool(self, path: str = "") -> None:
        """[엑셀에서 불러오기] — 이름 · 소속 칸이 있는 엑셀을 명단에 넣고(이 PC) 시트에도 적는다."""
        if self._running:
            return
        path = path or pick_file(self)
        if not path:
            return
        added, text = import_people(path)
        self._show_pool(self._cached_pool())
        self.ext_note.setText(text)
        self.ext_note.setToolTip(text)
        if added:
            self._reload_pool()                    # 시트에 적고 다시 읽는다(뒤 스레드)
        QMessageBox.information(self, "외부참석자 명단", text)

    def _build_result(self) -> FlowStep:
        """③ 결과 — 한 번 돌고 끝나면. 회의록은 ② 의 표에서 더블클릭으로 연다."""
        step = FlowStep("3", "결과", editable=False)
        self.result_state = Pill("", "neutral")
        step.add_side(self.result_state)
        self.restart_button = RestartButton(self.start_over, self._restart_question)
        step.add_side(self.restart_button)
        self.result_text = WrapLabel("")
        self.result_text.setObjectName("body")
        step.add(self.result_text)
        return step

    def _toggle_log(self, on: bool) -> None:
        self.log_card.setVisible(on)
        self._sync_flow()
        if on:
            self.area.show_to(self.log_card)

    def _build_log(self) -> QWidget:
        """진행 기록 — 머리의 [진행 기록] 을 눌렀을 때만 아래에 펼친다."""
        self.log_card = Card(margins=(16, 10, 16, 12))
        self.log_view = QPlainTextEdit()
        self.log_view.setObjectName("foldLog")
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(3000)
        self.log_card.add(self.log_view, 1)
        self.log_card.hide()
        return self.log_card

    def _build_table(self) -> QWidget:
        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([name for name, _ in COLUMNS])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)      # 여러 회의를 골라 같은 외부참석자로 정한다
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)      # 실패 사유가 앞부터 읽히게
        self.table.setSortingEnabled(False)   # 작업 순서와 행 번호가 어긋나지 않게
        self.table.setItemDelegateForColumn(COL_STATUS, PillDelegate(self.table))
        self.table.itemDoubleClicked.connect(self._open_result)
        # 창이 낮아도 회의 몇 줄은 보이게 — 픽셀이 아니라 줄 높이로(넘치면 단계 칸이 스크롤된다)
        self.table.setMinimumHeight(self.table.verticalHeader().defaultSectionSize() * 4
                                    + self.table.horizontalHeader().sizeHint().height())
        head = self.table.horizontalHeader()
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        head.setStretchLastSection(True)
        head.setHighlightSections(False)
        for col, (_, width) in enumerate(COLUMNS):
            head.setSectionResizeMode(col, QHeaderView.Interactive)
            if width:
                self.table.setColumnWidth(col, width)
        return self.table

    # ── 상태 ────────────────────────────────────────────────────────────
    def _sync_buttons(self) -> None:
        running = self._running
        can_edit = not running
        for button in (self.add_one_button, self.add_parent_button):
            button.setEnabled(can_edit)
        self.platform.set_enabled_for_run(can_edit)
        self.ext_reload.setEnabled(can_edit)
        self.ext_assign.setEnabled(can_edit and bool(self._todo_rows()))
        self.clear_button.setEnabled(can_edit and bool(self._dirs))
        self.restart_button.setEnabled(can_edit)
        self.start_button.setEnabled(can_edit and bool(self._dirs) and self._available is True)
        todo = len(self._todo_rows())
        self.start_button.setText("작업 중…" if running else "작업 시작" if not self._dirs or not todo
                                  else f"{todo}건 작업 시작" if todo == len(self._dirs) else f"남은 {todo}건 작업 시작")
        self.stop_button.setVisible(running)
        self.stop_button.setEnabled(running)
        self._sync_flow()

    def _sync_flow(self) -> None:
        """할 차례인 단계만 — 폴더가 없으면 ① 만, 넣으면 ② 가, 한 번 돌고 끝나면 ③ 이 떠오른다(ui/flowlogic.minutes_stage)."""
        stage = minutes_stage(bool(self._dirs), self._finished and not self._running)
        # 폴더를 넣으면 ① 은 '회의 N건' 한 줄로 접힌다 — [폴더 더 넣기] 로 다시 편다(끌어다 놓기는 언제든 된다)
        keep = ("make", "folders") if self._folders_open else ("make",)
        states = flow_states(MINUTES_ORDER, stage, keep_open=keep)
        notes = {"folders": "회의록은 각 회의 폴더 안에 만들어집니다. 기존 파일은 덮어쓰지 않습니다.",
                 "make": self._backend_note or self._guide}
        summaries = {"folders": f"회의 {len(self._dirs)}건"}
        for key, step in self.steps.items():
            step.set_state(states[key], summaries.get(key))
            step.set_note(notes.get(key, "") if states[key] == CURRENT or (key == "make" and self._backend_note) else "")
        self.step_folders.edit_button.setEnabled(not self._running)
        self.step_make.title.setText(f"회의 {len(self._dirs)}건을 확인하고 회의록을 만드세요" if self._dirs
                                     else "회의를 확인하고 회의록을 만드세요")
        self.area.filler.setVisible(states["make"] == HIDDEN and not self.log_card.isVisible())
        self.clear_button.setVisible(bool(self._dirs))       # 단계가 오른쪽 것을 다시 보이게 하므로 그 뒤에

    def _open_folders(self) -> None:
        if self._running:
            return
        self._folders_open = True
        self._sync_flow()

    def _set_state(self, text: str, status: str, guide: str | None = None) -> None:
        self.state_pill.set_status(text, status)
        if guide is not None:
            self._guide = guide
            self._sync_flow()

    def _set_result(self, text: str, tone: str, lines: str) -> None:
        self._finished = True
        self.result_state.set_status(text, tone)
        self.result_text.setText(lines)
        self._sync_flow()
        self.area.show_to(self.step_result)

    def _set_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, max(total, 1))
        self.progress.setValue(done)
        self.progress_label.setText(f"{done} / {total}")

    def _set_status(self, row: int, status: str, file_text: str = "", note: str = "", external: str = "") -> None:
        if row >= len(self._status):
            return
        self._status[row] = status
        text, tone = ROW_STATUS[status]
        item = QTableWidgetItem(text)
        item.setData(PillDelegate.ROLE, tone)
        self.table.setItem(row, COL_STATUS, item)
        if not external and status != "done":
            external = self._choice_text(row)        # 아직 만들지 않은 회의 — 정해 둔 외부참석자
        for col, value in ((COL_FILE, file_text), (COL_EXT, external), (COL_NOTE, note)):
            cell = QTableWidgetItem(value)
            cell.setToolTip(value)
            self.table.setItem(row, col, cell)

    # ── 다른 화면이 묻는 것 ────────────────────────────────────────────
    def is_running(self) -> bool:
        return self._running

    def resumable(self) -> tuple[bool, str]:
        """홈 '이어서 작업하기' — 지금 쓰는 중일 때만. 목록만 모아 둔 것은 아직 시작 안 한 것이다."""
        if self._running:
            remaining = sum(1 for s in self._status if s in ("waiting", "running"))
            return True, f"작성 중 · 남은 {remaining}건"
        return False, ""

    # ── 회의 폴더 목록 ───────────────────────────────────────────────────
    def add_meeting_dir(self, path: str) -> bool:
        path = os.path.abspath(path)
        if not os.path.isdir(path) or path in self._dirs or self._running:
            return False
        self._dirs.append(path)
        self._status.append("waiting")
        self._finished = False                 # 폴더를 더 넣으면 다시 ② 차례
        row = self.table.rowCount()
        self.table.setRowCount(row + 1)
        # 폴더 이름이 먼저 보이게 — 긴 전체 경로는 끝이 잘려 정작 회의 이름이 안 보인다
        name = QTableWidgetItem(f"{os.path.basename(path)}  ·  {os.path.dirname(path)}")
        name.setToolTip(path)
        self.table.setItem(row, COL_DIR, name)
        made = existing_minutes(path)
        if made:
            # 이미 회의록이 있는 회의 — 다시 보내면 사용량을 다시 쓰고 '-2' 회의록이 생긴다(2026-11-16 검수: 상위 폴더를 달마다 넣으면 지난 회의가
            # 모두 '대기' 로 들어왔다). '완료' 로 두어 [작업 시작] 이 건너뛴다. 다시 만들려면 그 회의록을 옮기고 폴더를 다시 넣는다
            self._status[-1] = "done"
            self._results[row] = made
            self._set_status(row, "done")
            self.table.setItem(row, COL_FILE, QTableWidgetItem(os.path.basename(made)))
            note = QTableWidgetItem("회의록이 이미 있어 건너뜁니다 — 다시 만들려면 그 파일을 옮긴 뒤 폴더를 다시 넣으세요")
            note.setToolTip(made)
            self.table.setItem(row, COL_NOTE, note)
            self._set_progress(0, len(self._dirs))
            self._sync_buttons()
            return True
        self._set_status(row, "waiting")
        self._set_progress(0, len(self._dirs))
        self._sync_buttons()
        return True

    def _add_one(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "회의 자료가 들어 있는 폴더 선택")
        if path:
            self.add_meeting_dir(path)

    def _add_parent(self) -> None:
        parent = QFileDialog.getExistingDirectory(self, "여러 회의 폴더가 들어 있는 '상위' 폴더 선택")
        if not parent:
            return
        subs = meeting_subdirs(parent)
        if not subs:
            QMessageBox.information(self, "안내", "선택한 폴더 안에 회의 폴더(하위 폴더)가 없습니다.")
            return
        for sub in subs:
            self.add_meeting_dir(sub)

    def _clear(self) -> None:
        if self._running:
            return
        self._dirs, self._status, self._results = [], [], {}
        self._chosen = {}
        self._finished = False
        self._folders_open = False
        self.table.setRowCount(0)
        self._set_progress(0, 0)
        self._set_state("준비", "neutral", GUIDE_START)
        self._sync_buttons()

    def _restart_question(self) -> str:
        """[새로 시작] 을 누르면 묻는 글 — 아직 만들지 않은(실패 · 건너뜀) 회의가 목록에서 빠질 때만."""
        todo = len(self._todo_rows())
        if not todo:
            return ""
        return (f"아직 회의록을 만들지 않은 회의 {todo}건이 목록에서 빠집니다(만든 회의록 파일은 그대로입니다).\n\n"
                "목록을 비우고 ① 회의 폴더 넣기부터 새로 시작할까요?")

    def start_over(self) -> None:
        """③ [새로 시작] — 회의 목록을 비우고 ① 부터(담당자 2026-11-16). 만든 회의록은 회의 폴더에 그대로 있다."""
        if self._running:
            return
        self._clear()
        self.area.to_top()

    # 끌어다 놓기 — 로컬 폴더만 받는다
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if not self._running and any(os.path.isdir(u.toLocalFile()) for u in event.mimeData().urls()):
            event.acceptProposedAction()
            self._set_drop_active(True)

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._set_drop_active(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._set_drop_active(False)
        added = 0
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            subs = meeting_subdirs(path) if os.path.isdir(path) and not _has_files(path) else []
            # 상위 폴더(하위 폴더만 있고 바로 아래 파일이 없음)를 끌어다 놓으면 회의 1건으로 넣지 않고 하위 폴더마다 — 안내 글과 같게.
            # 전에는 회의 1건으로 들어가 여러 회의를 섞은 회의록 하나가 만들어졌다(2026-11-16 검수)
            if subs:
                added += sum(1 for sub in subs if self.add_meeting_dir(sub))
            elif self.add_meeting_dir(path):
                added += 1
        if added:
            event.acceptProposedAction()

    def _set_drop_active(self, on: bool) -> None:
        self.drop_zone.setProperty("active", on)
        self.drop_zone.style().unpolish(self.drop_zone)
        self.drop_zone.style().polish(self.drop_zone)

    # ── AI 플랫폼 ────────────────────────────────────────────────────────
    def _on_platform(self, status: ai.Status) -> None:
        """설정에서 고른 플랫폼의 상태가 바뀔 때마다(ui/ai_status.py). 작업 중에는 쓰던 플랫폼 그대로 간다."""
        if self._running:
            return
        self._backend_key = status.key
        self._backend_state = status.state
        if status.state == ai.CHECKING:
            self._available = None
        else:
            self._available = status.usable
        if status.state in (ai.MISSING, ai.ERROR):
            # ② 아래에 보인다 — 화면은 그대로 두고 [작업 시작] 만 막는다
            self._backend_note = (NO_BACKEND if status.key == claude_cli.ClaudeCliBackend.key and status.state == ai.MISSING
                                  else status.note or "AI 플랫폼을 확인하지 못했습니다. [다시 확인] 을 눌러 보세요.")
        else:
            self._backend_note = ""
        self._sync_buttons()

    def _open_rules(self) -> None:
        rules.load_rules()          # 파일이 없으면 기본 규칙으로 만들어 둔다
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(settings.minutes_rules_path())))

    # ── 동작 ────────────────────────────────────────────────────────────
    def _start(self) -> None:
        if self._running or not self._dirs or self._available is not True:
            return
        if self._backend_state == ai.NO_LOGIN:
            # 이 확인은 틀릴 수 있으므로 막지 않고 물어본다.
            if QMessageBox.question(self, "로그인 확인", claude_cli.LOGIN_HELP,
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        # 이미 회의록을 만든 회의는 다시 보내지 않는다 — 멈춘 뒤 [작업 시작] 을 다시 누르면 앞 회의까지 또 만들어 '-2' 회의록이
        # 생기고 AI 사용량을 다시 썼다(2026-10-14 점검). 다시 만들려면 목록을 비우고 다시 넣는다.
        todo = self._todo_rows()
        if not todo:
            QMessageBox.information(self, "작업 시작", "목록의 회의록을 모두 만들었습니다(또는 이미 있습니다).\n"
                                    "다시 만들려면 그 회의 폴더의 회의록 파일을 다른 곳으로 옮기고 [목록 비우기] 뒤 폴더를 다시 넣으세요.")
            return
        # 외부참석자는 만들기 전에 회의 폴더마다 정한다 — 다 정한 뒤에는 멈추지 않고 이어 만든다(담당자 2026-12-14)
        if not self._ask_undecided(todo):
            return
        label = ai.label_of(self._backend_key)
        made = sum(1 for status in self._status if status == "done")
        picked = sum(1 for row in todo if self._chosen.get(self._dirs[row]))
        external = (f"외부참석자: 지정 {picked}건" + (f" · 회의 자료대로 {len(todo) - picked}건" if len(todo) > picked else "")
                    + " — 다 정했으니 멈추지 않고 이어 만듭니다.\n")
        answer = QMessageBox.question(
            self, "작업 시작",
            f"회의 {len(todo)}건의 자료가 '{label}' 로 전송되어 회의록이 만들어집니다.\n"
            + (f"회의록이 이미 있는 {made}건은 건너뜁니다.\n" if made else "")
            + external
            + "회의록은 각 회의 폴더 안에 저장되며 기존 파일은 덮어쓰지 않습니다.\n\n시작할까요?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if answer != QMessageBox.Yes:
            return
        self._running = True
        self._finished = False
        self._folders_open = False
        self._run_rows = todo
        self._done_count = 0
        for row in todo:
            self._results.pop(row, None)
            self._set_status(row, "waiting")
        self._set_progress(0, len(todo))
        self._set_state("작성 중", "info", GUIDE_RUNNING)
        self._sync_buttons()
        self.busy_changed.emit(True)
        self.worker.run([self._dirs[row] for row in todo], self._backend_key,
                        {self._dirs[row]: list(self._chosen.get(self._dirs[row]) or []) for row in todo})

    def _todo_rows(self) -> list[int]:
        return [row for row, status in enumerate(self._status) if status != "done"]

    # ── 외부참석자 정하기 — [작업 시작] 전에 회의 폴더마다(담당자 2026-12-14) ─────────────────
    def _choice_text(self, row: int) -> str:
        """표의 '외부참석자' 칸 — 아직 만들지 않은 회의에 정해 둔 것."""
        if row >= len(self._dirs):
            return ""
        chosen = self._chosen.get(self._dirs[row])
        if chosen is None:
            return "정하지 않음 — [작업 시작] 때 묻습니다"
        if not chosen:
            return "지정 안 함 — 회의 자료대로"
        return "지정: " + ", ".join(p.label() for p in chosen)

    def _show_choice(self, row: int) -> None:
        text = self._choice_text(row)
        cell = QTableWidgetItem(text)
        cell.setToolTip(text)
        self.table.setItem(row, COL_EXT, cell)

    def _assign(self, rows: list[int], step: str = "") -> bool:
        """rows 의 회의에 같은 외부참석자를 정하는 창 — 취소하면 False(정한 것은 그대로)."""
        rows = [r for r in rows if r in self._todo_rows()]
        if not rows:
            return True
        current = self._chosen.get(self._dirs[rows[0]]) or []
        dialog = ExternalPickDialog([os.path.basename(self._dirs[r]) for r in rows], minutes_externals.load().people,
                                    current, step, self)
        dialog.exec()
        if getattr(dialog, "changed", False):      # 엑셀 · 적은 사람을 명단에 더했다 — 시트에 적고 다시 읽는다
            self._show_pool(self._cached_pool())
            self._reload_pool()
        if dialog.outcome == "cancel":
            return False
        for r in rows:
            self._chosen[self._dirs[r]] = list(dialog.people)
            self._show_choice(r)
        return True

    def _assign_selected(self) -> None:
        """[외부참석자 지정] — 표에서 고른 회의(여럿이면 같은 사람), 고르지 않았으면 아직 정하지 않은 회의를 차례로."""
        if self._running:
            return
        rows = sorted({i.row() for i in self.table.selectedIndexes()} & set(self._todo_rows()))
        if rows:
            self._assign(rows)
        else:
            self._ask_undecided(self._todo_rows())

    def _ask_undecided(self, rows: list[int]) -> bool:
        """아직 정하지 않은 회의를 하나씩 묻는다 — 취소하면 거기서 멈추고 False."""
        undecided = [r for r in rows if self._dirs[r] not in self._chosen]
        for k, row in enumerate(undecided, 1):
            self.table.selectRow(row)
            self.table.scrollToItem(self.table.item(row, COL_DIR))
            if not self._assign([row], f"{k}/{len(undecided)}" if len(undecided) > 1 else ""):
                return False
        return True

    def _row(self, index: int) -> int:
        """작업 스레드의 회의 번호(이번에 보낸 것 중 몇 번째) → 표의 행."""
        return self._run_rows[index] if 0 <= index < len(self._run_rows) else index

    def _stop(self) -> None:
        self.worker.request_stop()
        self.stop_button.setEnabled(False)
        self._set_state("멈추는 중", "warning", "지금 쓰는 회의를 마치면 멈춥니다…")

    def _open_result(self, item: QTableWidgetItem) -> None:
        if item.column() == COL_EXT and item.row() in self._todo_rows() and not self._running:
            self._assign([item.row()])                 # 아직 만들지 않은 회의의 '외부참석자' 칸 — 정하기
            return
        path = self._results.get(item.row())
        if path and os.path.exists(path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    # ── 작업 스레드 신호 ─────────────────────────────────────────────────
    def _append_log(self, text: str) -> None:
        self.log_view.appendPlainText(text)

    def _on_busy(self, busy: bool, message: str) -> None:
        self._busy = busy
        bar = getattr(self.window(), "statusBar", None)      # 창 밖(시험)에서는 상태 줄이 없다
        if bar is None:
            return
        if message:
            bar().showMessage(message)
        elif not busy:
            bar().clearMessage()

    def _advance(self) -> None:
        self._done_count += 1
        self._set_progress(self._done_count, len(self._run_rows) or len(self._dirs))

    def _on_started(self, index: int) -> None:
        row = self._row(index)
        self._set_status(row, "running")
        self.table.scrollToItem(self.table.item(row, COL_STATUS))

    def _on_done(self, index: int, result) -> None:
        row = self._row(index)
        if result.ok:
            self._results[row] = result.info
            receipts = getattr(result, "receipts", 0)       # 회의록 아래 '기타' 칸에 붙인 카드 영수증(minutes/receipt.py)
            self._set_status(row, "done", os.path.basename(result.info)
                             + (f" · 기타 칸에 영수증 {receipts}장" if receipts else ""), result.note,
                             getattr(result, "external", ""))      # 회의록마다 외부참석자(minutes/externals.py)
        else:
            self._set_status(row, "failed", "⚠ " + result.info)
        self._advance()

    def _on_skipped(self, index: int, _kind: str) -> None:
        self._set_status(self._row(index), "skipped", "⚠ 앞의 오류로 건너뜀 (해결 후 다시 시작)")
        self._advance()

    def _on_stopped(self, index: int) -> None:
        self._set_status(self._row(index), "stopped", "멈춰서 하지 않음")
        self._advance()

    def _on_finished(self, stop: str, ok_count: int, fail_count: int) -> None:
        self._running = False
        self._on_platform(self.platform.status())       # 도는 동안 바뀐 설정·로그인 상태를 이제 반영
        self.busy_changed.emit(False)
        summary = f"완료 {ok_count}건 · 실패 {fail_count}건"
        lacking = sum(1 for row in self._run_rows if (self.table.item(row, COL_EXT) or QTableWidgetItem("")).text().startswith("⚠"))
        if lacking:
            # 외부참석자는 회의록마다 1명 이상이어야 한다(담당자 2026-12-14) — 자료에 없고 정하지도 않은 회의록이 있으면 결과 줄에 남긴다
            summary += (f" · ⚠ 외부참석자가 없는 회의록 {lacking}건 — 실제로 참석한 외부 사람이 있었으면 그 회의록 파일을 옮기고 "
                        "폴더를 다시 넣어 외부참석자를 정한 뒤 다시 만드세요")
        self._sync_buttons()
        if stop == "login":
            self._set_state("로그인 필요", "danger", "")
            self._set_result("로그인 필요", "danger", summary + " — 로그인이 풀려 남은 회의를 건너뛰었습니다. 로그인한 뒤 위 "
                             "[작업 시작] 을 다시 누르세요(남은 회의만 합니다 · 목록은 그대로 두셔도 됩니다).")
            status = ai_status.instance()
            status.mark(self._backend_key, ai.NO_LOGIN, "작업 중 로그인이 풀렸습니다")
            if QMessageBox.question(
                    self, "로그인이 풀렸습니다",
                    f"{ai.short_label(self._backend_key)} 로그인이 풀려 있어 회의록을 만들지 못했습니다.\n\n지금 로그인 창을 열까요?\n"
                    "(로그인을 마치면 위쪽 AI 단추가 '로그인됨' 으로 바뀝니다. 그 뒤 [작업 시작] 을 다시 누르시면 됩니다. "
                    "목록은 그대로 두셔도 됩니다.)",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes) == QMessageBox.Yes:
                status.login(self, self._backend_key)
            return
        if stop == "limit":
            self._set_state("한도 초과", "danger", "")
            self._set_result("한도 초과", "danger", summary + " — 한도가 풀린 뒤 위 [작업 시작] 을 다시 누르세요.")
            QMessageBox.information(
                self, "사용 한도 초과",
                "Claude 사용 한도에 걸려 남은 회의를 건너뛰었습니다.\n\n한도가 풀린 뒤 [작업 시작] 을 다시 누르세요.\n"
                "(이미 만들어진 회의록은 그대로 남아 있습니다.)")
            return
        if stop == "balance":
            self._set_state("잔액 부족", "danger", "")
            self._set_result("잔액 부족", "danger", summary + " — 결제 상태를 확인한 뒤 위 [작업 시작] 으로 다시 시작하세요.")
            QMessageBox.information(
                self, "잔액 부족", "Claude 잔액이 부족해 남은 회의를 건너뛰었습니다.\n\n결제 상태를 확인한 뒤 [작업 시작] 을 다시 누르세요.")
            return
        stopped = any(s == "stopped" for s in self._status)
        if fail_count:
            self._set_state("일부 실패", "danger", "")
            self._set_result("일부 실패", "danger", summary + ". 실패한 건은 위 표의 사유를 확인하고 위 [작업 시작] 으로 남은 회의를 다시 하세요.")
        elif stopped:
            self._set_state("멈춤", "warning", "")
            self._set_result("멈춤", "warning", summary + ". 남은 회의는 위 [작업 시작] 으로 이어서 할 수 있습니다.")
        else:
            self._set_state("완료", "success", "")
            self._set_result("완료", "success", summary + ". 회의록은 각 회의 폴더 안에 있습니다 — 위 표에서 더블클릭하면 열립니다. "
                             "한글에서 열어 확인하세요.")
            QMessageBox.information(self, "완료", "작업이 끝났습니다.\n\n회의록은 각 회의 폴더 안에 만들어졌습니다.")

    def _on_error(self, message: str) -> None:
        self._running = False
        self._on_platform(self.platform.status())
        self.busy_changed.emit(False)
        self._set_state("오류", "danger", "")
        self._set_result("오류", "danger", message)
        self._sync_buttons()
        warn(self, "문제가 생겼습니다", message, "회의록 생성", "자세한 내용은 머리의 [진행 기록] 과 로그 파일에 있습니다.")

    def resizeEvent(self, event) -> None:  # noqa: N802
        """창이 낮으면 설명 줄을 접어 표에 자리를 준다."""
        super().resizeEvent(event)
        self.page_desc.setVisible(self.height() >= 600)

    def shutdown(self) -> None:
        self.worker.shutdown()
