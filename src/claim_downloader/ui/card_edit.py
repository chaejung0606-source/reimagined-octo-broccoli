"""카드 결제 건 고치기 창 — 미리 보기 · 넣기 확인 창 · 카드 패널에서 고른 결제 건의 틀린 값을 고친다(담당자 2026-12-14
"미리보기에서 틀린내용이 있으면 수정할 수 있게 해주세요"). 고친 값은 claims/card_edits 가 사용자 폴더에 남기고, 폴더를 다시 읽어도 먼저 쓴다.
빈 칸은 '고치지 않음'(폴더에서 읽은 대로). [고친 값 지우기] 는 폴더에서 읽은 대로 돌아간다.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from ..claims import card, card_edits
from .widgets import WrapLabel

SNACK_TEXT = ("폴더에서 읽은 대로", "식비 — 회의비(식비)(A)", "다과비 — 식비청구 '아니오' · 회의비(다과)(B)")


class CardEditDialog(QDialog):
    """결제 건 하나 — 금액 · 사용일 · 청구구분 · 가맹점, 회의비면 회의록등록 칸(시각 · 장소 · 목적 · 내용 · 참석자). 결과는 values · cleared."""

    def __init__(self, parent: QWidget | None, item: card.CardItem):
        super().__init__(parent)
        self.setWindowTitle("결제 건 고치기")
        self.item = item
        self.cleared = False
        self.values: dict = {}
        saved = card_edits.load(item.folder)
        meeting = item.meeting or card.Minutes()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 14)
        outer.setSpacing(10)
        title = QLabel(item.title or item.name)
        title.setObjectName("cardTitle")
        outer.addWidget(title)
        help_text = WrapLabel("틀린 칸만 고치세요. 고친 값은 이 PC 에 남아 폴더를 다시 읽어도 먼저 씁니다(영수증 · 회의록 · AI 보다). "
                              "결제 건은 고친 사용일 · 금액으로 미청구 카드내역에서 고릅니다."
                              + (f"  — 전에 고친 값이 있습니다({saved.get('at', '')})." if saved else ""))
        help_text.setObjectName("muted")
        outer.addWidget(help_text)

        body = QWidget()
        form = QFormLayout(body)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setVerticalSpacing(8)
        self.used = QLineEdit(f"{item.used:%Y-%m-%d}" if item.used else "")
        self.used.setPlaceholderText("2026-11-11 (20261111 · 11-11 도 됨)")
        form.addRow("사용일", self.used)
        self.amount = QLineEdit(f"{item.amount:,}" if item.amount is not None else "")
        self.amount.setPlaceholderText("150,000")
        self.amount.setToolTip(f"지금 값의 출처: {item.amount_from}" if item.amount_from else "")
        form.addRow("금액(원)", self.amount)
        self.div = QComboBox()
        codes = list(dict.fromkeys(card.REQ_DIV_NAMES))
        for code in codes:
            self.div.addItem(f"({code}) {card.REQ_DIV_NAMES[code]}", code)
        if item.req_div in codes:
            self.div.setCurrentIndex(codes.index(item.req_div))
        form.addRow("청구구분", self.div)
        self.merchant = QLineEdit(item.merchant)
        self.merchant.setPlaceholderText("영수증의 가맹점 — 같은 날 결제 건이 여럿일 때 고르는 데 씀")
        form.addRow("가맹점", self.merchant)

        self.meeting_box = QWidget()
        meet = QFormLayout(self.meeting_box)
        meet.setContentsMargins(0, 6, 0, 0)
        meet.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        meet.setVerticalSpacing(8)
        times = QHBoxLayout()
        self.start = QLineEdit(meeting.start)
        self.start.setPlaceholderText("17:30")
        self.end = QLineEdit("" if meeting.end_guessed else meeting.end)
        self.end.setPlaceholderText("비우면 시작 + 1시간")
        times.addWidget(self.start)
        times.addWidget(QLabel("~"))
        times.addWidget(self.end)
        meet.addRow("회의 시각", times)
        self.place = QLineEdit(meeting.place)
        meet.addRow("회의 장소", self.place)
        self.agenda = QLineEdit(meeting.agenda)
        meet.addRow("회의 목적", self.agenda)
        self.content = QPlainTextEdit("\n".join(meeting.content))
        self.content.setMinimumHeight(110)
        meet.addRow("회의 내용", self.content)
        people = [[name, org, meeting.numbers.get(card._squash(name), "")] for org, name in meeting.attendees]
        self.people = QPlainTextEdit(card_edits.people_text(people))
        self.people.setPlaceholderText("한 줄에 한 사람 — 이름 · 소속 · 학번(사번)")
        self.people.setMinimumHeight(110)
        meet.addRow("참석자", self.people)
        self.snack = QComboBox()
        self.snack.addItems(SNACK_TEXT)
        if "snack" in saved:
            self.snack.setCurrentIndex(2 if saved["snack"] else 1)
        meet.addRow("회의비", self.snack)
        form.addRow(self.meeting_box)
        self.div.currentIndexChanged.connect(self._show_meeting)
        self._show_meeting()

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        self.error = WrapLabel("")
        self.error.setObjectName("fieldError")
        self.error.hide()
        outer.addWidget(self.error)
        buttons = QHBoxLayout()
        self.clear_button = QPushButton("고친 값 지우기")
        self.clear_button.setObjectName("ghost")
        self.clear_button.setToolTip("폴더에서 읽은 대로 돌아갑니다.")
        self.clear_button.setEnabled(bool(saved))
        self.clear_button.clicked.connect(self._clear)
        buttons.addWidget(self.clear_button)
        buttons.addStretch(1)
        cancel = QPushButton("취소")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        ok = QPushButton("고친 값 저장")
        ok.setObjectName("primary")
        ok.setAutoDefault(False)
        ok.clicked.connect(self._save)
        buttons.addWidget(ok)
        outer.addLayout(buttons)
        self.resize(640, 720 if self.meeting_box.isVisibleTo(self) else 420)

    def _show_meeting(self) -> None:
        self.meeting_box.setVisible(self.div.currentData() == "17")

    def _changed(self) -> dict:
        """폴더에서 읽은 값과 다른 칸만 — 같은 값을 '고친 값' 으로 남기면 나중에 폴더를 고쳐도 옛 값이 이긴다."""
        item, m = self.item, self.item.meeting or card.Minutes()
        old = card_edits.load(item.folder)
        out: dict = {}

        def differs(name: str, now, before) -> bool:
            return name in old or (now not in ("", None) and now != before)

        amount = card_edits.parse_amount(self.amount.text())
        if differs("amount", amount, item.amount):
            out["amount"] = amount
        day = card_edits.parse_day(self.used.text())
        if differs("used", day, item.used):
            out["used"] = day
        div = str(self.div.currentData() or "")
        if differs("req_div", div, item.req_div):
            out["req_div"] = div
        if differs("merchant", self.merchant.text().strip(), item.merchant):
            out["merchant"] = self.merchant.text().strip()
        if div == "17":
            for name, edit, before in (("start", self.start, m.start), ("end", self.end, "" if m.end_guessed else m.end),
                                       ("place", self.place, m.place), ("agenda", self.agenda, m.agenda)):
                text = edit.text().strip()
                if differs(name, text, before):
                    out[name] = text
            content = self.content.toPlainText().strip()
            if differs("content", content, "\n".join(m.content).strip()):
                out["content"] = content
            people = card_edits.parse_people(self.people.toPlainText())
            before = card_edits.parse_people(card_edits.people_text(
                [[name, org, m.numbers.get(card._squash(name), "")] for org, name in m.attendees]))
            if differs("attendees", people, before):
                out["attendees"] = people
            if self.snack.currentIndex() > 0:
                out["snack"] = self.snack.currentIndex() == 2
        return out

    def _save(self) -> None:
        bad = []
        if self.used.text().strip() and card_edits.parse_day(self.used.text()) is None:
            bad.append("사용일을 읽지 못했습니다 — 2026-11-11 꼴로 적으세요")
        if self.amount.text().strip() and not card_edits.parse_amount(self.amount.text()):
            bad.append("금액을 읽지 못했습니다 — 숫자로 적으세요")
        for edit, label in ((self.start, "시작 시각"), (self.end, "끝 시각")):
            if self.div.currentData() == "17" and edit.text().strip() and not card_edits.parse_time(edit.text()):
                bad.append(f"{label}을 읽지 못했습니다 — 17:30 꼴로 적으세요")
        if bad:
            self.error.setText(" · ".join(bad))
            self.error.show()
            return
        self.values = self._changed()
        self.accept()

    def _clear(self) -> None:
        self.cleared = True
        self.values = {}
        self.accept()


def edit_item(parent: QWidget | None, item: card.CardItem) -> bool:
    """창을 띄워 고친 값을 남긴다 — 고쳤거나 지웠으면 True(그 결제 건을 다시 읽을 것)."""
    dialog = CardEditDialog(parent, item)
    if dialog.exec() != QDialog.Accepted:
        return False
    if dialog.cleared:
        card_edits.forget(item.folder)
        return True
    if not dialog.values:
        return False
    card_edits.save(item.folder, dialog.values)
    return True
