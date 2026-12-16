"""카드청구 — 다른 서류(학생이 낸 회의록 PDF · 공문 · 결과보고)의 한 쪽에 붙은 영수증.

담당자 2026-12-14 그림: 결제 건 폴더의 회의록 PDF 2쪽에 카드 영수증(합계 · 승인번호 · 가맹점)이 그림으로 붙어 있는데, 앱은 그 PDF 를 회의록으로만
읽고 공문의 계획 금액(180,000원)을 썼다 — "이걸 못읽어?" · "너무 대충하는거같아". 실명 · 실제 가맹점 · 승인번호는 없다(가나다식당 · 30001111).
"""
from __future__ import annotations

import json
import os
import zlib

import pytest

from claim_downloader.claims import card, card_ai, minutes_pdf
from claim_downloader import orgs

CLAIM = "03_[교육연구프로그램개발운영비] 소학회 카드 결제 건(26.11.09.-12.08.)"
ITEM = "261109_(17)_첨단 ICT 소학회(가나) 회의비 지출"
MINUTES = "261109_가나.pdf"
NOTICE = "2026-1 소학회 회의비 지원 공문.pdf"

MINUTES_TEXT = """회의록
회 의 일 시 2026. 11. 9.(월) 16:00 ~ 17:00 장 소 공5호관 106호
팀 명 가나
참 석 자
구분 이름 학과 학번 연락처
팀장 홍길동 컴퓨터공학과 202411111 010-1111-2222
팀원 김철수 경영학전공 202211111 010-1111-3333
외부 참여인력 이영희
회 의 주 제 디지털 포렌식 문제풀이 및 동아리 운영 방향 논의
회 의 내 용
안건1 포렌식 문제를 풀이하고 문제별 접근 방법 및 분석 과정 공유
안건2 문제풀이를 바탕으로 실무 역량 강화를 위한 학습 방향 논의"""

RECEIPT_TEXT = """가나다식당
122,000 원
블루투스결제 승인
승인일시 2026-11-09 19:15:53
승인번호 30001111
카드사 신한법인카드
카드번호 1111-2222-****-****
할부 일시불
금액 110,909 원
부가세 11,091 원
합계 122,000 원
가맹점명 가나다식당
주소 강원특별자치도 춘천시 중앙로 1"""

NOTICE_TEXT = "수신 내부결재\n제목 2026학년도 첨단 ICT 소학회 회의비 지원\n1. 예산: 교육·연구프로그램개발·운영비\n2. 금액: 180,000원\n붙임 1부. 끝."


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAIM_DOWNLOADER_HOME", str(tmp_path / "home"))


def make(tmp_path):
    claim = tmp_path / "26-11(11.09. ~ 12.08.)" / CLAIM
    item = claim / ITEM
    item.mkdir(parents=True)
    for name in (MINUTES, NOTICE):
        (item / name).write_bytes(b"%PDF-1.4 fake")
    return claim, item


def reader(second_page: str):
    """회의록 PDF 는 1쪽 회의록 + 2쪽(영수증 글자 또는 그림뿐이라 빈 글). 가짜 읽기는 쪽을 '\\f' 로 나눠 준다."""
    def read(path, pages=3):
        if os.path.basename(path) == MINUTES:
            return MINUTES_TEXT + "\f" + second_page
        return NOTICE_TEXT
    return read


def test_a_receipt_page_inside_the_minutes_pdf_is_read_and_beats_the_notice(tmp_path):
    claim, _item = make(tmp_path)
    item = card.load_job(str(claim), read_text=reader(RECEIPT_TEXT)).items[0]
    assert item.amount == 122000 and item.amount_from == f"영수증({MINUTES} 2쪽)"
    assert item.merchant == "가나다식당" and item.approval == "30001111"
    assert item.card_last == ""                                    # 끝 넷이 * 로 가려진 카드번호는 뒷자리로 쓰지 않는다
    assert item.receipt_pages == [f"{MINUTES} 2쪽"]
    assert not any("공문에서 읽음" in n for n in item.notes)
    assert card_ai.needs(item) == []                               # 글자로 읽었으니 AI 는 부르지 않는다
    # 회의록은 그대로 그 PDF 에서 — 영수증 쪽의 글이 회의 내용으로 이어지지 않는다
    assert item.meeting is not None and item.meeting.place == "공5호관 106호"
    assert "가나다식당" not in " ".join(item.meeting.content)
    assert item.minutes.endswith(MINUTES)


def test_a_picture_only_receipt_page_sends_the_item_to_ai_and_says_where_to_look(tmp_path, monkeypatch):
    claim, _item = make(tmp_path)
    monkeypatch.setattr(card, "pdf_pictures", lambda p: [2] if os.path.basename(p) == MINUTES else [])
    job = card.load_job(str(claim), read_text=reader(""))
    item = job.items[0]
    # 공문(계획안)의 금액은 금액으로 쓰지 않는다 — 참고로만(담당자 2026-12-15 "계획안 금액은 무시하고")
    assert (item.amount, item.amount_from, item.plan_amount) == (None, "", 180000)
    assert item.picture_pages == [f"{MINUTES} 2쪽"]
    note = next(n for n in item.notes if n.startswith("금액을 모름"))
    assert "공문의 계획 금액 180,000원은 쓰지 않음" in note
    assert f"영수증일 수 있는 그림: {MINUTES} 2쪽" in note and "AI 로 읽습니다" in note
    # 금액을 모르면 이름이 영수증인 파일이 없어도 AI 가 읽는다(전에는 '글자를 못 읽는 영수증' 알림이 있을 때만)
    assert card_ai.needs(item) == ["금액"] and card_ai.pending(job) == [item]


def test_the_ai_receipt_amount_replaces_the_planned_amount(tmp_path, monkeypatch):
    claim, folder = make(tmp_path)
    monkeypatch.setattr(card, "pdf_pictures", lambda p: [2] if os.path.basename(p) == MINUTES else [])
    found = {"receipts": [{"file": MINUTES, "amount": 122000, "date": "2026-11-09", "merchant": "가나다식당",
                           "approvalNo": "30001111", "cardLast4": ""}], "meeting": None, "snack": False, "notes": ""}
    item = card.load_job(str(claim), read_text=reader(""), ai_lookup=lambda f, files: found).items[0]
    assert (item.amount, item.amount_from) == (122000, "영수증(AI 로 읽음)")
    assert item.merchant == "가나다식당" and item.approval == "30001111"
    assert item.picture_pages == [] and not any("공문에서 읽음" in n for n in item.notes)
    # AI 도 못 읽었으면 사람에게 그 쪽을 보고 고치라고
    empty = {"receipts": [], "meeting": None, "snack": None, "notes": ""}
    again = card.load_job(str(claim), read_text=reader(""), ai_lookup=lambda f, files: empty).items[0]
    note = next(n for n in again.notes if n.startswith("금액을 모름"))
    assert "AI 도 그 그림에서 금액을 못 읽음" in note and "[이 결제 건 고치기]" in note
    assert card_ai.needs(again) == ["금액"] and again.ai_read            # 이미 읽었으니 다시 맡기지는 않는다(pending)
    failed = card.load_job(str(claim), read_text=reader(""), ai_lookup=lambda f, files: {"failed": "로그인 풀림"}).items[0]
    assert "AI 로 읽지 못함, 그 쪽의 영수증을 보고" in next(n for n in failed.notes if n.startswith("금액을 모름"))


def test_an_older_ai_reading_without_a_receipt_is_read_once_more_only_when_the_amount_is_planned(tmp_path, monkeypatch):
    claim, folder = make(tmp_path)
    files = card._files_under(str(folder))
    old = {"receipts": [], "meeting": None, "snack": None, "notes": ""}
    card_ai.remember(str(folder), files, old)
    path = card_ai.cache_path()
    data = json.loads(path.read_text(encoding="utf-8"))
    for entry in data["items"].values():
        entry["pv"] = 2                                            # PDF 의 뒤쪽 그림까지 보라고 하기 전의 판
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert card_ai.lookup(str(folder), files)["stale"] is True
    job = card.load_job(str(claim), read_text=reader(""), ai_lookup=card_ai.lookup)
    assert job.items[0].ai_read is False and card_ai.pending(job) == [job.items[0]]
    # 폴더 이름에 금액이 있으면(사람이 적은 것) 옛 판이어도 다시 읽지 않는다
    named = folder.rename(folder.with_name(ITEM + "_122,000원"))
    card_ai.remember(str(named), card._files_under(str(named)), old)
    data = json.loads(path.read_text(encoding="utf-8"))
    for entry in data["items"].values():
        entry["pv"] = 2
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    again = card.load_job(str(claim), read_text=reader(""), ai_lookup=card_ai.lookup)
    assert again.items[0].amount == 122000 and again.items[0].ai_read is True and card_ai.pending(again) == []
    # 영수증 금액을 읽어 둔 옛 판은 그대로 쓴다
    card_ai.remember(str(named), card._files_under(str(named)), {"receipts": [{"file": MINUTES, "amount": 122000}], "meeting": None})
    assert "stale" not in card_ai.lookup(str(named), card._files_under(str(named)))


def test_the_prompt_points_at_every_page_and_the_picture_pages(tmp_path):
    folder = tmp_path / "f"
    text = card_ai.build_prompt(str(folder), [str(folder / MINUTES), str(folder / NOTICE)], "/tmp/x.json", {str(folder / MINUTES): [2, 3]})
    # 파일은 절대 경로로 — AI 는 임시 폴더에서 돈다(2026-12-16)
    assert f"- {folder / MINUTES} (그림이 든 쪽: 2, 3)" in text and f"- {folder / NOTICE}\n" in text
    assert "모든 쪽을 보세요" in text and "회의록 · 결과보고 · 공문 PDF 의 뒤쪽" in text
    assert "* 로 가려져 있으면 빈 문자열" in text
    assert card_ai.clean({"receipts": [{"amount": "122,000", "cardLast4": "****"}]})["receipts"][0]["cardLast4"] == ""


def _pdf(path, specs):
    """쪽마다 그림 — None(그림 없음) · ('img', 가로, 세로) · ('form', 가로, 세로)(Form 안의 그림). 한글 · 워드가 PDF 로 저장한 꼴을 흉내 낸다."""
    from pypdf import PdfWriter
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, StreamObject
    writer = PdfWriter()

    def image(width, height):
        img = StreamObject()
        img.set_data(zlib.compress(b"\xff" * (width * height)))
        img.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
                    NameObject("/Width"): NumberObject(width), NameObject("/Height"): NumberObject(height),
                    NameObject("/ColorSpace"): NameObject("/DeviceGray"), NameObject("/BitsPerComponent"): NumberObject(8)})
        return writer._add_object(img)

    for spec in specs:
        page = writer.add_blank_page(595, 842)
        if spec is None:
            continue
        kind, width, height = spec
        ref = image(width, height)
        if kind == "form":
            form = StreamObject()
            form.set_data(b"q 100 0 0 100 0 0 cm /Im0 Do Q")
            form.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Form"),
                         NameObject("/BBox"): ArrayObject([FloatObject(0), FloatObject(0), FloatObject(100), FloatObject(100)]),
                         NameObject("/Resources"): DictionaryObject({NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): ref})})})
            ref = writer._add_object(form)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject({NameObject("/X1"): ref})})
    with open(path, "wb") as f:
        writer.write(f)
    return str(path)


def test_picture_pages_are_found_in_a_real_pdf_and_small_logos_are_not(tmp_path):
    path = _pdf(tmp_path / "회의록.pdf", [None, ("img", 600, 1300), ("img", 400, 80), ("form", 700, 900)])
    assert card.pdf_pictures(path) == [2, 4]                   # 로고처럼 작은 그림(3쪽)은 빼고, Form 안의 그림(4쪽)은 찾는다
    assert card.pdf_pages(path) == ["", "", "", ""]
    broken = tmp_path / "깨짐.pdf"
    broken.write_bytes(b"%PDF-1.4 fake")
    assert card.pdf_pictures(str(broken)) == [] and card.pdf_pages(str(broken)) == []
    assert card.pdf_pictures(str(tmp_path / "사진.jpg")) == []


def test_picture_pages_of_a_real_pdf_reach_the_item_and_the_prompt(tmp_path):
    claim = tmp_path / "26-11(11.09. ~ 12.08.)" / CLAIM
    folder = claim / ITEM
    folder.mkdir(parents=True)
    minutes = _pdf(folder / MINUTES, [None, ("img", 600, 1300)])
    (folder / NOTICE).write_bytes(b"%PDF-1.4 fake")
    job = card.load_job(str(claim), read_text=lambda p, pages=3: MINUTES_TEXT if p == minutes else NOTICE_TEXT)
    item = job.items[0]
    assert item.picture_pages == [f"{MINUTES} 2쪽"] and card_ai.needs(item) == ["금액"]
    assert card_ai.picture_hints(item.files) == {minutes: [2]}


def test_a_role_word_in_the_attendee_table_is_not_a_name():
    """'외부 참여인력 이영희' 를 이름 '참여인력' · 소속 '이영희' 로 읽어 외부참석자가 됐다(2026-12-14 실제)."""
    people = minutes_pdf.parse(MINUTES_TEXT).people
    assert ("", "이영희", "") in people and not any(name == "참여인력" for _org, name, _no in people)
    for row in ("참여인력 이영희", "멘토 참여인력 이영희", "이영희 참여인력", "지도교수 이영희 참여인력"):
        got = minutes_pdf.parse(MINUTES_TEXT.replace("외부 참여인력 이영희", row)).people
        assert ("", "이영희", "") in got, row
    assert orgs.is_internal_org("참여인력") and orgs.is_internal_org("내부참석자") and not orgs.is_internal_org("외부참석자")
