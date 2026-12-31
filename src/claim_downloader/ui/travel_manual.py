"""출장증빙 직접 만들기 화면 — 서식(쪽 머리 줄 · 묶음 줄 · 증빙 칸)만 쓰고 증빙 파일과 글자(일자 · 금액 · 구간 …)는 사람이 직접 넣는다.

담당자 2026-12-18 "출장증빙 만드는거 그냥 서식만 사용하고 싶고 증빙이랑 금액 글자는 내 맘대로 입력하고 싶은데 수동으로 출장증빙을 만들수 있는 루트도".
출장증빙 화면(ui/pages/travel.py) 머리의 [직접 만들기 (서식만)] 로 연다 — 자동 길(폴더 읽기)과 따로 선다. 짜임 · 저장은 travel/manual.py,
그리기는 자동 길과 같은 travel/render.py(미리 보기와 PDF 가 한 코드).

① 출장자 · 기간 · 저장 폴더(파일 이름 '<이름> 출장증빙_yy.mm.dd(-dd).pdf') → ② 쪽 짜기(왼쪽 쪽 목록 · 고치는 칸 | 오른쪽 미리 보기 — 미리 보기를 누르면
그 자리를 고친다) → ③ 내보내기. 자동 길에서 ③ 까지 읽었으면 [자동으로 짠 쪽 가져오기] 로 그 쪽들을 글자째 가져와 마음대로 고칠 수 있다.
넣은 것은 저절로 남는다(_출장증빙직접.json — F5 로 다시 켜도 이어서). 폴더의 파일은 읽기만 한다 — 고치거나 지우지 않는다. 덮어쓰지 않는다(_2).
"""
from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import QDate, QEvent, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..travel import manual, model
from .flow import OPEN, FlowArea, FlowStep, RestartButton
from .travel_preview import ACTUAL_WIDTH, FIT_PAGE, FIT_WIDTH, FREE, PAGE_GAP, ZOOM_STEPS, PageView, show_in_folder
from .widgets import WrapLabel, muted_label

FILE_FILTER = "증빙 파일 (*.pdf *.jpg *.jpeg *.png *.bmp *.gif *.webp)"
REF_ROLE = Qt.UserRole + 11
HEAD_SLOTS = 3            # 머리 줄 오른쪽 칸(칩) — 숙박 '숙박기간 · 지원금액' 둘이면 넉넉하다
BAR_SLOTS = 3             # 묶음 줄 칸 — 서식이 더 많으면(자차-이동경로 넷) 그만큼


def _files(paths) -> list[Path]:
    return [Path(p) for p in paths if Path(p).suffix.lower() in model.FILE_SUFFIXES and Path(p).is_file()]


class _Tree(QTreeWidget):
    """쪽 → 묶음 → 증빙 나무. 증빙 파일을 끌어다 놓으면 놓은 자리(묶음 · 쪽)에 넣는다."""

    dropped = Signal(list, tuple)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)
        self.setSelectionMode(QAbstractItemView.SingleSelection)

    def _paths(self, event) -> list[Path]:
        return _files(url.toLocalFile() for url in event.mimeData().urls()) if event.mimeData().hasUrls() else []

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self._paths(event):
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:  # noqa: N802
        if self._paths(event):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        paths = self._paths(event)
        if not paths:
            return
        item = self.itemAt(event.position().toPoint())
        self.dropped.emit(paths, tuple(item.data(0, REF_ROLE)) if item is not None else ())
        event.acceptProposedAction()


class ManualPanel(QWidget):
    """직접 만들기 본문. source 는 출장증빙 화면 — manual_sources()(자동 길의 출장자마다 (이름, 출장)) · manual_folder() · log(글)."""

    changed = Signal()

    def __init__(self, source=None, parent: QWidget | None = None):
        super().__init__(parent)
        self.source = source
        self.draft = manual.load()
        today = date.today()
        self.draft.start = self.draft.start or today
        self.draft.end = max(self.draft.end or self.draft.start, self.draft.start)
        self._cache: dict = {}
        self._needs: dict = {}
        self._views: list[PageView] = []
        self._hits: list = []
        self._selected: tuple = ()
        self._made: Path | None = None
        self._dirty = False
        self._zoom_mode = FIT_PAGE
        self._zoom = 1.0
        self._editor_widgets: list = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.step_who = self._build_who()
        self.step_pages = self._build_pages()
        self.step_make = self._build_make()
        self.area = FlowArea()
        self.area.add(self.step_who)
        self.area.add(self.step_pages, 1)
        self.area.add(self.step_make)
        layout.addWidget(self.area, 1)
        for step in (self.step_who, self.step_pages, self.step_make):
            step.set_state(OPEN)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(350)            # 고칠 때마다 다시 그리면 느리다 — 잠깐 모아서 한 번
        self._preview_timer.timeout.connect(self._refresh_if_shown)
        self._stale = True                               # 숨어 있는 동안(자동 길을 쓰는 중) 고친 것 — 보일 때 그린다
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(lambda: manual.save(self.draft))
        self._load_who()
        self._rebuild_tree()
        self._sync()
        self._preview_timer.start()

    # ── 기록 ────────────────────────────────────────────────────────────
    def log(self, text: str) -> None:
        """기록에는 이름 · 금액 · 파일 이름을 남기지 않는다(28절) — 쪽 수 · 증빙 수만."""
        if self.source is not None and hasattr(self.source, "log"):
            self.source.log(text)

    # ── ① 출장자 · 저장할 곳 ────────────────────────────────────────────────
    def _build_who(self) -> FlowStep:
        step = FlowStep("1", "출장자 · 저장할 곳", "파일 이름에만 씁니다 — '<이름> 출장증빙_26.11.12.pdf', 여러 날이면 '_26.11.12-13'. "
                        "같은 이름이 있으면 덮어쓰지 않고 _2.", editable=False)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("이름 — 예: 홍길동")
        self.name_edit.textEdited.connect(self._on_who)
        self.start_edit = self._date_box()
        self.end_edit = self._date_box()
        self.folder_edit = QLineEdit()
        self.folder_edit.setPlaceholderText("출장증빙 PDF 를 둘 폴더")
        self.folder_edit.textEdited.connect(self._on_who)
        pick = QPushButton("폴더 고르기")
        pick.clicked.connect(self._pick_folder)
        grid.addWidget(QLabel("출장자"), 0, 0)
        grid.addWidget(self.name_edit, 0, 1)
        grid.addWidget(QLabel("출장기간"), 0, 2)
        dates = QHBoxLayout()
        dates.addWidget(self.start_edit)
        dates.addWidget(QLabel("~"))
        dates.addWidget(self.end_edit)
        dates.addStretch(1)
        grid.addLayout(dates, 0, 3)
        grid.addWidget(QLabel("저장 폴더"), 1, 0)
        grid.addWidget(self.folder_edit, 1, 1, 1, 3)
        grid.addWidget(pick, 1, 4)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        step.add_layout(grid)
        self.file_label = muted_label("")
        step.add(self.file_label)
        row = QHBoxLayout()
        self.import_button = QPushButton("자동으로 짠 쪽 가져오기")
        self.import_button.setToolTip("'폴더에서 자동으로' 에서 ③ 증빙 확인까지 읽어 둔 출장증빙의 쪽들을 글자째 가져옵니다 — 가져온 뒤 마음대로 고치세요")
        self.import_button.clicked.connect(self._import_clicked)
        row.addWidget(self.import_button)
        self.import_note = muted_label("")
        row.addWidget(self.import_note, 1)
        step.add_layout(row)
        return step

    def _date_box(self) -> QDateEdit:
        box = QDateEdit()
        box.setCalendarPopup(True)
        box.setDisplayFormat("yyyy-MM-dd")
        box.dateChanged.connect(self._on_dates)
        return box

    def _load_who(self) -> None:
        for box in (self.start_edit, self.end_edit):
            box.blockSignals(True)
        self.name_edit.setText(self.draft.name)
        self.folder_edit.setText(self.draft.folder)
        self.start_edit.setDate(QDate(self.draft.start))
        self.end_edit.setDate(QDate(self.draft.end))
        for box in (self.start_edit, self.end_edit):
            box.blockSignals(False)

    def _on_who(self) -> None:
        self.draft.name = self.name_edit.text()
        self.draft.folder = self.folder_edit.text()
        self._touched(preview=False)

    def _on_dates(self) -> None:
        start, end = self.start_edit.date().toPython(), self.end_edit.date().toPython()
        if end < start:
            self.end_edit.blockSignals(True)
            self.end_edit.setDate(QDate(start))
            self.end_edit.blockSignals(False)
            end = start
        self.draft.start, self.draft.end = start, end
        self._touched(preview=False)

    def _pick_folder(self) -> None:
        start = self.draft.folder or (self.source.manual_folder() if self.source is not None and hasattr(self.source, "manual_folder") else "")
        path = QFileDialog.getExistingDirectory(self, "출장증빙 PDF 를 둘 폴더", start)
        if path:
            self.folder_edit.setText(path)
            self._on_who()

    # ── ② 쪽 짜기 · 미리 보기 ──────────────────────────────────────────────
    def _build_pages(self) -> FlowStep:
        step = FlowStep("2", "쪽 짜기 · 미리 보기",
                        "[쪽 추가] 로 서식을 고르고, 머리 줄 · 묶음 줄 · 칸 위 글에 일자 · 금액을 마음대로 적고, 증빙 파일을 넣으세요(끌어다 놓아도 됩니다). "
                        "흐린 글은 예시일 뿐 — 적은 글자만 그대로 찍힙니다. 오른쪽 미리 보기를 누르면 그 자리를 고칩니다.", editable=False)
        step.setMinimumHeight(800)
        split = QSplitter(Qt.Horizontal)
        split.setChildrenCollapsible(False)
        left = QWidget()
        left.setMinimumWidth(380)
        side = QVBoxLayout(left)
        side.setContentsMargins(0, 0, 0, 0)
        side.setSpacing(8)
        row = QHBoxLayout()
        self.add_sheet_button = QPushButton("쪽 추가")
        self.add_sheet_button.setObjectName("primary")
        menu = QMenu(self.add_sheet_button)
        for f in manual.FORMS:
            menu.addAction(f.name, lambda key=f.key: self.add_sheet(key))
        self.add_sheet_button.setMenu(menu)
        self.add_group_button = QPushButton("묶음 추가")
        self.add_group_button.setToolTip("고른 쪽에 묶음(묶음 줄 + 증빙 칸들)을 하나 더 — 일자마다 묶음 하나처럼")
        self.add_group_button.clicked.connect(self.add_group)
        self.add_files_button = QPushButton("증빙 파일 넣기")
        self.add_files_button.setToolTip("고른 묶음에 증빙 파일을 넣습니다(여러 개) — 폴더의 파일은 그대로 둡니다")
        self.add_files_button.clicked.connect(self._pick_files)
        for button in (self.add_sheet_button, self.add_group_button, self.add_files_button):
            row.addWidget(button)
        row.addStretch(1)
        side.addLayout(row)
        row = QHBoxLayout()
        self.up_button = self._small("▲ 위로", "고른 것을 한 칸 위로", lambda: self.move(-1))
        self.down_button = self._small("▼ 아래로", "고른 것을 한 칸 아래로", lambda: self.move(1))
        self.copy_button = self._small("복사", "고른 쪽 · 묶음 · 증빙을 바로 아래에 하나 더", self.copy)
        self.remove_button = self._small("빼기", "고른 쪽 · 묶음 · 증빙을 뺍니다(폴더의 파일은 그대로)", self.remove)
        for button in (self.up_button, self.down_button, self.copy_button, self.remove_button):
            row.addWidget(button)
        row.addStretch(1)
        side.addLayout(row)
        self.tree = _Tree()
        self.tree.itemSelectionChanged.connect(self._on_tree_pick)
        self.tree.dropped.connect(lambda paths, ref: self.add_files(paths, ref or None))
        QShortcut(QKeySequence.Delete, self.tree, activated=self.remove, context=Qt.WidgetShortcut)
        side.addWidget(self.tree, 1)
        self.editor = QFrame()
        self.editor.setObjectName("card")
        self.editor_layout = QVBoxLayout(self.editor)
        self.editor_layout.setContentsMargins(14, 12, 14, 12)
        self.editor_layout.setSpacing(8)
        side.addWidget(self.editor)
        split.addWidget(left)
        split.addWidget(self._build_preview())
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setSizes([420, 760])
        step.add(split, 1)
        return step

    @staticmethod
    def _small(text: str, tip: str, slot) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("ghost")
        button.setToolTip(tip)
        button.clicked.connect(slot)
        return button

    def _build_preview(self) -> QWidget:
        box = QWidget()
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        head = QHBoxLayout()
        self.preview_note = QLabel("")
        self.preview_note.setObjectName("muted")
        head.addWidget(self.preview_note)
        head.addStretch(1)
        self.zoom_label = QLabel("")
        self.zoom_label.setObjectName("muted")
        self.zoom_label.setAlignment(Qt.AlignCenter)
        self.zoom_label.setMinimumWidth(self.zoom_label.fontMetrics().horizontalAdvance("400%") + 12)
        for widget in (self._small("−", "축소 (Ctrl+-, Ctrl+휠 아래)", lambda: self.zoom_step(-1)), self.zoom_label,
                       self._small("+", "확대 (Ctrl+=, Ctrl+휠 위)", lambda: self.zoom_step(1)),
                       self._small("쪽 맞춤", "한 쪽이 다 보이게 (Ctrl+0)", lambda: self.set_zoom(FIT_PAGE)),
                       self._small("폭 맞춤", "쪽 폭을 칸 폭에 맞춤", lambda: self.set_zoom(FIT_WIDTH))):
            if isinstance(widget, QPushButton):
                widget.setFocusPolicy(Qt.NoFocus)
            head.addWidget(widget)
        layout.addLayout(head)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        holder = QWidget()
        holder.setObjectName("previewPages")
        self.pages_layout = QVBoxLayout(holder)
        self.pages_layout.setContentsMargins(0, 0, 0, 0)
        self.pages_layout.setSpacing(PAGE_GAP)
        self.scroll.setWidget(holder)
        self.scroll.viewport().installEventFilter(self)
        for keys, step in ((QKeySequence.ZoomIn, 1), ("Ctrl+=", 1), (QKeySequence.ZoomOut, -1)):
            QShortcut(QKeySequence(keys), box, activated=lambda step=step: self.zoom_step(step), context=Qt.WidgetWithChildrenShortcut)
        QShortcut(QKeySequence("Ctrl+0"), box, activated=lambda: self.set_zoom(FIT_PAGE), context=Qt.WidgetWithChildrenShortcut)
        layout.addWidget(self.scroll, 1)
        return box

    # ── 나무 ─────────────────────────────────────────────────────────────
    def _sheet_text(self, s: int) -> str:
        sheet = self.draft.sheets[s]
        chips = [c.strip() for c in sheet.head[1:] if c.strip()]
        return f"{s + 1}쪽 · {manual.sheet_title(sheet)}" + (f"  ({' · '.join(chips)})" if chips else "")

    def _group_text(self, s: int, g: int) -> str:
        bar = [c.strip() for c in self.draft.sheets[s].groups[g].bar if c.strip()]
        return f"묶음 {g + 1} · " + (" | ".join(bar) if bar else "(묶음 줄 없음)")

    def _item_text(self, s: int, g: int, i: int) -> str:
        item = self.draft.sheets[s].groups[g].items[i]
        path = Path(item.path)
        mark = "" if path.is_file() else "⚠ "
        part = f" ({item.part + 1}번째 영수증)" if item.part is not None else ""
        return f"{mark}{path.name}{part}" + (f" — {item.caption.strip()}" if item.caption.strip() else "")

    def _rebuild_tree(self) -> None:
        self.tree.blockSignals(True)
        self.tree.clear()
        pick = None
        for s, sheet in enumerate(self.draft.sheets):
            top = QTreeWidgetItem([self._sheet_text(s)])
            top.setData(0, REF_ROLE, (manual.REF, s))
            self.tree.addTopLevelItem(top)
            for g, group in enumerate(sheet.groups):
                child = QTreeWidgetItem([self._group_text(s, g)])
                child.setData(0, REF_ROLE, (manual.REF, s, g))
                top.addChild(child)
                for i in range(len(group.items)):
                    leaf = QTreeWidgetItem([self._item_text(s, g, i)])
                    leaf.setData(0, REF_ROLE, (manual.REF, s, g, i))
                    child.addChild(leaf)
                    if (manual.REF, s, g, i) == self._selected:
                        pick = leaf
                if (manual.REF, s, g) == self._selected:
                    pick = child
            if (manual.REF, s) == self._selected:
                pick = top
        self.tree.expandAll()
        if pick is None:
            self._selected = ()
        else:
            pick.setSelected(True)
            self.tree.setCurrentItem(pick)
        self.tree.blockSignals(False)
        self._build_editor()
        self._mark_selected()
        self._sync()

    def _item_of(self, ref: tuple):
        for item in self._walk():
            if tuple(item.data(0, REF_ROLE)) == ref:
                return item
        return None

    def _walk(self):
        stack = [self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())]
        while stack:
            item = stack.pop(0)
            yield item
            stack[0:0] = [item.child(i) for i in range(item.childCount())]

    def _on_tree_pick(self) -> None:
        items = self.tree.selectedItems()
        self._selected = tuple(items[0].data(0, REF_ROLE)) if items else ()
        self._build_editor()
        self._mark_selected()
        self._sync()

    def select(self, ref: tuple, scroll: bool = True) -> None:
        """그 자리(쪽 · 묶음 · 증빙)를 고른다 — 미리 보기를 누르면."""
        item = self._item_of(tuple(ref))
        if item is None:
            return
        self.tree.setCurrentItem(item)
        item.setSelected(True)
        if scroll:
            self.tree.scrollToItem(item)

    def _refresh_texts(self) -> None:
        """고른 것의 줄 글만 바꾼다(나무를 다시 짜면 입력 칸의 초점이 풀린다)."""
        for item in self._walk():
            ref = tuple(item.data(0, REF_ROLE))
            try:
                text = {2: lambda: self._sheet_text(ref[1]), 3: lambda: self._group_text(ref[1], ref[2]),
                        4: lambda: self._item_text(ref[1], ref[2], ref[3])}[len(ref)]()
            except (IndexError, KeyError):
                continue
            if item.text(0) != text:
                item.setText(0, text)

    # ── 고치는 칸 ──────────────────────────────────────────────────────────
    def _clear_editor(self) -> None:
        while self.editor_layout.count():
            item = self.editor_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
            elif item.layout() is not None:
                _drop_layout(item.layout())
        self._editor_widgets = []

    def _title(self, text: str) -> None:
        label = QLabel(text)
        label.setObjectName("cardTitle")
        self.editor_layout.addWidget(label)

    def _line(self, form: QFormLayout, label: str, value: str, hint: str, on_edit) -> QLineEdit:
        edit = QLineEdit(value)
        edit.setPlaceholderText(hint)
        edit.setClearButtonEnabled(True)
        edit.textEdited.connect(on_edit)
        form.addRow(label, edit)
        self._editor_widgets.append(edit)
        return edit

    def _build_editor(self) -> None:
        self._clear_editor()
        ref = self._selected
        if not ref:
            self._title("고칠 것을 고르세요")
            self.editor_layout.addWidget(muted_label(
                "왼쪽 목록이나 오른쪽 미리 보기에서 쪽 · 묶음 · 증빙을 누르면 여기서 글자를 고칩니다. 쪽이 없으면 [쪽 추가] 로 서식을 고르세요."))
            return
        s = ref[1]
        if s >= len(self.draft.sheets):
            return
        sheet = self.draft.sheets[s]
        f = manual.form(sheet.form)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)
        if len(ref) == 2:
            self._title(f"{s + 1}쪽 — 서식: {f.name}")
            self._line(form, "머리 줄 제목", sheet.head[0] if sheet.head else "", f.title or "예: * 교통비 증빙",
                       lambda text: self._set_head(s, 0, text))
            slots = max(HEAD_SLOTS, len(sheet.head) - 1)
            for k in range(1, slots + 1):
                hint = f.head_hints[k - 1] if k - 1 < len(f.head_hints) and f.head_hints[k - 1] else "비우면 그리지 않습니다"
                self._line(form, f"오른쪽 칸 {k}", sheet.head[k] if k < len(sheet.head) else "", hint,
                           lambda text, k=k: self._set_head(s, k, text))
            self.editor_layout.addLayout(form)
            notes = QPlainTextEdit("\n".join(sheet.notes))
            notes.setPlaceholderText((f.note_hint + "\n" if f.note_hint else "") + "한 줄에 하나 — 머리 줄 아래에 적힙니다(비워도 됩니다)")
            notes.setFixedHeight(notes.fontMetrics().lineSpacing() * 4 + 16)
            notes.textChanged.connect(lambda: self._set_notes(s, notes.toPlainText()))
            self.editor_layout.addWidget(QLabel("머리 줄 아래 글"))
            self.editor_layout.addWidget(notes)
            self._editor_widgets.append(notes)
            row = QHBoxLayout()
            add = QPushButton("이 쪽에 묶음 추가")
            add.clicked.connect(self.add_group)
            files = QPushButton("증빙 파일 넣기")
            files.clicked.connect(self._pick_files)
            row.addWidget(add)
            row.addWidget(files)
            row.addStretch(1)
            self.editor_layout.addLayout(row)
            return
        g = ref[2]
        if g >= len(sheet.groups):
            return
        group = sheet.groups[g]
        if len(ref) == 3:
            self._title(f"{s + 1}쪽 · 묶음 {g + 1}")
            slots = max(BAR_SLOTS, len(f.bar_hints), len(group.bar))
            for k in range(slots):
                hint = f.bar_hints[k] if k < len(f.bar_hints) and f.bar_hints[k] else ("묶음 줄 제목" if k == 0 else "비우면 그리지 않습니다")
                self._line(form, "묶음 줄 왼쪽" if k == 0 else f"오른쪽 칸 {k}", group.bar[k] if k < len(group.bar) else "", hint,
                           lambda text, k=k: self._set_bar(s, g, k, text))
            self.editor_layout.addLayout(form)
            self.editor_layout.addWidget(muted_label("칸을 모두 비우면 묶음 줄을 그리지 않습니다. 증빙은 이 묶음 줄 아래에 놓입니다."))
            files = QPushButton(f"이 묶음에 증빙 파일 넣기 (지금 {len(group.items)}개)")
            files.clicked.connect(self._pick_files)
            self.editor_layout.addWidget(files)
            return
        i = ref[3]
        if i >= len(group.items):
            return
        item = group.items[i]
        path = Path(item.path)
        self._title(path.name)
        where = WrapLabel(str(path.parent) + ("" if path.is_file() else " — ⚠ 폴더에 없는 파일입니다(옮겼거나 지웠으면 [다른 파일로 바꾸기])"))
        where.setObjectName("muted")
        self.editor_layout.addWidget(where)
        self._line(form, "칸 위 글", item.caption, f.caption_hint or "비워도 됩니다", lambda text: self._set_caption(s, g, i, text))
        self.editor_layout.addLayout(form)
        if item.part is not None:
            row = QHBoxLayout()
            row.addWidget(muted_label(f"이 파일에 든 영수증 {item.pieces or '여러'}장 가운데 {item.part + 1}번째만 그립니다."), 1)
            whole = QPushButton("파일 전체 쓰기")
            whole.clicked.connect(lambda: self._whole_file(s, g, i))
            row.addWidget(whole)
            self.editor_layout.addLayout(row)
        row = QHBoxLayout()
        swap = QPushButton("다른 파일로 바꾸기")
        swap.clicked.connect(lambda: self._swap_file(s, g, i))
        open_button = QPushButton("원본 열기")
        open_button.setEnabled(path.is_file())
        open_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))))
        show = QPushButton("폴더에서 보기")
        show.setObjectName("ghost")
        show.clicked.connect(lambda: show_in_folder(path))
        for button in (swap, open_button, show):
            row.addWidget(button)
        row.addStretch(1)
        self.editor_layout.addLayout(row)

    def _set_head(self, s: int, k: int, text: str) -> None:
        head = self.draft.sheets[s].head
        while len(head) <= k:
            head.append("")
        head[k] = text
        self._touched()

    def _set_notes(self, s: int, text: str) -> None:
        if s < len(self.draft.sheets):
            self.draft.sheets[s].notes = text.splitlines()
            self._touched()

    def _set_bar(self, s: int, g: int, k: int, text: str) -> None:
        bar = self.draft.sheets[s].groups[g].bar
        while len(bar) <= k:
            bar.append("")
        bar[k] = text
        self._touched()

    def _set_caption(self, s: int, g: int, i: int, text: str) -> None:
        self.draft.sheets[s].groups[g].items[i].caption = text
        self._touched()

    def _whole_file(self, s: int, g: int, i: int) -> None:
        item = self.draft.sheets[s].groups[g].items[i]
        item.part, item.pieces = None, 0
        self._touched()
        self._rebuild_tree()

    def _swap_file(self, s: int, g: int, i: int) -> None:
        item = self.draft.sheets[s].groups[g].items[i]
        path, _ = QFileDialog.getOpenFileName(self, "바꿀 증빙 파일", str(Path(item.path).parent), FILE_FILTER)
        if path:
            item.path, item.part, item.pieces = str(Path(path)), None, 0
            self._touched()
            self._rebuild_tree()

    # ── 쪽 · 묶음 · 증빙 더하기 · 옮기기 ────────────────────────────────────────
    def add_sheet(self, key: str) -> None:
        """서식 하나로 쪽을 고른 쪽 뒤에(없으면 끝에) 더하고 그 쪽의 첫 묶음을 고른다 — 바로 증빙을 넣게."""
        at = self._selected[1] + 1 if self._selected else len(self.draft.sheets)
        self.draft.sheets.insert(at, manual.new_sheet(key))
        self._selected = (manual.REF, at, 0) if self.draft.sheets[at].groups else (manual.REF, at)
        self._touched()
        self._rebuild_tree()

    def add_group(self) -> None:
        if not self.draft.sheets:
            self.add_sheet(manual.BLANK)
            return
        s = self._selected[1] if self._selected else len(self.draft.sheets) - 1
        sheet = self.draft.sheets[s]
        at = self._selected[2] + 1 if len(self._selected) >= 3 else len(sheet.groups)
        sheet.groups.insert(at, manual.new_group(sheet.form))
        self._selected = (manual.REF, s, at)
        self._touched()
        self._rebuild_tree()

    def _target(self, ref: tuple | None) -> tuple[int, int]:
        """증빙을 넣을 묶음 — 고른(놓은) 묶음 · 증빙의 묶음, 쪽이면 그 쪽의 마지막 묶음(없으면 만든다), 아무것도 없으면 빈 쪽을 만든다."""
        ref = tuple(ref) if ref else self._selected
        if not self.draft.sheets:
            self.draft.sheets.append(manual.new_sheet(manual.BLANK))
            return 0, 0
        s = ref[1] if ref else len(self.draft.sheets) - 1
        sheet = self.draft.sheets[s]
        if len(ref) >= 3:
            return s, ref[2]
        if not sheet.groups:
            sheet.groups.append(manual.new_group(sheet.form))
        return s, len(sheet.groups) - 1

    def _pick_files(self) -> None:
        start = self.draft.folder or (self.source.manual_folder() if self.source is not None and hasattr(self.source, "manual_folder") else "")
        paths, _ = QFileDialog.getOpenFileNames(self, "넣을 증빙 파일 (여러 개)", start, FILE_FILTER)
        if paths:
            self.add_files(paths)

    def add_files(self, paths, ref: tuple | None = None) -> int:
        """증빙 파일을 그 묶음 끝에(고른 증빙이 있으면 그 뒤에) 넣는다. 넣은 수."""
        files = _files(paths)
        if not files:
            return 0
        s, g = self._target(ref)
        items = self.draft.sheets[s].groups[g].items
        ref = tuple(ref) if ref else self._selected
        at = ref[3] + 1 if len(ref) == 4 and ref[1:3] == (s, g) else len(items)
        for n, path in enumerate(files):
            items.insert(at + n, manual.Item(str(path)))
        if not self.draft.folder.strip():
            self.draft.folder = str(files[0].parent)
            self.folder_edit.setText(self.draft.folder)
        self._selected = (manual.REF, s, g, at + len(files) - 1)
        self._touched()
        self._rebuild_tree()
        return len(files)

    def _siblings(self, ref: tuple) -> list | None:
        if len(ref) == 2:
            return self.draft.sheets
        if len(ref) == 3:
            return self.draft.sheets[ref[1]].groups
        if len(ref) == 4:
            return self.draft.sheets[ref[1]].groups[ref[2]].items
        return None

    def move(self, step: int) -> None:
        ref = self._selected
        items = self._siblings(ref) if ref else None
        if items is None:
            return
        i, j = ref[-1], ref[-1] + step
        if not 0 <= j < len(items):
            return
        items[i], items[j] = items[j], items[i]
        self._selected = (*ref[:-1], j)
        self._touched()
        self._rebuild_tree()

    def copy(self) -> None:
        ref = self._selected
        items = self._siblings(ref) if ref else None
        if items is None:
            return
        items.insert(ref[-1] + 1, manual.duplicate(items[ref[-1]]))
        self._selected = (*ref[:-1], ref[-1] + 1)
        self._touched()
        self._rebuild_tree()

    def remove(self, ask: bool = True) -> None:
        ref = self._selected
        items = self._siblings(ref) if ref else None
        if items is None:
            return
        what = items[ref[-1]]
        files = len([it for g in getattr(what, "groups", []) for it in g.items]) + len(getattr(what, "items", []))
        if ask and files and QMessageBox.question(
                self, "빼기", f"고른 {'쪽' if len(ref) == 2 else '묶음'}과 그 안의 증빙 {files}개를 뺄까요? (폴더의 파일은 그대로입니다)",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        items.pop(ref[-1])
        if items:
            self._selected = (*ref[:-1], min(ref[-1], len(items) - 1))
        else:
            self._selected = tuple(ref[:-1]) if len(ref) > 2 else ()
        self._touched()
        self._rebuild_tree()

    # ── 자동 길에서 가져오기 ─────────────────────────────────────────────────
    def _sources(self) -> list:
        if self.source is None or not hasattr(self.source, "manual_sources"):
            return []
        return self.source.manual_sources()

    def _import_clicked(self) -> None:
        sources = self._sources()
        if not sources:
            QMessageBox.information(self, "자동으로 짠 쪽 가져오기",
                                    "'폴더에서 자동으로' 에서 폴더를 읽어 ③ 출장자별 증빙 확인까지 가면, 그 출장증빙의 쪽들을 여기로 가져올 수 있습니다.")
            return
        index = 0
        if len(sources) > 1:
            menu = QMenu(self)
            for n, (label, _trip) in enumerate(sources):
                menu.addAction(label).setData(n)
            chosen = menu.exec(self.import_button.mapToGlobal(self.import_button.rect().bottomLeft()))
            if chosen is None:
                return
            index = chosen.data()
        _label, trip = sources[index]
        folder = self.source.manual_folder() if hasattr(self.source, "manual_folder") else ""
        self.import_trip(trip, folder)

    def import_trip(self, trip: model.Trip, folder: str = "", replace: bool | None = None) -> bool:
        """자동 길의 출장 하나를 쪽들로 가져온다 — 지금 쪽이 있으면 바꿀지 뒤에 붙일지 묻는다(replace 로 정해 줄 수도)."""
        sheets = manual.from_pages(model.pages(trip))
        fresh = not self.draft.sheets and not self.draft.name.strip()     # 빈 초안이면 출장자 · 기간 · 폴더도 가져온다
        if not sheets:
            QMessageBox.information(self, "자동으로 짠 쪽 가져오기", "가져올 쪽이 없습니다 — 그 출장자의 증빙이 아직 없습니다.")
            return False
        if replace is None and self.draft.sheets:
            box = QMessageBox(QMessageBox.Question, "자동으로 짠 쪽 가져오기",
                              f"지금 쪽 {len(self.draft.sheets)}개가 있습니다. 가져온 쪽 {len(sheets)}개로 바꿀까요, 뒤에 붙일까요?", parent=self)
            swap = box.addButton("바꾸기", QMessageBox.AcceptRole)
            box.addButton("뒤에 붙이기", QMessageBox.YesRole)
            cancel = box.addButton("취소", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is cancel:
                return False
            replace = box.clickedButton() is swap
        replace = True if replace is None else replace
        if replace:
            self.draft.sheets = sheets
        else:
            self.draft.sheets.extend(sheets)
        fill = replace or fresh
        if fill and trip.name:
            self.draft.name = trip.name
        if fill and trip.start:
            self.draft.start = trip.start
            self.draft.end = max(trip.end or trip.start, trip.start)
        if folder and (fill or not self.draft.folder.strip()):
            self.draft.folder = folder
        self._load_who()
        self._selected = ()
        self.import_note.setText(f"쪽 {len(sheets)}개를 가져왔습니다 — 이제 글자를 마음대로 고치세요(폴더를 다시 읽어도 여기는 그대로).")
        self.log(f"출장증빙 직접 만들기: 자동으로 짠 쪽 {len(sheets)}개를 가져옴({'바꿈' if replace else '뒤에 붙임'})")
        self._touched()
        self._rebuild_tree()
        return True

    # ── 미리 보기 ──────────────────────────────────────────────────────────
    def _refresh_if_shown(self) -> None:
        """보일 때만 그린다 — 자동 길을 쓰는 동안 숨은 이 화면이 증빙 그림을 읽느라 느려지지 않게."""
        if self.isVisible():
            self.refresh_preview()
        else:
            self._stale = True

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self._stale:
            self._preview_timer.start()

    def refresh_preview(self) -> None:
        from ..travel import render
        self._stale = False
        position = self.scroll.verticalScrollBar().value()
        for view in self._views:
            view.deleteLater()
        self._views = []
        while self.pages_layout.count():
            item = self.pages_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        pages = manual.to_pages(self.draft)
        images, hits = render.preview(pages, cache=self._cache, needs=self._needs) if pages else ([], [])
        self._hits = hits
        for i, image in enumerate(images):
            label = QLabel(f"{i + 1}쪽")
            label.setObjectName("muted")
            self.pages_layout.addWidget(label, 0, Qt.AlignHCenter)
            view = PageView(image, [h for h in hits if h.page == i], {}, render.size_of(image))
            view.label_height = label.sizeHint().height() + PAGE_GAP
            view.selected = self._selected
            view.clicked.connect(lambda hit: self.select(hit.ref))
            self.pages_layout.addWidget(view, 0, Qt.AlignHCenter)
            self._views.append(view)
        if not images:
            empty = QLabel("쪽이 없습니다 — 왼쪽 [쪽 추가] 로 서식을 고르세요.")
            empty.setObjectName("muted")
            self.pages_layout.addWidget(empty)
        self.pages_layout.addStretch(1)
        more = len(images) - len(pages)
        self.preview_note.setText(f"PDF {len(images)}쪽" + (f" — 증빙이 한 쪽에 잘 보이게 안 들어가 다음 쪽으로 이어진 {more}쪽 포함" if more > 0 else ""))
        self._fit_pages()
        QTimer.singleShot(0, lambda: self.scroll.verticalScrollBar().setValue(position))

    def _mark_selected(self) -> None:
        for view in self._views:
            view.selected = self._selected
            view.update()

    def page_width(self) -> int:
        port = self.scroll.viewport()
        width = max(200, port.width() - 6)
        if self._zoom_mode == FIT_WIDTH:
            return width
        if self._zoom_mode == FIT_PAGE:
            fits = []
            for view in self._views or [None]:
                wide = self._wide(view)
                ratio = view.image.height() / max(1, view.image.width()) if view is not None else 297 / 210
                label = view.label_height if view is not None else 24
                fits.append(min(width / wide, (port.height() - label - 12) / (ratio * wide)))
            return max(160, int(min(fits)))
        return max(120, int(ACTUAL_WIDTH * self._zoom))

    @staticmethod
    def _wide(view) -> float:
        return view.page_size.width() / max(1.0, min(view.page_size.width(), view.page_size.height())) if view is not None else 1.0

    def set_zoom(self, mode: str, zoom: float | None = None) -> None:
        self._zoom_mode = mode
        if zoom is not None:
            self._zoom = max(ZOOM_STEPS[0], min(ZOOM_STEPS[-1], zoom))
        self._fit_pages()

    def zoom_step(self, step: int) -> None:
        now = self.page_width() / ACTUAL_WIDTH
        if step > 0:
            target = next((z for z in ZOOM_STEPS if z > now + 0.01), ZOOM_STEPS[-1])
        else:
            target = next((z for z in reversed(ZOOM_STEPS) if z < now - 0.01), ZOOM_STEPS[0])
        self.set_zoom(FREE, target)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Wheel and event.modifiers() & Qt.ControlModifier:
            try:
                port = self.scroll.viewport()
            except RuntimeError:
                return False
            if watched is port:
                delta = event.angleDelta().y()
                if delta:
                    self.zoom_step(1 if delta > 0 else -1)
                return True
        return False

    def _fit_pages(self) -> None:
        width = self.page_width()
        for view in self._views:
            view.set_width(width if self._zoom_mode == FIT_WIDTH else int(width * self._wide(view)))
        self.zoom_label.setText(f"{round(width / ACTUAL_WIDTH * 100)}%")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit_pages)

    # ── ③ 내보내기 ─────────────────────────────────────────────────────────
    def _build_make(self) -> FlowStep:
        step = FlowStep("3", "출장증빙 내보내기", "넣은 그대로 PDF 를 만듭니다 — 앱이 셈하거나 고치지 않습니다.", editable=False)
        self.restart_button = RestartButton(self.start_over, self._restart_question)
        step.add_side(self.restart_button)
        self.check_label = WrapLabel("")
        self.check_label.setObjectName("muted")
        step.add(self.check_label)
        row = QHBoxLayout()
        self.make_button = QPushButton("출장증빙 내보내기")
        self.make_button.setObjectName("primary")
        self.make_button.clicked.connect(lambda: self.export())
        self.open_button = QPushButton("파일 열기")
        self.open_button.clicked.connect(lambda: self._made and QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._made))))
        self.folder_button = QPushButton("폴더 열기")
        self.folder_button.setObjectName("ghost")
        self.folder_button.clicked.connect(lambda: self._made and QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._made.parent))))
        for button in (self.make_button, self.open_button, self.folder_button):
            row.addWidget(button)
        row.addStretch(1)
        step.add_layout(row)
        self.result_label = WrapLabel("")
        self.result_label.setObjectName("body")
        step.add(self.result_label)
        return step

    def blocking(self) -> list[str]:
        """내보내기를 막는 것 — 쪽 · 출장자 이름 · 저장 폴더."""
        out = []
        if not self.draft.sheets:
            out.append("쪽이 없습니다 — ② [쪽 추가] 로 서식을 고르세요")
        if not self.draft.name.strip():
            out.append("출장자 이름을 적으세요(파일 이름에 씁니다)")
        folder = self.draft.folder.strip()
        if not folder:
            out.append("저장 폴더를 고르세요")
        elif not Path(folder).is_dir():
            out.append(f"저장 폴더가 없습니다: {folder}")
        return out

    def out_path(self) -> Path | None:
        folder = self.draft.folder.strip()
        if not folder or not self.draft.name.strip():
            return None
        return model.output_path(Path(folder), self.draft.name, self.draft.start, self.draft.end)

    def export(self, confirm: bool = True) -> Path | None:
        blocks = self.blocking()
        if blocks:
            QMessageBox.warning(self, "출장증빙 내보내기", "\n".join(blocks))
            return None
        missing = self.draft.missing()
        if missing and confirm and QMessageBox.question(
                self, "출장증빙 내보내기", f"폴더에 없는 증빙 파일 {len(missing)}개는 '폴더에 없는 파일입니다' 칸으로 그려집니다:\n"
                + "\n".join(p.name for p in missing[:6]) + "\n\n그래도 내보낼까요?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return None
        from ..travel import render
        out = self.out_path()
        manual.save(self.draft)
        try:
            count = render.render(manual.to_pages(self.draft), out)
        except Exception as exc:  # 그림 파일 · 폴더 권한 등
            self.result_label.setText(f"✗ 만들지 못했습니다 — {exc}")
            self.log(f"출장증빙 직접 만들기: 만들지 못함 — {type(exc).__name__}")
            return None
        self._made = out
        self._dirty = False
        files = len(self.draft.files())
        self.result_label.setText(f"✓ {out.name} — {count}쪽\n저장한 곳: {out.parent}")
        # 파일 이름(<이름> 출장증빙_…)은 화면에만 — 기록에는 쪽 수 · 증빙 수 · 기간(28절)
        self.log(f"출장증빙 직접 만들기: 서식 쪽 {len(self.draft.sheets)}개 · 증빙 {files}개 → PDF {count}쪽 "
                 f"({model.date_stamp(self.draft.start, self.draft.end) or '날짜 없음'})")
        self._sync()
        self.changed.emit()
        return out

    def _restart_question(self) -> str:
        if not self.draft.sheets or (not self._dirty and self._made is not None):
            return ""
        return (f"직접 만든 쪽 {len(self.draft.sheets)}개와 적은 글자가 지워집니다(폴더의 파일과 만든 PDF 는 그대로).\n\n"
                "비우고 새로 시작할까요?")

    def start_over(self) -> None:
        """[새로 시작] — 쪽 · 글자 · 출장자를 비운다(저장 폴더는 남긴다). 폴더의 파일 · 만든 PDF 는 그대로."""
        folder = self.draft.folder
        self.draft = manual.Draft(folder=folder, start=date.today(), end=date.today())
        self._selected = ()
        self._made = None
        self._dirty = False
        self._cache.clear()
        self._needs.clear()
        self.result_label.setText("")
        self.import_note.setText("")
        self._load_who()
        manual.save(self.draft)
        self._rebuild_tree()
        self._preview_timer.start()
        self.area.to_top()

    # ── 상태 ─────────────────────────────────────────────────────────────
    def _touched(self, preview: bool = True) -> None:
        self._dirty = True
        self._save_timer.start()
        self._refresh_texts()
        if preview:
            self._preview_timer.start()
        self._sync()
        self.changed.emit()

    def _sync(self) -> None:
        if not hasattr(self, "make_button"):
            return
        ref = self._selected
        items = self._siblings(ref) if ref else None
        self.up_button.setEnabled(bool(items) and ref[-1] > 0)
        self.down_button.setEnabled(bool(items) and ref[-1] < len(items) - 1)
        self.copy_button.setEnabled(bool(items))
        self.remove_button.setEnabled(bool(items))
        self.add_group_button.setEnabled(bool(self.draft.sheets))
        self.import_button.setVisible(self.source is not None and hasattr(self.source, "manual_sources"))
        out = self.out_path()
        self.file_label.setText(f"만들 파일: {out.name}" if out else "만들 파일: 출장자 이름과 저장 폴더를 적으면 보입니다")
        blocks = self.blocking()
        missing = self.draft.missing()
        lines = [f"· {b}" for b in blocks]
        if missing:
            lines.append(f"· 폴더에 없는 증빙 파일 {len(missing)}개 — 목록에 ⚠ 표시(옮겼거나 지웠으면 [다른 파일로 바꾸기])")
        if not lines:
            lines.append(f"서식 쪽 {len(self.draft.sheets)}개 · 증빙 {len(self.draft.files())}개 — 쪽 모양은 ② 미리 보기와 같습니다")
        self.check_label.setText("\n".join(lines))
        self.make_button.setEnabled(not blocks)
        self.make_button.setToolTip("\n".join(blocks))
        self.open_button.setVisible(self._made is not None)
        self.folder_button.setVisible(self._made is not None)
        if self._made is not None and self._dirty:
            self.result_label.setText(f"✓ {self._made.name} — 만든 뒤 고쳤습니다. [출장증빙 내보내기] 를 다시 누르면 새 파일로 만듭니다(덮어쓰지 않음).")


def _drop_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget, inner = item.widget(), item.layout()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif inner is not None:
            _drop_layout(inner)
