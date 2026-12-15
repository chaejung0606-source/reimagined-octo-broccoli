"""카드청구 — 공문(계획안)의 금액은 무시하고 회의록 · 결과보고 · 영수증의 금액으로 결제 건을 고른다 (2026-12-15).

소학회 회의비 결제 건 폴더에서 공문의 계획 금액 180,000원만 읽었는데(영수증은 회의록 PDF 2쪽의 그림) 그날 미청구 결제는 240,000원 · 122,000원
둘이라 앱이 고르지 못했다(담당자 "왜 못고르죠?" → "계획안 금액은 무시하고 회의록이나 결과보고에 있는 금액을 중심으로 찾아서 카드 내역을
선택해주세요"). 실명 · 실제 가맹점 · 승인번호는 없다.
"""
from datetime import date as D

import pytest

from claim_downloader.claims import card, card_ai, card_erp, minutes_pdf

PERIOD = (D(2026, 11, 9), D(2026, 12, 8))
NOTICE = "2026 소학회 회의비 지원 공문.pdf"
NOTICE_TEXT = "수신 내부결재\n제목 2026학년도 소학회 회의비 지원\n1. 예산: 교육·연구프로그램개발·운영비\n2. 금액: 180,000원\n붙임 1부. 끝."
MINUTES_TEXT = """회의록
회 의 일 시 2026. 11. 9.(월) 16:00 ~ 17:00 장 소 공5호관 106호
팀 명 가나
회 의 주 제 문제풀이 및 운영 방향 논의
{money}
회 의 내 용
안건1 문제를 풀이하고 접근 방법 및 분석 과정을 공유함
안건2 학습 방향을 논의함"""


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAIM_DOWNLOADER_HOME", str(tmp_path / "home"))


def payments(*rows):
    return [card.payment_from_cells(i, dict(zip(("k_USED_DATE", "k_SHOP_NAME", "k_USED_COST", "k_BAL_AMT", "k_CARD_NO", "k_APPRNO"), r)))
            for i, r in enumerate(rows)]


NOV9 = payments(("20261109", "라마", "240000", "240000", "****1946", "40934311"),
                ("20261109", "가나다식당", "122000", "122000", "****1946", "40091801"),
                ("20261110", "바사", "300000", "300000", "****4571", "04494231"))


def item(**over) -> card.CardItem:
    base = {"folder": "x", "name": "1109_(17)_소학회(가나) 회의비 지출", "code": "03", "used": D(2026, 11, 9), "amount": None,
            "req_div": "17"}
    base.update(over)
    return card.CardItem(**base)


def folder(tmp_path, *names):
    path = tmp_path / "1109_(17)_소학회(가나) 회의비 지출"
    path.mkdir()
    for name in names:
        (path / name).write_bytes(b"%PDF-1.4 fake")
    return path


def read_with(texts: dict):
    def read(path, pages=3):
        for name, text in texts.items():
            if path.endswith(name):
                return text
        return ""
    return read


# ── 공문(계획안)의 금액은 쓰지 않는다 ─────────────────────────────────────
def test_the_notice_plan_amount_is_not_the_amount(tmp_path):
    path = folder(tmp_path, NOTICE, "261109_가나.pdf")
    got = card.read_item(str(path), PERIOD, code_hint="03",
                         read_text=read_with({NOTICE: NOTICE_TEXT, "261109_가나.pdf": MINUTES_TEXT.format(money="")}))
    assert (got.amount, got.amount_from, got.plan_amount) == (None, "", 180000)
    note = next(n for n in got.notes if n.startswith("금액을 모름"))
    assert "공문의 계획 금액 180,000원은 쓰지 않음" in note and "직접 고르시면" in note
    assert got.blocking() == []                                   # 금액을 몰라도 넣기는 막지 않는다 — 사람이 고른다
    assert card_ai.needs(got)[0] == "금액"                         # 영수증 · 회의록 · 결과보고를 AI 로 본다


def test_pick_never_guesses_from_a_plan_amount():
    # 그 전에 '공문' 으로 읽어 둔 값이 와도 계획 금액 이하로 짐작하지 않는다
    index, why = card.pick(item(amount=180000, amount_from="공문"), NOV9)
    assert index is None and "계획 금액" not in why and "180,000원(공문에서 읽음)인 결제 건이 없음" in why
    index, why = card.pick(item(), NOV9)
    assert index is None and "맞는 결제 건이 2개" in why


# ── 회의록 · 결과보고의 쓴 금액 ───────────────────────────────────────────
def test_the_spent_amount_written_in_the_minutes_picks_the_payment(tmp_path):
    path = folder(tmp_path, NOTICE, "261109_가나 회의록.pdf")
    got = card.read_item(str(path), PERIOD, code_hint="03",
                         read_text=read_with({NOTICE: NOTICE_TEXT, "회의록.pdf": MINUTES_TEXT.format(money="회 의 비 사용 금액 122,000원")}))
    assert (got.amount, got.amount_from, got.plan_amount) == (122000, "회의록", 180000)
    assert any("쓴 금액(" in line for line in got.read_log)
    index, why = card.pick(got, NOV9)
    assert index == 1 and "금액" in why


def test_the_result_report_amount_is_the_spent_column_not_the_budget(tmp_path):
    report = "2026 소학회 회의 결과보고.pdf"
    path = folder(tmp_path, NOTICE, report)
    text = ("2026 소학회 회의 결과 보고\n1. 일 시 : 2026. 11. 9.(월) 16:00\n2. 장 소 : 공5호관 106호\n"
            "3. 예산 집행 내역\n구분 예산 집행액 집행률\n회의비 180,000 122,000 67.8%\n합계 180,000 122,000 67.8%")
    got = card.read_item(str(path), PERIOD, code_hint="03", read_text=read_with({NOTICE: NOTICE_TEXT, report: text}))
    assert (got.amount, got.amount_from) == (122000, f"결과보고({report})")
    assert card.pick(got, NOV9)[0] == 1


def test_a_receipt_still_comes_before_the_minutes(tmp_path):
    path = folder(tmp_path, "가나 카드 영수증.pdf", "261109_가나 회의록.pdf")
    receipt = "카드 영수증\n가맹점명 가나다식당\n승인번호 40091801\n합계 122,000 원\n승인일시 2026-11-09 19:15"
    got = card.read_item(str(path), PERIOD, code_hint="03",
                         read_text=read_with({"영수증.pdf": receipt, "회의록.pdf": MINUTES_TEXT.format(money="회의비 120,000원")}))
    assert (got.amount, got.amount_from) == (122000, "영수증")
    assert any("금액이 서로 다름" in n and "회의록 120,000" in n for n in got.notes)


def test_ai_spent_amount_from_the_result_report(tmp_path):
    path = folder(tmp_path, NOTICE)
    ai = card_ai.clean({"receipts": [], "meeting": None, "spent": {"file": "행사 결과보고.pdf", "amount": "122,000원"}})
    got = card.read_item(str(path), PERIOD, code_hint="03", read_text=read_with({NOTICE: NOTICE_TEXT}), ai_lookup=lambda f, fs: ai)
    assert (got.amount, got.amount_from) == (122000, "결과보고(AI 로 읽음)")
    assert "쓴 금액 있음" in card.ai_found_text(ai)


def test_ai_amount_beats_a_text_receipt_without_amount(tmp_path):
    """글자로 읽은 영수증 쪽이 승인번호만 있고 금액이 없어도 AI 가 금액을 읽었으면 그 금액."""
    path = folder(tmp_path, "가나 카드 영수증.pdf", NOTICE)
    ai = {"receipts": [{"file": "가나 카드 영수증.pdf", "amount": 122000, "date": "2026-11-09", "merchant": "가나다식당"}], "meeting": None}
    got = card.read_item(str(path), PERIOD, code_hint="03",
                         read_text=read_with({"영수증.pdf": "카드 영수증\n승인번호 40091801\n카드사 가나카드", NOTICE: NOTICE_TEXT}),
                         ai_lookup=lambda f, fs: ai)
    assert got.amount == 122000 and got.amount_from == "영수증(AI 로 읽음)"


def test_an_old_ai_result_without_amounts_is_read_once_more_when_the_amount_is_unknown(tmp_path):
    path = folder(tmp_path, NOTICE)
    files = card._files_under(str(path))
    card_ai.remember(str(path), files, card_ai.clean({"receipts": [], "meeting": None}))
    store = card_ai._load()
    for entry in store.values():
        entry["pv"] = 3                          # 쓴 금액을 받기 전의 판
    card_ai.cache_path().write_text(__import__("json").dumps({"v": 1, "items": store}, ensure_ascii=False), encoding="utf-8")
    got = card.read_item(str(path), PERIOD, code_hint="03", read_text=read_with({NOTICE: NOTICE_TEXT}), ai_lookup=card_ai.lookup)
    assert got.amount is None and got.ai_read is False


def test_the_prompt_asks_for_the_spent_amount_not_the_plan():
    prompt = card_ai.build_prompt("x", ["x/a.pdf"], "out.json")
    assert '"spent"' in prompt and "예산 · 계획(안) · 지원 금액" in prompt
    assert card_ai.PROMPT_V >= 4


# ── 넣을 때 — 금액을 모르는 건은 사람이 고른 결제 건의 금액으로 ───────────────────
def test_an_unknown_amount_takes_the_chosen_payment(monkeypatch):
    row = {"EXP_DT": "2026-11-09", "BUY_WHERE": "가나다식당", "REQ_AMT": "122,000"}
    monkeypatch.setattr(card_erp, "_selected", lambda frame: dict(row))
    asked, logs = [], []
    target = item(plan_amount=180000)
    result = card_erp.ItemResult(index=0, name="x")
    ok, _reason = card_erp._settle_choice(None, target, None, "맞는 결제 건이 2개", lambda m: asked.append(m) or True,
                                          lambda s: None, result, logs.append)
    assert ok
    assert (target.amount, target.amount_from) == (122000, "ERP 결제 건")
    assert any("금액을 못 읽어 직접 고르신 결제 건의 금액 122,000원" in r for r in result.review)


def test_the_preview_says_the_amount_is_unknown_and_the_plan_is_not_used():
    plan = card_erp.plan_item(item(plan_amount=180000), 0)
    entry = next(e for e in plan.entries if e.label == "결제 건")
    assert "금액 모름" in entry.value and "계획 금액 180,000원은 쓰지 않음" in entry.check


# ── 글에서 쓴 금액 읽기(minutes_pdf.spent_amount) ───────────────────────────
@pytest.mark.parametrize("text, amount", [
    ("회의비: 122,000원", 122000),
    ("예산 180,000원 / 집행 122,000원", 122000),
    ("회의비 122,000원(1인당 20,333원)", 122000),
    ("회의비 사용 내역: 식비 100,000원, 다과 22,000원, 합계 122,000원", 122000),
    ("식비 100,000원\n다과 22,000원\n합계 122,000원", 122000),
    ("구분 예산 집행액 집행률\n회의비 180,000 122,000 67.8%\n합계 180,000 122,000 67.8%", 122000),
    ("구분 계획 금액 실제 사용 금액\n회의비 180,000원 122,000원", 122000),
    ("사용 금액\n122,000원", 122000),
    ("총 사용금액 12만 2천원", 122000),
    ("식비 100,000원 다과 22,000원 계 122,000원", 122000),
    ("구분 예산 집행액 잔액\n회의비 180,000 122,000 58,000", 122000),
])
def test_spent_amounts(text, amount):
    assert minutes_pdf.spent_amount(text).amount == amount


@pytest.mark.parametrize("text", [
    "회의비 지원 신청 금액 180,000원",
    "소요예산: 180,000원",
    "회의비 예산 180,000원",
    "1인당 회의비 기준 50,000원 이내",
    "참석자 홍길동 202600001 010-1234-5678\n2026년 11월 9일 16:00",
    "식비 100,000원 다과 50,000원",                 # 합계가 없고 둘이 달라 어느 것인지 모른다
    "구분 예산 집행액\n식비 100,000 80,000\n다과 50,000 42,000",     # 표의 집행 열이 여럿인데 합계 줄이 없다
])
def test_no_spent_amount(text):
    assert minutes_pdf.spent_amount(text).amount is None
