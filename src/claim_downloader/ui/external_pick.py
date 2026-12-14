"""외부참석자 지정 창 — 회의록을 만들기 전에 회의 폴더마다 외부참석자를 정한다(minutes/externals.py).

담당자 2026-12-14: 회의록마다 외부참석자가 1명 이상이어야 한다 · "회의록을 만들기 전에 폴더별로 외부참석자를 먼저 지정하고 회의록을 만들기 시작,
여러개의 폴더의 경우 여러개의 폴더의 외부참석자를 지정하고 연속으로 회의록 제작".
앱은 누가 실제로 왔는지 모르므로 사람을 스스로 넣지 않는다. 이 창에서 담당자가 그 회의에 실제로 참석한 외부 사람을 명단(구글 시트 '외부참석자' 탭)에서
고르거나(여럿도) 이름 · 소속을 적는다. 서명부 같은 회의 자료에 외부참석자가 이미 있으면 [지정 안 함 — 회의 자료에 있음].

결과(outcome): "pick" — people 을 넣는다 · "none" — 지정 안 함(회의 자료대로) · "cancel" — 창을 닫음(정하지 않은 채로).
[이 사람으로 지정] 은 기본 단추가 아니다 — 찾기 칸에서 Enter 로 정해지지 않게(17절 결과 창과 같은 까닭).
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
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


class ExternalPickDialog(QDialog):
    def __init__(self, folders: list[str], people: list[externals.Person], current: list[externals.Person] | None = None,
                 step: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        self.folders = list(folders)
        self.outcome = "cancel"
        self.people: list[externals.Person] = []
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

        self.search = QLineEdit()
        self.search.setPlaceholderText("이름 · 소속으로 찾기")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        current = list(current or [])
        keys = {p.key for p in current}
        for person in people:
            item = QListWidgetItem(f"{person.name}  ·  {person.org}" if person.org else person.name)
            item.setData(Qt.UserRole, person)
            self.list.addItem(item)
            item.setSelected(person.key in keys)
        self.list.itemSelectionChanged.connect(self._sync)
        self.list.itemDoubleClicked.connect(self._double)
        lay.addWidget(self.list, 1)
        if not people:
            empty = WrapLabel("외부참석자 명단이 비어 있습니다 — 아래에 이름 · 소속을 적거나, 구글 시트 '외부참석자' 탭에 적어 두면 다음부터 여기에 보입니다.")
            empty.setObjectName("muted")
            lay.addWidget(empty)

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
        self.outcome, self.people = "pick", people
        self.accept()

    def _none(self) -> None:
        self.outcome, self.people = "none", []
        self.accept()
