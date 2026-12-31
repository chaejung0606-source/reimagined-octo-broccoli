"""일반청구 화면 오른쪽 칸의 '첨부만 다시 올리기' 패널 — ① 에서 '첨부만 다시 올리기' 카드로 넣은 폴더를 고르면 보인다.

담당자 요청(2026-12-11): "일반청구에서 이미 등록된 청구서의 첨부문서만 바꾸는 기능을 장학금, 카드 등 처럼 따로 카드를" ·
"공통증빙, 개별증빙으로 폴더에 서류 정리" · "개별증빙은 이름, 사번or학번 등으로 구별". 이 패널은 한 폴더(claims.reattach.FolderSet)를
보여 주고 ERP 의 그 청구서(결의번호 · 대표적요)를 적게 할 뿐이다 — 줄마다 어느 파일을 붙일지는 ERP 청구내역을 읽은 뒤 정한다(reattach.folder_rows).
ERP 에서 하는 일은 화면(pages/claim.py)이 브라우저 스레드에 맡긴다.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...claims import reattach
from ..widgets import Field, WrapLabel, muted_label

COLUMNS = [("구분", 76), ("이름 · 번호", 150), ("파일", 52), ("파일 이름", None)]

HOW = ("앱이 그 과제의 결의서내역에서 이 청구서(임시저장 · 보완요청)를 찾아 열고, 청구내역 줄마다 소득자(입금처)의 이름 · 학번 · 사번을 읽어 "
       "개별증빙을 그 사람의 줄에 나눕니다 — 파일 이름에 이름이 둘이면 맨 앞의 이름. 공통증빙은 모든 줄에 붙습니다. "
       "개별증빙이 없는 사람의 줄도 첨부를 지우고 공통증빙만 다시 올립니다. 어느 줄의 것인지 모르는 파일이 있으면 지우기 전에 묻습니다.")


class ReattachPanel(QWidget):
    """첨부만 다시 올리기 폴더 하나 — ERP 청구서 칸 · 공통 · 개별증빙 목록. changed 는 청구서 칸을 고칠 때마다."""

    changed = Signal()
    reload_requested = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("pageBody")            # 스크롤 칸 안에서도 바탕이 비치게(theme.py)
        self.folder_set: reattach.FolderSet | None = None
        self._loading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        self.target = QLineEdit()
        self.target.setPlaceholderText("결의번호(예: 223) 또는 대표적요(결의서내역의 내용 그대로)")
        self.target.setToolTip("ERP 에 이미 있는 그 청구서 — 숫자만 적으면 결의번호, 글이면 대표적요로 찾습니다.\n"
                               "진행구분이 임시저장 · 보완요청인 청구서만 엽니다.")
        self.target.textEdited.connect(self._target_edited)
        self.target_field = Field("ERP 청구서", self.target)
        layout.addWidget(self.target_field)
        self.target_note = muted_label("")
        self.target_note.setWordWrap(True)
        layout.addWidget(self.target_note)

        self.problems = WrapLabel("")
        self.problems.setObjectName("fieldError")
        layout.addWidget(self.problems)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([name for name, _ in COLUMNS])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setMinimumHeight(120)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setToolTip(HOW)              # 어떻게 나누는지는 ④ 의 안내 한 줄에도 있다 — 좁은 칸에 같은 글을 두 번 두지 않는다
        head = self.table.horizontalHeader()
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        head.setStretchLastSection(True)
        head.setHighlightSections(False)
        for col, (_, width) in enumerate(COLUMNS):
            head.setSectionResizeMode(col, QHeaderView.Interactive)
            if width:
                self.table.setColumnWidth(col, width)
        layout.addWidget(self.table, 1)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.files_note = muted_label("")
        foot.addWidget(self.files_note, 1)
        # 다시 누르면 이미 올린 줄(폴더 파일이 그대로)은 건너뛴다(reattach.load_done, 담당자 2026-12-14 "처음부터 다시해야하고") —
        # 그래도 모두 다시 올려야 할 때만 켠다. 한 번 하고 나면 저절로 꺼진다(claim._on_reattach_done)
        self.redo_box = QCheckBox("올린 줄도 다시 올리기")
        self.redo_box.setToolTip("보통은 끄세요 — 다시 누르면 앞에서 올린 줄(폴더 파일이 그대로)은 건너뛰고 실패한 줄 · 남은 줄만 합니다.\n"
                                 "켜면 모든 줄의 첨부를 처음부터 다시 지우고 올립니다(한 번 하고 나면 꺼집니다).")
        foot.addWidget(self.redo_box, 0)
        self.reload_button = QPushButton("다시 읽기")
        self.reload_button.setToolTip("폴더의 공통증빙 · 개별증빙을 다시 읽습니다 — 적어 둔 ERP 청구서는 그대로")
        self.reload_button.clicked.connect(self.reload_requested.emit)
        foot.addWidget(self.reload_button, 0)
        layout.addLayout(foot)

    # ── 보이기 ──────────────────────────────────────────────────────────
    def set_folder(self, folder_set: reattach.FolderSet | None, problems: list[str] | None = None) -> None:
        self._loading = True
        self.folder_set = folder_set
        self.target.setText(folder_set.target if folder_set is not None else "")
        self._loading = False
        self._show_target_note()
        self.show_problems(problems or [])
        self.table.setRowCount(0)
        if folder_set is None:
            self.files_note.setText("")
            return
        base = folder_set.folder
        rows: list[tuple[str, str, list[str]]] = []
        if folder_set.common:
            rows.append(("공통증빙", "모든 줄", folder_set.common))
        groups = folder_set.groups()
        for label, files in groups:
            rows.append(("개별증빙", label, files))
        self.table.setRowCount(len(rows))
        for r, (kind, label, files) in enumerate(rows):
            names = ", ".join(os.path.basename(f) for f in files)
            tip = "\n".join(os.path.relpath(f, base) for f in files)
            for c, value in enumerate((kind, label, f"{len(files)}개", names)):
                item = QTableWidgetItem(value)
                item.setToolTip(tip if c >= 2 else value)
                if c == 2:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(r, c, item)
        courses = any(" · " in label for label, _files in groups)
        self.files_note.setText(f"공통증빙 {len(folder_set.common)}개 · 개별증빙 {len(folder_set.person)}개"
                                + (f"(묶음 {len(groups)}개 — " + ("명단 엑셀의 이름 · 학번" + (" · 강좌명" if courses else "") + "과 "
                                                                 if folder_set.known else "")
                                   + "파일 이름의 '이름_학번' · 맨 앞의 이름으로 묶은 미리 보기. 실제로는 ERP 청구내역의 소득자"
                                   + ("와 적요의 교과목" if courses else "") + "으로 나누고, 어느 줄의 것인지 "
                                   "모르는 파일은 붙이기 전에 묻습니다)" if folder_set.person else ""))

    def needed_height(self) -> int:
        """ERP 청구서 칸부터 묶음 표 몇 줄 · 다시 읽기 줄까지의 높이 — 바깥 스크롤 칸이 이만큼은 보이게 한다(담당자 2026-12-14: 일반청구 ③ 의
        오른쪽 칸이 낮아 스크롤 칸이 140점쯤만 남았고, 맨 위 ERP 청구서 칸이 가려져 '청구서 번호 입력하는 게 사라졌다'). 글자 크기 · 줄 높이에서 잰다."""
        layout = self.layout()
        width = max(self.width(), 320)
        parts = [self.target_field.sizeHint().height()]
        if self.target_note.text():
            parts.append(self.target_note.heightForWidth(width))
        if self.problems.isVisibleTo(self):
            parts.append(self.problems.heightForWidth(width))
        rows = min(max(self.table.rowCount(), 1), 4)
        parts.append(self.table.horizontalHeader().sizeHint().height() + rows * self.table.verticalHeader().defaultSectionSize()
                     + 2 * self.table.frameWidth())
        parts.append(max(self.reload_button.sizeHint().height(), self.redo_box.sizeHint().height(), self.files_note.heightForWidth(width)))
        margins = layout.contentsMargins()
        return sum(max(p, 0) for p in parts) + layout.spacing() * (len(parts) - 1) + margins.top() + margins.bottom()

    def show_problems(self, problems: list[str]) -> None:
        """넣기를 막는 것(problems)과 막지 않고 붙이기 전에 묻는 것(FolderSet.notes — 교과목을 모르는 TA 증빙)을 함께."""
        notes = self.folder_set.notes() if self.folder_set is not None else []
        lines = ["· " + p for p in problems] + ["· 확인: " + n for n in notes]
        self.problems.setText("\n".join(lines))
        self.problems.setVisible(bool(lines))

    def set_locked(self, locked: bool) -> None:
        self.target.setReadOnly(locked)
        self.reload_button.setEnabled(not locked)
        self.redo_box.setEnabled(not locked)

    def redo_all(self) -> bool:
        return self.redo_box.isChecked()

    def set_redo(self, on: bool) -> None:
        self.redo_box.setChecked(on)

    def _show_target_note(self) -> None:
        fs = self.folder_set
        text = self.target.text().strip()
        if fs is None:
            self.target_note.setText("")
            return
        seq, summary = reattach.split_target(text)
        if seq:
            note = f"결의번호 {seq} 의 청구서를 엽니다."
        elif summary:
            note = "대표적요가 이 글과 똑같은(띄어쓰기 무시) 청구서를 엽니다."
            if fs.guessed and text == fs.target:
                note = f"{fs.guessed}으로 짐작했습니다 — ERP 결의서내역의 내용과 다르면 고치거나 결의번호를 적으세요."
        else:
            note = "ERP 결의서내역에서 그 청구서의 결의번호(예: 223)나 대표적요를 적으세요."
        self.target_note.setText(note)

    def _target_edited(self, text: str) -> None:
        if self._loading or self.folder_set is None:
            return
        self.folder_set.target = text.strip()
        self._show_target_note()
        self.changed.emit()
