"""카드청구 — 그날 같은 금액이 없을 때 결제 건 고르기 (2026-12-15 담당자 기록 17:22).

멈춘 세 건: ① 특강 결과보고 폴더(11-20)의 회의비가 그날 목록에 없었다(같은 금액 줄이 다른 날에 있을 수 있다)
② 특강 저녁 회의비 폴더의 결과보고 합계 456,000원 — 그날 결제는 150,000원 하나(행사 전체 금액 안에 드는 결제)
③ 클로드 구독 영수증(외화)을 AI 가 550원으로 읽어 그날 'ANTHROPIC* CLAUDE TEAM' 738,906원을 못 골랐다.
그리고 사람이 하던 줄(증빙까지 붙은)이 남은 새 카드청구 화면에 앱이 다른 청구서를 넣기 시작했다. 실명 · 실제 카드번호 · 승인번호는 없다.
"""
from datetime import date as D

import pytest

from claim_downloader import session as session_mod
from claim_downloader.claims import card, card_ai, card_erp


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAIM_DOWNLOADER_HOME", str(tmp_path / "home"))


def payments(*rows):
    return [card.payment_from_cells(i, dict(zip(("k_USED_DATE", "k_SHOP_NAME", "k_USED_COST", "k_BAL_AMT", "k_CARD_NO", "k_APPRNO"), r)))
            for i, r in enumerate(rows)]


def item(**over) -> card.CardItem:
    base = {"folder": "x", "name": "1120_(17)_특강 결과 보고", "code": "03", "used": D(2026, 11, 20), "amount": None, "req_div": "17"}
    base.update(over)
    return card.CardItem(**base)


# ── 가맹점 — 영문 상호는 가맹점을 가리는 낱말이 같으면 같은 가맹점 ───────────────────────
def test_latin_shop_names_match_by_a_distinctive_word():
    assert card.shop_match("Anthropic, PBC", "ANTHROPIC* CLAUDE TEAM")
    assert card.shop_match("Claude", "ANTHROPIC* CLAUDE TEAM")
    assert not card.shop_match("Korea Store", "KOREA ONLINE SHOP")      # 가맹점을 가리지 못하는 낱말뿐
    assert not card.shop_match("OpenAI", "ANTHROPIC* CLAUDE TEAM")
    assert card.shop_match("노천민물장어", "노천민물장어춘천온의점")


# ── ③ 외화 영수증 — 원으로 읽은 외화 금액은 쓰지 않고 가맹점 · 사용일로 ─────────────────────
def test_a_won_amount_too_small_for_a_card_payment_is_not_used():
    ai = {"receipts": [{"file": "receipt.pdf", "amount": 550, "merchant": "Anthropic, PBC", "date": "2026-12-07", "cardLast4": ""}]}
    got = card._ai_receipts(ai, "/f")
    assert got[0].amount is None and "550" in got[0].foreign


def test_the_ai_reports_the_currency_and_a_foreign_amount_is_not_won():
    cleaned = card_ai.clean({"receipts": [{"file": "r.png", "amount": 550, "currency": "USD", "foreignAmount": "550.00",
                                           "merchant": "Anthropic"}]})
    assert cleaned["receipts"][0]["amount"] is None and cleaned["receipts"][0]["foreign"] == "USD 550.00"
    won = card_ai.clean({"receipts": [{"file": "r.png", "amount": 45000, "currency": "KRW"}]})
    assert won["receipts"][0]["amount"] == 45000 and "foreign" not in won["receipts"][0]
    assert "currency" in card_ai.build_prompt("/f", ["/f/r.png"], "/f/out.json")
    assert "외화 영수증" in card.ai_found_text(cleaned)


def test_a_dollar_line_on_a_text_receipt_is_not_read_as_won():
    got = card.read_receipt("Receipt from Anthropic, PBC\nAmount paid $1,234.56\nDate paid 2026-12-07")
    assert got.amount is None and got.foreign == "$1,234.56"
    assert card.read_receipt("합계 45,000원\n승인번호 12345678").amount == 45000


def test_a_foreign_receipt_picks_the_payment_by_shop_and_day():
    rows = payments(("20261207", "ANTHROPIC* CLAUDE TEAM", "738906", "738906", "****4571", "11112222"),
                    ("20261207", "가나다식당", "30000", "30000", "****4571", "33334444"))
    index, why = card.pick(item(name="1207_(90)_클로드 결제", used=D(2026, 12, 7), merchant="Anthropic, PBC", req_div="90"), rows)
    assert index == 0 and "가맹점" in why


# ── ① 그날 없으면 앞뒤 며칠의 같은 금액 줄 하나 ─────────────────────────────────────
def test_the_same_amount_a_day_later_is_picked_as_a_guess():
    rows = payments(("20261120", "한국학회", "600000", "600000", "****1946", "1"),
                    ("20261121", "가나다식당", "401000", "401000", "****1946", "2"))
    it = item(amount=401000, amount_from="미리 보기에서 고침")
    index, why = card.pick(it, rows, guess=False)
    assert index is None and "같은 금액은 다른 날에: 11-21 가나다식당 401,000원" in why
    index, why = card.pick(it, rows)
    assert index == 1 and "사용일이 폴더(11-20)와 다름(확인)" in why
    # 그날 결제가 아예 없어도
    index, why = card.pick(it, rows[1:])
    assert index == 1 and "다름(확인)" in why


def test_two_same_amounts_nearby_or_a_far_day_are_not_guessed():
    rows = payments(("20261121", "가", "401000", "401000", "", ""), ("20261122", "나", "401000", "401000", "", ""))
    index, why = card.pick(item(amount=401000), rows)
    assert index is None and "같은 금액은 다른 날에" in why
    far = payments(("20261128", "가", "401000", "401000", "", ""))
    assert card.pick(item(amount=401000), far)[0] is None


# ── ② 결과보고의 행사 전체 금액 — 그날 그 안에 드는 결제 건 하나 ───────────────────────
def test_a_report_total_covers_the_one_smaller_payment_that_day():
    rows = payments(("20261125", "노천민물장어", "150000", "150000", "****1946", "5"),
                    ("20261126", "라마", "300000", "300000", "****1946", "6"))
    it = item(name="1125_(17)_특강 저녁 회의비", used=D(2026, 11, 25), amount=456000, amount_from="결과보고(운영 결과 보고.pdf)")
    assert card.pick(it, rows, guess=False)[0] is None
    index, why = card.pick(it, rows)
    assert index == 0 and "안에 드는 줄 하나" in why and "다름(확인)" in why


def test_a_receipt_amount_or_two_smaller_payments_are_not_covered():
    rows = payments(("20261125", "노천민물장어", "150000", "150000", "", ""))
    receipt = item(used=D(2026, 11, 25), amount=456000, amount_from="영수증")
    assert card.pick(receipt, rows)[0] is None              # 영수증 금액은 결제 금액 그대로 — 짐작하지 않는다
    two = payments(("20261125", "가", "150000", "150000", "", ""), ("20261125", "나", "100000", "100000", "", ""))
    report = item(used=D(2026, 11, 25), amount=456000, amount_from="결과보고(x.pdf)")
    index, why = card.pick(report, two)
    assert index is None and "없음" in why


def test_assign_does_not_let_a_guess_take_a_row_another_folder_matches_exactly():
    rows = payments(("20261125", "노천민물장어", "150000", "150000", "", ""))
    exact = item(name="1125_(17)_다른 회의", used=D(2026, 11, 25), amount=150000, amount_from="영수증")
    report = item(name="1125_(17)_특강 저녁 회의비", used=D(2026, 11, 25), amount=456000, amount_from="결과보고(x.pdf)")
    got = card.assign([report, exact], rows)
    assert got[1][0] == 0 and got[0][0] is None


# ── 넣을 때 — 앞뒤 날의 같은 금액 줄은 사용일이 달라도 그 줄 ─────────────────────────────
def test_the_selection_check_accepts_another_day_only_for_that_guess():
    it = item(amount=401000)
    state = {"EXP_DT": "2026-11-21", "REQ_AMT": "401,000", "BUY_WHERE": "가나다식당"}
    ok, bad = card_erp._selection_matches(it, state)
    assert not ok and "사용일" in bad
    ok, bad = card_erp._selection_matches(it, state, any_day=True)
    assert ok, bad


# ── 사람이 하던 줄이 남은 새 카드청구 화면 ─────────────────────────────────────────
class _Sheet:
    def __init__(self, statuses):
        self.items = [card.CardItem(folder="x", status=s) for s in statuses]


def _session(logs):
    s = object.__new__(session_mod.ErpSession)
    s.log = logs.append
    return s


def test_an_unsaved_line_with_evidence_is_shown_once_and_stop_stops(monkeypatch):
    logs, asked = [], []
    monkeypatch.setattr(card_erp, "_link", lambda frame, element_id: "회의일자:20261120 회의장소:가나")
    s = _session(logs)
    assert s._warn_unsaved_line(object(), _Sheet(["", ""]), lambda m: asked.append(m) or False) is False
    assert asked and "[저장] 하지 않은 줄" in asked[0] and "회의일자:20261120" in asked[0]
    assert s._warn_unsaved_line(object(), _Sheet(["", ""]), lambda m: True) is True


def test_the_apps_own_stopped_line_or_no_evidence_does_not_ask(monkeypatch):
    asked = []
    s = _session([])
    monkeypatch.setattr(card_erp, "_link", lambda frame, element_id: "회의일자:20261120")
    assert s._warn_unsaved_line(object(), _Sheet(["saved", "stopped"]), lambda m: asked.append(m) or False) is True
    monkeypatch.setattr(card_erp, "_link", lambda frame, element_id: "")
    assert s._warn_unsaved_line(object(), _Sheet(["", ""]), lambda m: asked.append(m) or False) is True
    assert not asked
