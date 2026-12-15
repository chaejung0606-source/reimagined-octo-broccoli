"""카드청구 — 금액을 공문(계획)에서만 읽었을 때의 결제 건 고르기 (2026-12-15 실제 기록 · 담당자 "왜 못고르죠?").

소학회 회의비 결제 건 폴더에서 공문의 계획 금액 180,000원만 읽었는데(영수증은 회의록 PDF 2쪽의 그림) 그날 미청구 결제는 240,000원 · 122,000원 둘 —
둘 다 금액이 달라 앱이 고르지 않고 사람에게 물었다. 계획 금액은 지원 한도라 결제는 보통 그 이하다. 실명 · 실제 가맹점 · 승인번호는 없다.
"""
from datetime import date as D

from claim_downloader.claims import card, card_erp


def payments(*rows):
    return [card.payment_from_cells(i, dict(zip(("k_USED_DATE", "k_SHOP_NAME", "k_USED_COST", "k_BAL_AMT", "k_CARD_NO", "k_APPRNO"), r)))
            for i, r in enumerate(rows)]


def item(**over) -> card.CardItem:
    base = {"folder": "x", "name": "1109_(17)_소학회(가나) 회의비 지출", "code": "03", "used": D(2026, 11, 9), "amount": 180000,
            "amount_from": "공문", "req_div": "17"}
    base.update(over)
    return card.CardItem(**base)


NOV9 = payments(("20261109", "라마", "240000", "240000", "****1946", "40934311"),
                ("20261109", "가나다식당", "122000", "122000", "****1946", "40091801"),
                ("20261110", "바사", "300000", "300000", "****4571", "04494231"))


def test_a_plan_amount_picks_the_one_payment_under_it_that_day():
    index, why = card.pick(item(), NOV9)
    assert index == 1
    assert "계획 금액 180,000원 이하" in why and "가나다식당" in why and why.endswith("다름(확인)")


def test_an_actual_amount_that_is_not_there_is_not_guessed_from_the_plan_rule():
    # 회의록 · 영수증에서 읽은 금액은 결제 금액이다 — 그날 그 금액이 없으면 짐작하지 않는다(가맹점이 맞을 때만)
    index, why = card.pick(item(amount_from="회의록"), NOV9)
    assert index is None and "계획 금액" not in why


def test_two_payments_under_the_plan_or_none_go_to_the_person_with_the_reason():
    both = payments(("20261109", "라마", "150000", "150000", "****1946", "1"), ("20261109", "가나다식당", "122000", "122000", "****1946", "2"))
    index, why = card.pick(item(), both)
    assert index is None and "계획 금액 이하인 결제 건이 2개" in why
    index, why = card.pick(item(amount=100000), NOV9)
    assert index is None and "모두 계획 금액보다 큼" in why


def test_the_plan_rule_skips_rows_of_another_card_or_approval():
    assert card.pick(item(card_last="9999"), NOV9)[0] is None
    assert card.pick(item(approval="12345"), NOV9)[0] is None


def test_the_plan_rule_also_covers_an_amount_from_the_goods_sheet():
    assert card.pick(item(amount_from="물품 표", req_div="85"), NOV9)[0] == 1


def test_assign_settles_exact_amounts_before_guessing():
    # 같은 날 영수증 금액(122,000원)을 읽은 폴더가 있으면 그 줄은 그 폴더 것 — 계획 금액 폴더가 짐작으로 가로채 둘 다 사람에게 가지 않게
    exact = item(name="1109_(17)_다라 회의", amount=122000, amount_from="영수증")
    planned = item(name="1109_(17)_가나 회의")
    result = card.assign([planned, exact], NOV9)
    assert result[1][0] == 1 and "금액" in result[1][1]
    assert result[0][0] is None and "모두 계획 금액보다 큼" in result[0][1]


def test_assign_sends_two_guesses_for_the_same_row_to_the_person():
    one, two = item(name="1109_(17)_가나 회의"), item(name="1109_(17)_다라 회의")
    result = card.assign([one, two], NOV9)
    assert result[0][0] is None and result[1][0] is None
    assert all("다른 결제 건 폴더와 같은 줄" in why for _i, why in result)


def test_assign_guesses_after_the_exact_folder_took_its_row():
    # 계획 금액이 큰 폴더(300,000원)는 그날 둘 다 이하라 못 고르다가, 다른 폴더가 금액으로 122,000원 줄을 가져가면 남은 240,000원 줄
    exact = item(name="1109_(17)_다라 회의", amount=122000, amount_from="영수증")
    planned = item(name="1109_(17)_가나 회의", amount=300000)
    result = card.assign([planned, exact], NOV9)
    assert result[1][0] == 1 and result[0][0] == 0 and "계획 금액 300,000원 이하" in result[0][1]


def test_a_plan_guess_is_taken_without_asking_and_flagged(monkeypatch):
    row = {"EXP_DT": "2026-11-09", "BUY_WHERE": "가나다식당", "REQ_AMT": "122,000"}
    monkeypatch.setattr(card_erp, "_selected", lambda frame: dict(row))
    asked, logs = [], []
    target = item()
    result = card_erp.ItemResult(index=0, name="x")
    why = card.pick(target, NOV9)[1]
    ok, _reason = card_erp._settle_choice(None, target, 1, why, lambda m: asked.append(m) or True, lambda s: None, result, logs.append)
    assert ok and asked == []
    assert (target.amount, target.amount_from) == (122000, "ERP 결제 건")
    assert any("180,000원(공문)" in r and "122,000원으로 넣었습니다" in r for r in result.review)


def test_ai_amount_beats_a_text_receipt_without_amount(tmp_path, monkeypatch):
    """글자로 읽은 영수증 쪽이 승인번호만 있고 금액이 없어도 AI 가 금액을 읽었으면 그 금액 — 공문의 계획 금액으로 가지 않게."""
    monkeypatch.setenv("CLAIM_DOWNLOADER_HOME", str(tmp_path / "home"))
    folder = tmp_path / "1109_(17)_소학회(가나) 회의비 지출"
    folder.mkdir()
    (folder / "가나 카드 영수증.pdf").write_bytes(b"%PDF-1.4 fake")
    (folder / "2026 소학회 회의비 지원 공문.pdf").write_bytes(b"%PDF-1.4 fake")

    def read(path, pages=3):
        if "영수증" in path:
            return "카드 영수증\n승인번호 40091801\n카드사 가나카드"
        return "수신 내부결재\n제목 2026학년도 소학회 회의비 지원\n2. 금액: 180,000원\n붙임 1부. 끝."
    ai = {"receipts": [{"file": "가나 카드 영수증.pdf", "amount": 122000, "date": "2026-11-09", "merchant": "가나다식당"}], "meeting": None}
    got = card.read_item(str(folder), (D(2026, 11, 9), D(2026, 12, 8)), code_hint="03", read_text=read, ai_lookup=lambda f, fs: ai)
    assert got.amount == 122000 and got.amount_from == "영수증(AI 로 읽음)"
