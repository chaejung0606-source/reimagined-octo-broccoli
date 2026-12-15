"""외부참석자 지정 창 — 회의록을 만들기 전에 회의 폴더마다 외부참석자를 정한다(minutes/externals.py).

담당자 2026-12-14: 회의록마다 외부참석자가 1명 이상이어야 한다 · "회의록을 만들기 전에 폴더별로 외부참석자를 먼저 지정하고 회의록을 만들기 시작,
여러개의 폴더의 경우 여러개의 폴더의 외부참석자를 지정하고 연속으로 회의록 제작".
앱은 누가 실제로 왔는지 모르므로 사람을 스스로 넣지 않는다. 이 창에서 담당자가 그 회의에 실제로 참석한 외부 사람을 명단(구글 시트 '외부참석자' 탭)에서
고르거나(여럿도) 이름 · 소속을 적는다. 서명부 같은 회의 자료에 외부참석자가 이미 있으면 [지정 안 함 — 회의 자료에 있음].

결과(outcome): "pick" — people 을 넣는다 · "none" — 지정 안 함(회의 자료대로) · "cancel" — 창을 닫음(정하지 않은 채로).
[이 사람으로 지정] 은 기본 단추가 아니다 — 찾기 칸에서 Enter 로 정해지지 않게(17절 결과 창과 같은 까닭).

명단이 비어 보이면(2026-12-15 담당자 그림 · "명단이 보이게 설정") [엑셀에서 명단 불러오기] 로 이름 · 소속이 든 엑셀을 골라 바로 목록에 넣는다
(externals.read_file · add — 이 PC 의 사본에 넣고 구글 시트에도 적는다). '명단에 없는 사람' 에 적어 정한 사람도 명단에 남아 다음부터 목록에 보인다.
changed 가 True 면 부른 화면이 시트에 적고 다시 읽는다(minutes_worker.read_pool).
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..minutes import externals
from .widgets import WrapLabel

SHOW_FOLDERS = 8             # 폴더 이름을 몇 개까지 보일지 — 나머지는 '외 N개'


def _squash(text: str) -> str:
    return "".join(str(text or "").split()).lower()


FILE_FILTER = "엑셀 · CSV (*.xlsx *.xlsm *.csv);;모든 파일 (*)"


def pick_file(parent: QWidget | None) -> str:
    """명단 엑셀 고르기 — 처음은 바탕화면(없으면 사용자 폴더)."""
    home = os.path.expanduser("~")
    start = next((d for d in (os.path.join(home, "Desktop"), os.path.join(home, "OneDrive", "바탕 화면"), home) if os.path.isdir(d)), home)
    path, _ = QFileDialog.getOpenFileName(parent, "외부참석자 명단 엑셀 고르기", start, FILE_FILTER)
    return path


def import_people(path: str) -> tuple[int, str]:
    """엑셀(이름 · 소속)을 명단에 더한다 → (새로 더한 수, 화면에 보일 한 줄). 이름은 기록에 남기지 않는다."""
    from ..minutes.logbook import log

    read = externals.read_file(path)
    name = os.path.basename(path)
    if read.note:
        log(f"외부참석자 명단 불러오기 실패 — {read.note}")
        return 0, f"「{name}」 — {read.note}"
    added = externals.add(read.people)
    same = len(read.people) - added
    log("외부참석자 명단: 엑셀에서 %d명 읽음 · 새로 %d명%s" % (len(read.people), added, f" · 학교 안 · 소속 없음 {read.skipped}명 뺌" if read.skipped else ""))
    bits = [f"새로 {added}명을 명단에 넣었습니다"]
    if same:
        bits.append(f"이미 있던 {same}명")
    if read.skipped:
        bits.append(f"소속이 비었거나 학교 안이라 뺀 {read.skipped}명")
    text = f"「{name}」{f' · {read.sheet} 시트' if read.sheet else ''}에서 " + " · ".join(bits)
    if added:
        text += " — 구글 시트가 연결돼 있으면 '외부참석자' 탭에도 적습니다"
    return added, text


class ExternalPickDialog(QDialog):
    def __init__(self, folders: list[str], people: list[externals.Person], current: list[externals.Person] | None = None,
                 step: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.folders = list(folders)
        self.outcome = "cancel"
        self.people: list[externals.Person] = []
        self.changed = False                       # 명단에 사람을 더했는지(엑셀 · 적은 사람) — 부른 화면이 시트에 적는다
        self.setWindowTitle("외부참석자 지정" + (f" ({step})" if step else ""))
        self.setModal(True)
        self.resize(620, 640)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(10)

        names = self.folders[:SHOW_FOLDERS] + ([f"외 {len(self.folders) - SHOW_FOLDERS}개"] if len(self.folders) > SHOW_FOLDERS else [])
        title = WrapLabel((f"「{names[0]}」" if len(self.folders) == 1 else f"회의 {len(self.folders)}건") + " 의 외부참석자를 정하세요")
        title.setObjectName("cardTitle")
        lay.addWidget(title)
        if len(self.folders) > 1:
            listed = WrapLabel("같은 사람으로 정합니다: " + ", ".join(names))
            listed.setObjectName("muted")
            lay.addWidget(listed)
        guide = WrapLabel("이 회의에 실제로 참석한 외부 사람을 고르세요(Ctrl · Shift 로 여럿). 회의록 참석자에 들어가고, 그 회의록으로 카드청구를 하면 "
                          "ERP 회의록등록의 외부참석자로도 들어갑니다. 서명부 같은 회의 자료에 외부참석자가 이미 있으면 "
                          "[지정 안 함 — 회의 자료에 있음] 을 누르세요 — 자료에도 없으면 그 회의록은 표에 ⚠ 로 남습니다.")
        guide.setObjectName("body")
        lay.addWidget(guide)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = QLineEdit()
        self.search.setPlaceholderText("이름 · 소속으로 찾기")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 1)
        self.import_button = QPushButton("엑셀에서 명단 불러오기")
        self.import_button.setObjectName("ghost")
        self.import_button.setAutoDefault(False)
        self.import_button.setToolTip("이름 · 소속 칸이 있는 엑셀(연번 · 참석 횟수 같은 칸이 더 있어도)을 골라 명단에 넣습니다 — 구글 시트에도 적습니다")
        self.import_button.clicked.connect(self._import)
        top.addWidget(self.import_button)
        lay.addLayout(top)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        current = list(current or [])
        self.list.itemSelectionChanged.connect(self._sync)
        self.list.itemDoubleClicked.connect(self._double)
        lay.addWidget(self.list, 1)
        self.empty = WrapLabel("외부참석자 명단이 비어 있습니다 — 위 [엑셀에서 명단 불러오기] 로 이름 · 소속이 든 엑셀을 고르거나 아래에 이름 · 소속을 적으세요. "
                               "적은 사람도 명단에 남아 다음부터 여기에 보입니다.")
        self.empty.setObjectName("muted")
        lay.addWidget(self.empty)
        self.import_note = WrapLabel("")
        self.import_note.setObjectName("muted")
        self.import_note.setVisible(False)
        lay.addWidget(self.import_note)
        self._fill(people, {p.key for p in current})

        typed = QHBoxLayout()
        typed.setSpacing(8)
        label = QLabel("명단에 없는 사람")
        label.setObjectName("fieldLabel")
        typed.addWidget(label)
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("이름")
        self.name_edit.textChanged.connect(self._sync)
        typed.addWidget(self.name_edit, 1)
        self.org_edit = QLineEdit()
        self.org_edit.setPlaceholderText("소속(기관 · 회사)")
        self.org_edit.textChanged.connect(self._sync)
        typed.addWidget(self.org_edit, 2)
        lay.addLayout(typed)
        outside_pool = [p for p in current if p.key not in {q.key for q in people}]
        if outside_pool:                           # 전에 적은 사람(명단 밖)은 칸에 다시
            self.name_edit.setText(outside_pool[0].name)
            self.org_edit.setText(outside_pool[0].org)

        self.chosen_text = WrapLabel("")
        self.chosen_text.setObjectName("muted")
        lay.addWidget(self.chosen_text)
        self.warning = WrapLabel("")
        self.warning.setObjectName("fieldError")
        lay.addWidget(self.warning)

        buttons = QHBoxLayout()
        self.cancel_button = QPushButton("취소")
        self.cancel_button.setObjectName("ghost")
        self.cancel_button.setAutoDefault(False)
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch(1)
        self.none_button = QPushButton("지정 안 함 — 회의 자료에 있음")
        self.none_button.setObjectName("ghost")
        self.none_button.setAutoDefault(False)
        self.none_button.clicked.connect(self._none)
        buttons.addWidget(self.none_button)
        self.ok_button = QPushButton("이 사람으로 지정")
        self.ok_button.setObjectName("primary")
        self.ok_button.setAutoDefault(False)
        self.ok_button.clicked.connect(self._accept)
        buttons.addWidget(self.ok_button)
        lay.addLayout(buttons)
        self._sync()
        self.search.setFocus()

    # ── 명단 ───────────────────────────────────────────────────────────
    def _fill(self, people: list[externals.Person], keys: set[str]) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for person in people:
            item = QListWidgetItem(f"{person.name}  ·  {person.org}" if person.org else person.name)
            item.setData(Qt.UserRole, person)
            self.list.addItem(item)
            item.setSelected(person.key in keys)
        self.list.blockSignals(False)
        self.empty.setVisible(not people)

    def import_file(self, path: str) -> int:
        """엑셀을 명단에 더하고 목록을 다시 채운다(고른 사람 · 찾기 글은 그대로) → 새로 더한 수."""
        added, text = import_people(path)
        if added:
            self.changed = True
            keys = {item.data(Qt.UserRole).key for item in self.list.selectedItems()}
            self._fill(externals.load().people, keys)
            self._filter(self.search.text())
        self.import_note.setText(text)
        self.import_note.setVisible(True)
        return added

    def _import(self) -> None:
        path = pick_file(self)
        if path:
            self.import_file(path)
            self.search.setFocus()

    # ── 고르기 ─────────────────────────────────────────────────────────
    def candidates(self) -> list[externals.Person]:
        """지금 정할 사람들 — 목록에서 고른 사람(보이는 것) + 적은 사람."""
        out = [item.data(Qt.UserRole) for item in self.list.selectedItems() if not item.isHidden()]
        name = self.name_edit.text().strip()
        if name:
            typed = externals.Person(name, self.org_edit.text().strip())
            if typed.key not in {p.key for p in out}:
                out.append(typed)
        return out

    def _filter(self, text: str) -> None:
        words = [_squash(w) for w in str(text or "").split() if w.strip()]
        for i in range(self.list.count()):
            item = self.list.item(i)
            person: externals.Person = item.data(Qt.UserRole)
            hay = _squash(person.name) + "|" + _squash(person.org)
            item.setHidden(bool(words) and not all(w in hay for w in words))
        self._sync()

    def _sync(self) -> None:
        people = self.candidates()
        inside = [p for p in people if not externals.is_outside(p)]
        self.chosen_text.setText(("정할 사람: " + ", ".join(p.label() for p in people)) if people else "")
        if inside:
            self.warning.setText(f"{inside[0].name or '이름 없음'}: 소속이 비었거나 학교 안(강원대 · 학과 · 사업단)으로 보여 외부참석자가 아닙니다"
                                 " — 기관 · 회사 이름을 적으세요")
        else:
            self.warning.setText("")
        self.ok_button.setEnabled(bool(people) and not inside)

    def _double(self, item: QListWidgetItem) -> None:
        if self.name_edit.text().strip():
            return                                  # 적은 사람이 있으면 두 번 누르기로 바로 닫지 않는다
        self.list.clearSelection()
        item.setSelected(True)
        self._accept()

    def _accept(self) -> None:
        people = self.candidates()
        if not people or not all(externals.is_outside(p) for p in people):
            self._sync()
            return
        listed = {self.list.item(i).data(Qt.UserRole).key for i in range(self.list.count())}
        typed = [p for p in people if p.key not in listed]
        if typed and externals.add(typed):          # 적은 사람은 명단에 남긴다 — 다음 회의에서 목록으로 고르게
            self.changed = True
        self.outcome, self.people = "pick", people
        self.accept()

    def _none(self) -> None:
        self.outcome, self.people = "none", []
        self.accept()
