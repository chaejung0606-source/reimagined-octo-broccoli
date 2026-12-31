"""카드청구 결제 건 고르기 — 사람이 직접 고른 줄은 믿는다 · 가맹점으로 고르기 (2026-12-14 실제 기록)."""
from datetime import date as D

from claim_downloader.claims import card, card_erp


def payments(*rows):
    return [card.payment_from_cells(i, dict(zip(("k_USED_DATE", "k_SHOP_NAME", "k_USED_COST", "k_BAL_AMT", "k_CARD_NO", "k_APPRNO"), r)))
            for i, r in enumerate(rows)]


def item(**over) -> card.CardItem:
    base = {"folder": "x", "name": "1111_(17)_가나팀 회의", "code": "03", "used": D(2026, 11, 11), "amount": 30000,
            "amount_from": "회의록", "req_div": "17"}
    base.update(over)
    return card.CardItem(**base)


DAY = payments(("20261111", "황가네", "456000", "456000", "****0624", "1"),
               ("20261111", "노천민물장어춘천온의점", "150000", "150000", "****2441", "2"),
               ("20261111", "온찬", "402400", "402400", "****1024", "3"))


def test_amount_not_on_that_day_is_told_with_where_it_was_read():
    index, why = card.pick(item(), DAY)
    assert index is None
    assert "30,000원(회의록에서 읽음)인 결제 건이 없음" in why and "노천민물장어" in why


def test_one_shop_on_that_day_is_picked_even_when_the_amount_was_misread():
    index, why = card.pick(item(merchant="노천민물장어"), DAY)
    assert index == 1 and "가맹점" in why and "다름(확인)" in why
    # 카드 뒷자리 · 승인번호가 다르면 고르지 않는다
    assert card.pick(item(merchant="노천민물장어", card_last="9999"), DAY)[0] is None
    assert card.pick(item(merchant="노천민물장어", approval="77"), DAY)[0] is None


class Screen:
    """미청구 카드내역에서 줄을 고르면 ERP 가 채우는 칸 — 사람이 [계속] 전에 고른다."""
    def __init__(self, picked: dict | None = None):
        self.picked = picked or {}


def _run(monkeypatch, screen, key, why, answers):
    monkeypatch.setattr(card_erp, "_selected", lambda frame: dict(screen.picked))
    asked = []

    def ask(message):
        asked.append(message)
        if answers:
            screen.picked = answers.pop(0)
            return True
        return False
    result = card_erp.ItemResult(index=0, name="x")
    logs = []
    target = item()
    ok, reason = card_erp._settle_choice(None, target, key, why, ask, lambda s: None, result, logs.append)
    return ok, reason, asked, result, target, logs


ROW = {"EXP_DT": "2026-11-11", "BUY_WHERE": "노천민물장어춘천온의점", "REQ_AMT": "150,000", "LNK_REQ_SEQ_NO": "9"}


def test_a_row_the_person_picked_is_taken_with_its_amount_without_asking_again(monkeypatch):
    ok, reason, asked, result, target, logs = _run(monkeypatch, Screen(ROW), None, "", [])
    assert (ok, asked) == (True, [])
    assert (target.amount, target.amount_from) == (150000, "ERP 결제 건")
    assert any("직접 고르신 결제 건" in r and "30,000원(회의록)" in r and "150,000원으로 넣었습니다" in r for r in result.review)
    assert any("150,000원으로 넣습니다" in line for line in logs)


def test_the_person_is_asked_only_while_no_row_is_picked(monkeypatch):
    ok, reason, asked, result, target, logs = _run(monkeypatch, Screen({}), None, "", [ROW])
    assert ok and len(asked) == 1 and "골라지지 않았습니다" in asked[0]
    assert target.amount == 150000


def test_a_different_day_the_person_picked_is_kept_and_flagged(monkeypatch):
    other = dict(ROW, EXP_DT="2026-11-12", REQ_AMT="30,000")
    ok, reason, asked, result, target, logs = _run(monkeypatch, Screen(other), None, "", [])
    assert ok and asked == []
    assert any("사용일이 폴더(11-11)와 다름(11-12)" in r for r in result.review)


def test_an_app_pick_that_does_not_match_asks_once_then_trusts_the_person(monkeypatch):
    wrong = dict(ROW, REQ_AMT="456,000", BUY_WHERE="황가네")
    ok, reason, asked, result, target, logs = _run(monkeypatch, Screen(wrong), 0, "사용일 · 금액 이 맞는 줄 하나", [ROW])
    assert ok and len(asked) == 1 and "앱이 고른 줄이 폴더와 맞지 않습니다" in asked[0]
    assert target.amount == 150000


def test_a_shop_pick_with_another_amount_goes_on_without_asking(monkeypatch):
    ok, reason, asked, result, target, logs = _run(monkeypatch, Screen(ROW), 1, "사용일 · 가맹점이 맞는 줄 하나 — 금액은 … 다름(확인)", [])
    assert ok and asked == []
    assert any(r.startswith("고른 결제 건") for r in result.review)


def test_stopping_when_asked_stops_the_item(monkeypatch):
    ok, reason, asked, result, target, logs = _run(monkeypatch, Screen({}), None, "", [])
    assert not ok and "멈춤" in reason
