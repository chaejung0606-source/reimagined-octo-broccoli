"""일반청구 화면 오른쪽 칸의 '카드' 패널 — 종류가 카드인 결제 기간 폴더를 고르면 '청구 내용' 칸 대신 보인다(2026-10-20).

한 폴더(claims.card.CardJob)를 비목마다 청구서 · 결제 건마다 한 줄로 보여 준다. 고칠 것은 폴더 이름(사용일 · 금액 · [회의비])이나
폴더 안 파일이고, 고친 뒤 [다시 읽기]. ERP 에 넣는 것은 청구서(비목) 하나씩 — 위의 '넣을 청구서' 로 고르고 ③ 의 [ERP 에 넣기]
(claims/card_erp.py). 넣은 결제 건은 '저장됨' 으로 남아 다시 누르면 남은 것만 넣는다.
"""
from __future__ import annotations

import html
import os

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ...claims import card, card_erp
from ..tokens import COLORS
from ..widgets import Field, PillDelegate, WrapLabel, muted_label

COLUMNS = [("상태", 84), ("청구구분", 112), ("비목", 40), ("사용일", 70), ("건명", 140), ("금액", 80), ("확인", None)]
COL_STATE, COL_DIV, COL_CODE, COL_DATE, COL_TITLE, COL_AMOUNT, COL_NOTES = range(7)
DIV_TONE = {"17": "info", "85": "info", "90": "neutral"}
STATE_TEXT = {"saved": ("저장됨", "success"), "running": ("넣는 중", "info"), "review": ("저장·확인", "warning"),
              "stopped": ("멈춤", "danger"), "skipped": ("건너뜀", "neutral"), "planned": ("미리 봄", "neutral")}
HOW_TO = ("청구서 폴더 이름 = 대표적요 그대로 — 예 '03_[교육연구프로그램개발운영비] 카드 결제 건(26.10.09.~26.11.08.)'. 그 안의 결제 건 폴더 = "
          "카드 사용 건마다 'YYMMDD_(NN)_건명' — 예 '261012_(17)_안전한지피유' (YYMMDD 는 사용일, NN 은 ERP 청구구분 번호: 17 회의비 · 85 소모성물품 · 90 기타 …). "
          "청구서 폴더 바로 아래의 공문 · 엑셀 같은 파일은 보지 않습니다. "
          "금액은 영수증 PDF · 회의록에서 찾고, 영수증 사진 · 회의록 PDF 처럼 글자로 못 읽는 것은 AI(Claude Code)가 읽습니다(건마다 수십 초 — 한 번 읽은 것은 "
          "파일을 바꾸기 전까지 다시 읽지 않음). 그래도 틀리면 건명 끝에 '45,000원' 을 적어 주세요 — 폴더 이름의 금액이 먼저입니다. "
          "결제 건 폴더 안의 '기타' 폴더는 읽지도 붙이지도 않습니다. 회의록이 따로 없는 회의비(특강 · 행사)는 결과보고 · 계획(안) · 서명부로 회의록등록을 채웁니다. 번호를 안 적으면 회의록이 있으면 회의비, "
          "물품 표(품명 엑셀)가 있으면 소모성물품, 아니면 기타.")


def _money(value) -> str:
    return f"{value:,}" if isinstance(value, int) else ""


def item_detail(item: card.CardItem, base: str = "", plan: card_erp.ItemResult | None = None) -> str:
    """한 결제 건의 자세한 내용 — 패널 아래 칸 · 미리 보기 창의 '자세히' 칸. plan 이 있으면 ERP 에 넣을 값(card_erp.plan_item)도."""
    lines = [f"{item.name}" + (" — ERP 에 임시저장함" if item.status == "saved" else ""),
             f"사용일 {item.used:%Y-%m-%d}" if item.used else "사용일 모름",
             f"금액 {_money(item.amount) or '모름'}원" + (f" (출처: {item.amount_from})" if item.amount_from else "")
             + (f" · 공문 계획 {item.plan_amount:,}원은 쓰지 않음" if item.plan_amount else ""),
             f"청구구분 {item.req_div_name} — {item.req_div_from}"]
    if plan is not None:
        lines.append("ERP 에 넣을 것:" if plan.status == "planned" else "ERP 에 넣은 것:" if plan.lines else "")
        lines += ["  " + line for line in plan.lines]
    else:
        lines.append(f"줄 적요(기타일 때): {item.summary}")
    found = [f"가맹점 {item.merchant}" if item.merchant else "", f"카드 …{item.card_last}" if item.card_last else "",
             f"승인번호 {item.approval}" if item.approval else ""]
    if any(found):
        lines.append("영수증 · 회의록에서: " + " · ".join(x for x in found if x))
    if item.ai_found:
        lines.append("AI 가 읽은 것: " + item.ai_found)
    if item.minutes:
        lines.append(f"회의록: {os.path.basename(item.minutes)}")
    if item.event_docs:
        lines.append("회의록 대신(특강 · 행사 문서): " + " · ".join(os.path.basename(p) for p in item.event_docs))
    if item.conference:
        conf = item.conference
        lines.append(f"학회: {conf.name or '모름'} · 기간 {conf.period or '모름'} · 장소 {conf.place or '모름'}")
    if item.notice:
        lines.append(f"공문: {os.path.basename(item.notice)}" + (f" (비목 {item.notice_code})" if item.notice_code else ""))
    if item.req_div == "17":
        # 영수증 대신 카드매출전표로 갈음할 때 — 회의 장소와 가맹점 주소의 도 · 시가 같아야 한다(담당자 2026-10-20)
        lines.append(f"회의 장소 지역: {item.meeting_region or '모름'} ({item.meeting_region_from})"
                     + (f" · 가맹점 주소: {item.shop_address}" if item.shop_address else " · 가맹점 주소는 ERP 에 넣을 때 회의록등록 창에서 확인"))
    if item.goods:
        lines.append(f"물품 표: {os.path.basename(item.goods.path)} ({item.goods.sheet}) — {len(item.goods.rows)}줄"
                     + (f" · 합계 {item.goods.total:,}원" if item.goods.total else ""))
        lines += [f"  {r['name']} {r.get('spec') or ''} × {r.get('qty') or '?'} = {_money(r.get('amount')) or '?'}" for r in item.goods.rows[:12]]
    lines.append(f"파일 {len(item.files)}개")
    lines += ["  " + (os.path.relpath(p, base) if base else os.path.basename(p)) for p in item.files[:20]]
    lines += ["확인: " + n for n in item.blocking() + item.notes]
    return "\n".join(lines)


def _esc(text) -> str:
    return html.escape(str(text or ""))


def review_of(item: card.CardItem, plan: card_erp.ItemResult | None = None) -> list[str]:
    """확인할 것 — 계획이 있으면 그것(폴더에서 본 것 + 넣을 때 볼 것), 없으면 폴더에서 본 것. 같은 글은 한 번."""
    return list(dict.fromkeys(plan.review if plan is not None else item.blocking() + item.notes))


def item_html(item: card.CardItem, base: str = "", plan: card_erp.ItemResult | None = None) -> str:
    """한 결제 건을 세 덩어리로 — ① 확인할 것 ② ERP 에 넣을 값(칸 · 값 · 어디서, 볼 칸은 칠함) ③ 읽은 곳.
    담당자 2026-11-11: "확인이 필요한 내용 가독성이 너무 좋지 않습니다 … 논리적으로 구성되어서 한눈에 뭐가 입력되고 뭐가 확인이 필요한 건지".
    전에는 한 줄에 '확인할 것' 을 이어 붙여 잘렸고, 넣을 값과 근거가 줄글로 섞였다."""
    c = COLORS
    head = f"{item.used:%m-%d}" if item.used else "사용일 모름"
    amount = f"{item.amount:,}원" if item.amount is not None else "금액 모름"
    out = [f'<div style="font-size:16px; font-weight:700; color:{c["text"]};">{_esc(head)} · {_esc(item.title or item.name)} · {_esc(amount)}</div>',
           f'<div style="color:{c["text_muted"]};">{_esc(item.req_div_name or "청구구분 모름")} — {_esc(item.req_div_from)}'
           + (" · ERP 에 임시저장함" if item.status == "saved" else "") + "</div>"]

    review = review_of(item, plan)
    if review:
        out.append(f'<p style="margin:12px 0 4px 0; font-weight:700; color:{c["warning"]};">확인할 것 {len(review)}건</p>')
        rows = "".join(f'<tr><td width="30" valign="top" nowrap style="color:{c["warning"]}; font-weight:700;">{n}.</td>'
                       f'<td style="color:{c["text"]};">{_esc(text)}</td></tr>' for n, text in enumerate(review, 1))
        out.append(f'<table width="100%" cellspacing="0" cellpadding="5" bgcolor="{c["warning_bg"]}">{rows}</table>')
    else:
        out.append(f'<p style="margin:12px 0 4px 0; font-weight:700; color:{c["success"]};">확인할 것 없음 — 아래 값 그대로 넣습니다</p>')

    entries = plan.entries if plan is not None else []
    if entries:
        title = "ERP 에 넣을 값" if plan.status == "planned" else "ERP 에 넣은 값"
        out.append(f'<p style="margin:14px 0 4px 0; font-weight:700; color:{c["text"]};">{title}'
                   f'<span style="font-weight:400; color:{c["text_muted"]};">  — 칠한 줄이 확인할 값</span></p>')
        rows = [f'<tr bgcolor="{c["surface_alt"]}"><td width="96"><b>칸</b></td><td><b>넣을 값</b></td><td width="36%"><b>어디서</b></td></tr>']
        for e in entries:
            bg = f' bgcolor="{c["warning_bg"]}"' if e.check else ""
            check = f'<br><span style="color:{c["warning"]}; font-weight:700;">확인: {_esc(e.check)}</span>' if e.check else ""
            rows.append(f'<tr{bg}><td valign="top"><b>{_esc(e.label)}</b></td><td valign="top">{_esc(e.value)}{check}</td>'
                        f'<td valign="top" style="color:{c["text_muted"]};">{_esc(e.source)}</td></tr>')
        out.append(f'<table width="100%" cellspacing="0" cellpadding="5" style="border-color:{c["border"]};" border="1">{"".join(rows)}</table>')
    elif plan is None:
        out.append(f'<p style="color:{c["text_muted"]};">[미리 보기] 를 누르면 ERP 에 넣을 값(회의록등록 창 · 참석자 · 첨부)이 칸마다 보입니다.</p>')

    facts = [f"금액: {_money(item.amount) or '모름'}원" + (f" — {item.amount_from}" if item.amount_from else "")]
    if item.plan_amount:
        facts.append(f"공문(계획) 금액: {item.plan_amount:,}원 — 결제 건 고르기에는 쓰지 않음(영수증 · 회의록 · 결과보고의 금액으로 고름)")
    found = [f"가맹점 {item.merchant}" if item.merchant else "", f"카드 …{item.card_last}" if item.card_last else "",
             f"승인번호 {item.approval}" if item.approval else ""]
    if any(found):
        facts.append("영수증 · 회의록에서: " + " · ".join(x for x in found if x))
    if item.receipt_pages:
        facts.append("영수증(다른 서류 안의 쪽에서 글자로 읽음): " + ", ".join(item.receipt_pages))
    if item.picture_pages:
        facts.append("영수증일 수 있는 그림이 든 쪽: " + ", ".join(item.picture_pages))
    if item.ai_found:
        facts.append("AI 가 읽은 것: " + item.ai_found)
    if item.minutes:
        facts.append(f"회의록: {os.path.basename(item.minutes)}")
    if item.event_docs:
        facts.append("회의록 대신(특강 · 행사 문서): " + " · ".join(os.path.basename(p) for p in item.event_docs))
    if item.conference:
        conf = item.conference
        facts.append(f"학회: {conf.name or '모름'}({conf.name_from}) · 기간 {conf.period or '모름'} · 장소 {conf.place or '모름'}")
    if item.notice:
        facts.append(f"공문: {os.path.basename(item.notice)}" + (f" (비목 {item.notice_code})" if item.notice_code else ""))
    if item.req_div == "17":
        facts.append(f"회의 장소 지역: {item.meeting_region or '모름'} ({item.meeting_region_from})"
                     + (f" · 가맹점 주소: {item.shop_address}" if item.shop_address else " · 가맹점 주소는 넣을 때 회의록등록 창에서 견줌"))
    if item.goods:
        facts.append(f"물품 표: {os.path.basename(item.goods.path)} ({item.goods.sheet}) — {len(item.goods.rows)}줄"
                     + (f" · 합계 {item.goods.total:,}원" if item.goods.total else ""))
    names = [(os.path.relpath(p, base) if base else os.path.basename(p)) for p in item.files[:20]]
    facts.append(f"파일 {len(item.files)}개: " + " · ".join(names) + (" …" if len(item.files) > 20 else ""))
    out.append(f'<p style="margin:14px 0 4px 0; font-weight:700; color:{c["text"]};">읽은 곳</p>')
    out.append("".join(f'<div style="color:{c["text_muted"]}; margin:2px 0;">· {_esc(f)}</div>' for f in facts))
    return "".join(out)


def sheet_label(sheet: card.CardSheet) -> str:
    left = sum(1 for i in sheet.items if i.status != "saved")
    done = len(sheet.items) - left
    return (f"{sheet.main_summary or '(비목 모름)'} — 결제 {len(sheet.items)}건 · {sheet.total:,}원"
            + (f" · 저장 {done}건" if done else "") + (f" · 결의번호 {sheet.req_cnt}" if sheet.req_cnt else ""))


class CardPanel(QWidget):
    """카드 결제 기간 폴더 하나 — 청구서(비목)마다 결제 건 줄. 넣을 청구서를 고른다."""

    reload_requested = Signal()
    sheet_changed = Signal()
    edit_requested = Signal(int)          # 고른 결제 건(그 청구서 안의 번호)을 고치기 — 담당자 2026-12-14

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("pageBody")
        self.job: card.CardJob | None = None
        self._items: list[card.CardItem] = []
        self._rows: dict[tuple[int, int], int] = {}          # (청구서 번호, 결제 건 번호) → 표 줄 — 고른 청구서의 것만
        self._plans: dict[int, card_erp.ItemResult] = {}     # 표 줄 → 미리 보기 계획

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.summary = WrapLabel("")
        self.summary.setObjectName("body")
        self.summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.summary)
        self.problems = WrapLabel("")
        self.problems.setObjectName("fieldError")
        layout.addWidget(self.problems)
        self.sheet_box = QComboBox()
        self.sheet_box.currentIndexChanged.connect(self._on_sheet)
        layout.addWidget(Field("넣을 청구서", self.sheet_box, "청구서(비목) 하나에 결제 건이 줄로 들어갑니다. 하나를 끝내면 ERP 에서 새 카드청구 화면을 띄우고 다음 것을."))

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels([name for name, _ in COLUMNS])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setMinimumHeight(120)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setTextElideMode(Qt.ElideRight)
        self.table.setItemDelegateForColumn(COL_STATE, PillDelegate(self.table))
        self.table.setItemDelegateForColumn(COL_DIV, PillDelegate(self.table))
        self.table.itemSelectionChanged.connect(self._on_selected)
        self.table.cellDoubleClicked.connect(lambda row, _col: self.edit_requested.emit(row))
        head = self.table.horizontalHeader()
        head.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        head.setStretchLastSection(True)
        head.setHighlightSections(False)
        for col, (_, width) in enumerate(COLUMNS):
            head.setSectionResizeMode(col, QHeaderView.Interactive)
            if width:
                self.table.setColumnWidth(col, width)
        layout.addWidget(self.table, 1)

        self.detail = WrapLabel("")
        self.detail.setObjectName("body")
        self.detail.setTextFormat(Qt.RichText)        # item_html — 확인할 것 · 넣을 값 표 · 읽은 곳
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.detail)
        self.skipped = muted_label("")
        self.skipped.setWordWrap(True)
        layout.addWidget(self.skipped)
        how = muted_label(HOW_TO)
        how.setWordWrap(True)
        layout.addWidget(how)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        foot.addStretch(1)
        open_button = QPushButton("폴더 열기")
        open_button.setObjectName("ghost")
        open_button.clicked.connect(self._open_folder)
        foot.addWidget(open_button)
        self.edit_button = QPushButton("고른 결제 건 고치기")
        self.edit_button.setObjectName("ghost")
        self.edit_button.setToolTip("금액 · 사용일 · 청구구분 · 회의록등록 칸(시각 · 장소 · 목적 · 내용 · 참석자)을 고칩니다 — 줄을 두 번 눌러도 됩니다. "
                                    "고친 값은 폴더를 다시 읽어도 남습니다.")
        self.edit_button.clicked.connect(self._edit_chosen)
        foot.addWidget(self.edit_button)
        self.reload_button = QPushButton("다시 읽기")
        self.reload_button.setObjectName("ghost")
        self.reload_button.setToolTip("폴더 이름이나 안의 파일을 고친 뒤 누르세요.")
        self.reload_button.clicked.connect(self.reload_requested.emit)
        foot.addWidget(self.reload_button)
        layout.addLayout(foot)

    # ── 채우기 ──────────────────────────────────────────────────────────
    def set_job(self, job: card.CardJob | None) -> None:
        same = job is not None and self.job is job          # 같은 폴더를 다시 보이면 고른 청구서를 그대로
        self.job = job
        self._plans = {}
        self.summary.setText("\n".join(job.summary_lines()) if job else "")
        problems = job.problems() if job else []
        self.problems.setText(("확인: " + " · ".join(problems)) if problems else "")
        self.problems.setVisible(bool(problems))
        self.skipped.setText(("결제 건으로 읽지 않은 것: " + " · ".join(job.skipped)) if job and job.skipped else "")
        self.skipped.setVisible(bool(job and job.skipped))
        keep = self.sheet_box.currentIndex()
        self.sheet_box.blockSignals(True)
        self.sheet_box.clear()
        for sheet in job.sheets if job else []:
            self.sheet_box.addItem(sheet_label(sheet))
        if job and job.sheets:
            first_left = next((i for i, s in enumerate(job.sheets) if any(it.status != "saved" for it in s.items)), 0)
            self.sheet_box.setCurrentIndex(keep if same and 0 <= keep < len(job.sheets) else first_left)
        self.sheet_box.blockSignals(False)
        self._fill_table()

    def _fill_table(self) -> None:
        """고른 청구서(비목)의 결제 건만 — 청구서마다 ERP 에 따로 넣으므로."""
        index = self.chosen_sheet()
        sheet = self.job.sheets[index] if index >= 0 else None
        self._items = list(sheet.items) if sheet else []
        self._rows = {(index, ii): ii for ii in range(len(self._items))}
        self.table.setRowCount(len(self._items))
        # 아래 자세히 칸(확인할 것 · 넣을 값 표)이 길어도 결제 건 표가 두어 줄로 눌리지 않게 — 여섯 줄까지는 다 보이게
        self.table.setMinimumHeight(min(40 + 34 * max(1, len(self._items)), 40 + 34 * 6))
        for row, item in enumerate(self._items):
            self._set_state_cell(row, "saved" if item.status == "saved" else "", "")
            div = QTableWidgetItem(item.req_div_name or "모름")
            div.setData(PillDelegate.ROLE, DIV_TONE.get(item.req_div, "info" if item.req_div in card.REQ_DIV_NAMES else "warning"))
            div.setToolTip(item.req_div_from)
            self.table.setItem(row, COL_DIV, div)
            cells = {COL_CODE: item.code or "?", COL_DATE: f"{item.used:%m-%d}" if item.used else "?",
                     COL_TITLE: item.title, COL_AMOUNT: _money(item.amount) or "모름",
                     COL_NOTES: f"{len(review_of(item))}건" if review_of(item) else "—"}
            for col, text in cells.items():
                cell = QTableWidgetItem(text)
                cell.setToolTip(f"금액 출처: {item.amount_from}" if col == COL_AMOUNT and item.amount_from else
                                "\n".join(review_of(item)) or "확인할 것 없음" if col == COL_NOTES else text)
                if col == COL_AMOUNT:
                    cell.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(row, col, cell)
        self.detail.setText("줄을 고르면 그 결제 건의 확인할 것 · ERP 에 넣을 값 · 읽은 곳이 여기 보입니다." if self._items else "")

    def _on_sheet(self, _index: int) -> None:
        self._plans = {}
        self._fill_table()
        self.sheet_changed.emit()

    def _set_state_cell(self, row: int, status: str, note: str) -> None:
        text, tone = STATE_TEXT.get(status, ("대기", "neutral"))
        cell = QTableWidgetItem(text)
        cell.setData(PillDelegate.ROLE, tone)
        cell.setToolTip(note or text)
        self.table.setItem(row, COL_STATE, cell)

    def chosen_sheet(self) -> int:
        index = self.sheet_box.currentIndex()
        return index if self.job and 0 <= index < len(self.job.sheets) else -1

    def set_item_status(self, sheet_index: int, item_index: int, status: str, note: str) -> None:
        row = self._rows.get((sheet_index, item_index))
        if row is not None:
            self._set_state_cell(row, status, note)
            self.table.scrollToItem(self.table.item(row, COL_STATE))

    def set_plans(self, sheet_index: int, plans: list[card_erp.ItemResult]) -> None:
        for plan in plans:
            row = self._rows.get((sheet_index, plan.index))
            if row is not None:
                self._plans[row] = plan
        self._on_selected()

    def set_locked(self, locked: bool) -> None:
        self.sheet_box.setEnabled(not locked)
        self.reload_button.setEnabled(not locked)
        self.edit_button.setEnabled(not locked)

    def _edit_chosen(self) -> None:
        rows = {i.row() for i in self.table.selectedItems()}
        if rows:
            self.edit_requested.emit(min(rows))

    def _on_selected(self) -> None:
        rows = {i.row() for i in self.table.selectedItems()}
        if rows and self.job:
            row = min(rows)
            self.detail.setText(item_html(self._items[row], self.job.folder, self._plans.get(row)))

    def _open_folder(self) -> None:
        if self.job:
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.job.folder))
