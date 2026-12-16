"""회의록이 따로 없는 회의비(특강 · 행사 계획(안) · 결과보고 · 서명부) · (97) 학회참가 결제 건 읽기(claims/card.py · minutes_pdf).

담당자 2026-12-14:
- "회의록이 따로 있지 않은 회의비가 있습니다. 그런 경우는 특강이나 행사에 회의비가 포함된 경우라서 특강이나 행사 계획안, 결과보고를 첨부할 겁니다.
  그러면 해당 문서에 있는 정보로 회의록등록을 해주면 됩니다. 보통 참석자 정보는 결과보고에 서명부로 첨부합니다."
- "(97) 학회참가 … 등록된 행사(학회)가 있는지 검색 … 없으면 등록 … 참여자 정보는 참여인력만 넣을 수 있습니다."
실명 · 실제 학회는 없다. PDF 글자는 read_text 를 바꿔 끼워 흉내 낸다.
"""
from __future__ import annotations

import datetime as dt

from claim_downloader.claims import card, card_erp, minutes_pdf
from claim_downloader.claims import participants as part_mod

D = dt.date
CLAIM_03 = "03_[교육연구프로그램개발운영비] 카드 결제 건(26.10.09.~26.11.08.)"

RESULT = """2026 데이터보안 전문가 초청 특강 결과 보고
1. 일 시 : 2026. 11. 5.(목) 14:00 ~ 16:00
2. 장 소 : 공학관 101호
3. 참석 대상 : 재학생 및 참여교수 30명
4. 주요 내용
 ○ 데이터보안 최신 동향과 개인정보 비식별 기술을 소개하였다.
 ○ 질의응답을 통해 학생들의 진로 상담을 진행하였다.
5. 예산 집행 내역
 다과비 150,000원
붙임 참석자 서명부 1부. 끝.
참석자 서명부
연번 소속 성명 서명
1 컴퓨터공학과 가나다
2 데이터사이언스학과 라마바
3 정보보안학과 사아자
"""

PLAN = """데이터보안 전문가 초청 특강 운영 계획(안)
□ 목 적: 최신 데이터보안 동향 공유
□ 일 시: 2026. 11. 4.(수) 오후 2시 ~ 4시
□ 장 소: 본관 대회의실
□ 내 용: 개인정보 비식별 기술 특강 및 질의응답을 진행한다.
□ 소요예산: 강사료 및 다과비
"""

RECEIPT = """카드매출전표
가맹점명 가나다카페
거래일시 2026-11-05 13:31:02
승인번호 30012345
합계 150,000원"""


def touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 fake")
    return path


def reader(texts: dict):
    def read(path, pages=3):
        return texts.get(path.replace("\\", "/").rsplit("/", 1)[-1], "")
    return read


def test_event_fields_of_a_result_report_and_a_plan():
    got = minutes_pdf.parse(RESULT, kind="event")
    assert (got.used, got.start, got.end, got.place) == (D(2026, 11, 5), "14:00", "16:00", "공학관 101호")
    assert got.agenda == "2026 데이터보안 전문가 초청 특강"              # 행사명 칸이 없으면 문서 제목에서 '결과 보고' 를 뗀 것
    assert "비식별" in " ".join(got.content) and "다과비" not in " ".join(got.content)   # '예산 집행 내역' 에서 끝
    assert [p[1] for p in got.people] == ["가나다", "라마바", "사아자"]              # 서명부 표
    assert got.people[0][0] == "컴퓨터공학과"
    plan = minutes_pdf.parse(PLAN, kind="event")
    assert (plan.start, plan.end, plan.place) == ("14:00", "16:00", "본관 대회의실")
    assert plan.content == ["개인정보 비식별 기술 특강 및 질의응답을 진행한다."]      # 칸 뒤 쌍점은 떼고 '소요예산' 에서 끝
    # 회의록 PDF 로 읽는 길(kind 'minutes')은 행사명 · 서명부를 보지 않는다(전과 같다)
    assert minutes_pdf.parse(RESULT).people == []


def test_signers_reads_only_a_table_not_body_words():
    assert [p[1] for p in minutes_pdf.signers("참석자 서명부\n연번 소속 성명 서명\n1 컴퓨터공학과 가나다\n2 정보보안학과 라마바\n")] == ["가나다", "라마바"]
    assert minutes_pdf.signers("다음과 같이 특강을 운영하였다. 참석자 다수가 만족하였다.") == []


def test_meeting_without_minutes_is_filled_from_result_report_and_plan(tmp_path):
    item_dir = tmp_path / "26-10(10.09. ~ 11.08.)" / CLAIM_03 / "261105_(17)_데이터보안 특강 다과"
    touch(item_dir / "1105 영수증.pdf")
    touch(item_dir / "데이터보안 특강 운영 계획(안).pdf")
    touch(item_dir / "데이터보안 특강 결과보고.pdf")
    texts = {"1105 영수증.pdf": RECEIPT, "데이터보안 특강 운영 계획(안).pdf": PLAN, "데이터보안 특강 결과보고.pdf": RESULT}
    job = card.load_job(str(item_dir.parent), read_text=reader(texts))
    item = job.items[0]
    assert item.req_div == "17" and item.amount == 150000
    m = item.meeting
    assert m is not None and not item.minutes
    assert (m.start, m.end, m.place) == ("14:00", "16:00", "공학관 101호")            # 결과보고(실제로 한 것)가 계획보다 먼저
    assert m.agenda == "2026 데이터보안 전문가 초청 특강"
    assert [name for _org, name in m.attendees] == ["가나다", "라마바", "사아자"]
    assert m.sources["place"] == "event" and card.SOURCE_TEXT["event"].startswith("특강")
    assert [p.rsplit("/", 1)[-1] for p in item.event_docs] == ["데이터보안 특강 결과보고.pdf"]
    assert not any("회의록이 없음" in n for n in item.notes)
    assert not any("계획(안)에서" in n for n in item.notes)
    assert any("특강 · 행사 문서 글자로 읽음" in line for line in item.read_log)
    # 미리 보기 — 회의록등록 칸의 출처가 특강 · 행사 문서, 참석자 셋
    plan = card_erp.plan_item(item, 0, [])
    place = next(e for e in plan.entries if e.label == "장소")
    assert place.value == "공학관 101호" and place.source.startswith("특강")
    assert any(e.label == "내부참석자" and e.value.startswith("3명") for e in plan.entries)


def test_plan_only_is_used_but_asks_to_check(tmp_path):
    item_dir = tmp_path / CLAIM_03 / "261104_(17)_특강 다과"
    touch(item_dir / "특강 계획.pdf")
    job = card.load_job(str(tmp_path / CLAIM_03), read_text=reader({"특강 계획.pdf": PLAN}))
    item = job.items[0]
    assert item.meeting.place == "본관 대회의실"
    assert any("계획(안)에서" in n for n in item.notes)


def test_real_minutes_comes_before_event_documents(tmp_path):
    """회의록이 있으면 그것 — 행사 문서는 보지 않는다(전과 같다)."""
    item_dir = tmp_path / CLAIM_03 / "261105_(17)_운영회의"
    touch(item_dir / "결과보고.pdf")
    touch(item_dir / "회의록.pdf")
    minutes = "회의록\n회의일시 2026-11-05 10:00~11:00\n회의장소 사업단 회의실\n안건 운영 점검\n회의내용\n사업 운영 현황을 점검하고 다음 일정을 정하였다.\n"
    job = card.load_job(str(tmp_path / CLAIM_03), read_text=reader({"결과보고.pdf": RESULT, "회의록.pdf": minutes}))
    item = job.items[0]
    assert item.meeting.place == "사업단 회의실" and not item.event_docs


def test_no_event_documents_says_what_to_add(tmp_path):
    item_dir = tmp_path / CLAIM_03 / "261105_(17)_다과_150,000원"
    touch(item_dir / "1105 영수증.pdf")
    job = card.load_job(str(tmp_path / CLAIM_03), read_text=reader({"1105 영수증.pdf": RECEIPT}))
    assert any("회의록이 없음" in n and "결과보고" in n for n in job.items[0].notes)


# ── (97) 학회참가 ─────────────────────────────────────────────────────────
NOTICE = """2026 한국컴퓨터종합학술대회 참가 지원 계획
1. 학회명 : 2026 한국컴퓨터종합학술대회(KCC 2026)
2. 기 간 : 2026. 10. 21.(수) ~ 10. 23.(금)
3. 장 소 : 제주 국제컨벤션센터
4. 참가자 : 가나다 교수, 라마바(대학원생), 외부인
"""


def test_date_range_shapes():
    assert card.date_range("2026. 10. 21.(수) ~ 10. 23.(금)") == (D(2026, 10, 21), D(2026, 10, 23))
    assert card.date_range("2026.10.21 ~ 2026.10.23") == (D(2026, 10, 21), D(2026, 10, 23))
    assert card.date_range("2026년 10월 21일 ~ 23일") == (D(2026, 10, 21), D(2026, 10, 23))
    assert card.date_range("2026. 11. 5.(목) 14:00 ~ 16:00") == (D(2026, 11, 5), D(2026, 11, 5))
    assert card.date_range("일정 미정") == (None, None)
    assert card.conference_name("ACK 2026 등록비") == "ACK 2026"
    assert card.conference_name("KCC 2026 학회 참가비") == "KCC 2026"


def test_conference_payment_reads_name_period_place_and_only_participants(tmp_path):
    item_dir = tmp_path / CLAIM_03 / "1021_(97)_KCC 2026 등록비"
    touch(item_dir / "학회 참가 지원 공문.pdf")
    touch(item_dir / "1021 영수증.pdf")
    touch(item_dir / "라마바_참가확인서.pdf")
    texts = {"학회 참가 지원 공문.pdf": NOTICE, "1021 영수증.pdf": RECEIPT.replace("2026-11-05", "2026-10-21")}
    job = card.load_job(str(tmp_path / CLAIM_03), read_text=reader(texts))
    item = job.items[0]
    assert item.req_div == "97"
    conf = item.conference
    assert conf.name == "2026 한국컴퓨터종합학술대회(KCC 2026)"
    assert (conf.start, conf.end) == (D(2026, 10, 21), D(2026, 10, 23)) and conf.period == "2026-10-21 ~ 2026-10-23"
    assert conf.place == "제주 국제컨벤션센터"
    members = [part_mod.Member(name="가나다", emp_no="100001"), part_mod.Member(name="라마바", emp_no="202400001"),
               part_mod.Member(name="차카타", emp_no="100002")]
    people, how = card_erp.conference_people(item, members)
    assert [m.name for m in people] == ["가나다", "라마바"]          # 참여인력 명단에 있는 사람만 — '외부인' · 문서에 없는 차카타는 아님
    assert how
    plan = card_erp.plan_item(item, 0, members)
    labels = {e.label: e for e in plan.entries}
    assert labels["학회명"].value.startswith("2026 한국컴퓨터종합학술대회")
    assert labels["기간"].value == "2026-10-21 ~ 2026-10-23"
    assert labels["참여자(참여인력)"].value.startswith("2명")
    assert "앱이 작성" in labels["증빙"].source and not labels["증빙"].check       # 학회 · 기간 · 장소를 다 읽었으면 앱이 증빙 창을 작성(2026-12-16)
    # 참여인력 명단이 없으면 참여자를 정할 수 없다고 알린다(넣을 때 사람이)
    none = card_erp.plan_item(item, 0, [])
    assert "명단" in {e.label: e for e in none.entries}["참여자(참여인력)"].check


def test_conference_name_from_folder_when_documents_say_nothing(tmp_path):
    item_dir = tmp_path / CLAIM_03 / "1021_(97)_ACK 2026 등록비"
    touch(item_dir / "1021 영수증.pdf")
    job = card.load_job(str(tmp_path / CLAIM_03), read_text=reader({"1021 영수증.pdf": RECEIPT}))
    conf = job.items[0].conference
    assert conf.name == "ACK 2026" and conf.name_from == "폴더 건명" and conf.start is None


def test_name_match_needs_word_edges():
    assert card_erp.name_in("가나다 교수 참석", "가나다")
    assert card_erp.name_in("가나다_참가확인서.pdf", "가나다")
    assert card_erp.name_in("가나다교수 참석", "가나다")
    assert not card_erp.name_in("가나다라 참석", "가나다")
    assert not card_erp.name_in("나가나다 참석", "가나다")


def test_unnamed_notice_titled_plan_is_not_read_as_meeting_and_minutes_picture_wins(tmp_path):
    """이름에 아무 말이 없는 '… 회의비 지원 계획' 공문은 회의 일시 · 장소로 읽지 않는다. 이름에 '회의록' 이 든 사진이 있으면 그것이 회의록(AI 가 읽음)."""
    item_dir = tmp_path / CLAIM_03 / "261012_(17)_팀 회의"
    touch(item_dir / "WE-Meet 회의비 1차 지원.pdf")
    notice = "2026학년도 2학기 WE-Meet 회의비 지원 계획\n1. 일 시 : 2026. 10. 7. ~ 10. 27.\n2. 장 소 : 자율\n"
    job = card.load_job(str(tmp_path / CLAIM_03), read_text=reader({"WE-Meet 회의비 1차 지원.pdf": notice}))
    assert job.items[0].meeting is None and not job.items[0].event_docs
    touch(item_dir / "결과보고.pdf")
    (item_dir / "팀 회의록.jpg").write_bytes(b"\xff\xd8 fake")
    job = card.load_job(str(tmp_path / CLAIM_03), read_text=reader({"WE-Meet 회의비 1차 지원.pdf": notice, "결과보고.pdf": RESULT}))
    assert job.items[0].meeting is None and not job.items[0].event_docs


def test_value_on_the_next_line_with_a_dash():
    got = minutes_pdf.parse("특강 결과 보고\n1. 장소\n - 공학관 101호\n2. 일시\n - 2026. 11. 5. 14:00~16:00\n", kind="event")
    assert got.place == "공학관 101호" and got.start == "14:00"


def test_conference_label_beats_the_notice_title(tmp_path):
    item_dir = tmp_path / CLAIM_03 / "1021_(97)_KCC 등록비"
    touch(item_dir / "공문.pdf")
    text = "제목 2026 KCC 참가 지원\n가. 학술대회명: 2026 한국컴퓨터종합학술대회\n나. 기간: 2026. 10. 21. ~ 10. 23.\n"
    conf = card.load_job(str(tmp_path / CLAIM_03), read_text=reader({"공문.pdf": text})).items[0].conference
    assert conf.name == "2026 한국컴퓨터종합학술대회" and conf.end == D(2026, 10, 23)


def test_old_ai_result_without_meeting_is_read_again_only_for_meeting_folders(tmp_path):
    from claim_downloader.claims import card_ai
    for name, again in (("261105_(17)_특강 다과", True), ("261105_(90)_택배", False)):
        folder = tmp_path / name
        touch(folder / "영수증.jpg")
        files = [str(folder / "영수증.jpg")]
        card_ai.remember(str(folder), files, {"receipts": [{"amount": 15000}], "meeting": None})
        items = card_ai._load()
        items[card_ai.folder_key(str(folder))].pop("pv")             # 프롬프트 1판의 결과
        card_ai.cache_path().write_text(__import__("json").dumps({"v": 1, "items": items}, ensure_ascii=False), encoding="utf-8")
        assert (card_ai.lookup(str(folder), files) is None) == again
        card_ai.remember(str(folder), files, {"receipts": [], "meeting": None})
        assert card_ai.lookup(str(folder), files) is not None        # 새 판 결과는 그대로
