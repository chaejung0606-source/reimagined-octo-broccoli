"""출장증빙 — 출장신청서 검토 · 출장자 정리 · 출장자별 증빙 확인 · 네이버 지도 최단거리(담당자 2026-11-10, CLAUDE.md 28절).

신청서 · 증빙 · 지도는 가짜를 코드로 만든다(실명 · 실제 영수증은 저장소에 두지 않는다 — 10절). 네이버 지도는 실제 Chromium 에서
map.naver.com 요청을 가로채 모의 화면 · 모의 검색 결과로 답한다(이 환경은 네이버에 닿지 않는다).
"""
from __future__ import annotations

import json
import zipfile
from datetime import date
from pathlib import Path

import pytest

from claim_downloader.travel import application, model, navermap
from claim_downloader.travel.model import Evidence, Trip

LABELED = """국내 출장 신청서
출장자 연구원 홍길동, 연구원 김철수
출 장 기 간 2026. 11. 10.(화) 09:00 ~ 2026. 11. 12.(목) 18:00
출장지 원주
출장목적 공동 교육과정 운영 협의
결재 기안자 이몽룡 단장 성춘향
"""

TABLE = """출장 계획서
소속 직급 성명
데이터보안활용혁신융합대학사업단 연구원 홍길동
데이터보안활용혁신융합대학사업단 학생 김철수
일시 2026-11-10 ~ 11-12
목적지 연세대학교 원주캠퍼스
기안 연구원 이몽룡
"""


# ── 출장신청서 읽기 ───────────────────────────────────────────────────
def test_reads_labeled_application_and_skips_approvers():
    app = application.parse_text(LABELED)
    assert app.travelers == ["홍길동", "김철수"]                 # 결재 줄의 이몽룡 · 성춘향은 출장자가 아니다
    assert (app.start, app.end) == (date(2026, 11, 10), date(2026, 11, 12))
    assert app.places == ["원주"] and app.purpose == "공동 교육과정 운영 협의"
    assert app.found[:3] == ["출장자", "출장기간", "출장지"] and not app.notes
    assert "지역 이름뿐" in application.vague_place("원주")     # 시 이름뿐 — 길찾기에 쓸 곳이 아니다


def test_reads_table_shaped_application():
    app = application.parse_text(TABLE)
    assert app.travelers == ["홍길동", "김철수"]
    assert (app.start, app.end) == (date(2026, 11, 10), date(2026, 11, 12))     # 끝 날에 해가 없는 꼴
    assert app.places == ["연세대학교 원주캠퍼스"] and application.vague_place(app.places[0]) == ""


def test_application_notes_what_it_could_not_read():
    app = application.parse_text("출장자 홍길동 외 2명\n출장지 관외\n")
    assert app.travelers == ["홍길동"] and app.expected == 3
    assert any("3명으로 적혀" in n for n in app.notes) and any("출장기간을 찾지" in n for n in app.notes)
    assert "여러 곳을 묶은" in application.vague_place("관외")
    assert application.vague_place("") and application.vague_place("강원도 원주시")
    assert application.vague_place("삼척 쏠비치") == "" and application.vague_place("서울 일원")
    assert application.parse_period("2026.11.30 ~ 12.2") == (date(2026, 11, 30), date(2026, 12, 2))
    assert application.parse_period("2026년 12월 30일 ~ 1월 2일") == (date(2026, 12, 30), date(2027, 1, 2))


def test_find_and_read_files(tmp_path):
    (tmp_path / "증빙").mkdir()
    for name in ("국내 출장신청서(1110).txt", "국내 출장신청서(1110).hwp", "홍길동 출장증빙_26.11.10.pdf", "홍길동_체류증빙.png"):
        (tmp_path / name).write_text(LABELED, encoding="utf-8")
    found = application.find(tmp_path)
    assert [p.name for p in found] == ["국내 출장신청서(1110).txt", "국내 출장신청서(1110).hwp"]    # 읽을 수 있는 것 먼저 · 출장증빙은 뺌
    assert "읽지 못합니다" in application.read(found[1]).notes[0]
    merged = application.merge([application.read(p) for p in found])
    assert merged.travelers == ["홍길동", "김철수"] and merged.destination == "원주"
    assert "출장자 2명" in application.log_line(merged, found) and "홍길동" not in application.log_line(merged, found)


def test_reads_hwpx(tmp_path):
    path = tmp_path / "출장신청서.hwpx"
    body = "".join(f"<hp:p><hp:run><hp:t>{line}</hp:t></hp:run></hp:p>" for line in LABELED.splitlines())
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/hwp+zip")
        zf.writestr("Contents/section0.xml", f'<hs:sec xmlns:hp="x" xmlns:hs="y">{body}</hs:sec>')
    app = application.read(path)
    assert app.travelers == ["홍길동", "김철수"] and app.start == date(2026, 11, 10)


# 출장이 둘 적힌 신청서 — 양식이 출장마다 되풀이되는 꼴(담당자 2026-11-10 "출장신청서에 출장이 1건 이상이 있을 수 있는데")
TWO_FORMS = """국내 출장 신청서
출장자 연구원 홍길동
출장기간 2026. 11. 3.(화) ~ 2026. 11. 4.(수)
출장지 삼척 쏠비치
출장목적 워크숍
국내 출장 신청서
출장자 연구원 홍길동, 연구원 김철수
출장기간 2026. 11. 10.(화) ~ 2026. 11. 12.(목)
출장지 연세대학교 원주캠퍼스
출장목적 공동 교육과정 협의
결재 기안자 이몽룡
"""

# 표에 출장이 줄마다 적힌 꼴
TWO_ROWS = """출장 계획서
출장자 연구원 홍길동
연번 출장기간 출장지 목적
1 2026.11.03 ~ 11.04 삼척 쏠비치
2 2026.11.10 ~ 11.12 연세대학교 원주캠퍼스
기안 연구원 이몽룡
"""


@pytest.mark.parametrize("text", [
    # 공문식 — 가. 나. 다. 번호(2026-11-10 실제 신청서에서 기간 · 출장지를 못 읽음)
    "국내 출장 신청서\n가. 출 장 자: 연구원 홍길동\n나. 출장기간: 2026. 11. 10.(화) ~ 11. 12.(목) [3일간]\n다. 출 장 지: 연세대학교 원주캠퍼스\n라. 출장목적: 협의",
    # 칸 이름이 먼저 다 나오고 값이 아래에 차례로(표를 PDF 로 저장하면 이렇게 읽히기도 한다)
    "출장신청서\n출장자\n출장기간\n출장지\n출장목적\n연구원 홍길동\n2026. 11. 10. ~ 2026. 11. 12.\n연세대학교 원주캠퍼스\n협의",
    # 한 줄 머리 + 값 줄 · 해 없는 기간(신청일의 해로)
    "출장신청서 신청일 2026. 11. 3.\n출장자 연구원 홍길동\n출장기간 출장지\n11. 10.(화) ~ 11. 12.(목)\n출장지 연세대학교 원주캠퍼스",
    # 숫자를 한 글자씩 띄운 PDF · 날짜가 두 줄에 · '부터'
    "출 장 기 간\n2 0 2 6 . 1 1 . 1 0 . 09:00 부터\n2 0 2 6 . 1 1 . 1 2 . 18:00 까지\n출 장 지 연세대학교 원주캠퍼스\n출장자 연구원 홍길동",
])
def test_application_reads_period_and_place_in_other_layouts(text):
    app = application.parse_text(text)
    assert (app.start, app.end) == (date(2026, 11, 10), date(2026, 11, 12)), application.shape(text)
    assert app.places == ["연세대학교 원주캠퍼스"]
    assert app.travelers == ["홍길동"]


# 실제 신청서(2026-11-10 담당자가 보낸 PDF — 한글에서 PDF 로 저장한 내부결재 공문)를 pypdf 로 읽은 줄 차례를 그대로 본뜬 것. 이름 · 곳 · 메일은 바꿨다.
GONGMUN = """『실사구시(實事求是)』
가나대학교
HRHFB261020UF0000000642231001101
수신 내부결재
결
재
비전임산
학협력중
점교수
데이터보안·
활용혁신융
합대학사업
부단장
(경유)
 2026.10.20.
부서명 데이터보안 ·활용혁신융합대학사업단
국내 출장신청서
  끝.
협조자
시행 데이터보안 ·활용혁신융합대학사업단-3699 ( ) 접수 ( )
우 24341 강원특별자치도 춘천시 효자동 가나대학길 1 (효자동) / www.example.ac.kr
전화번호 팩스번호 / someone@example.com / 공개
하나 된 가나대, 청렴으로 여는 고등교육의 미래
다음과 같이 출장을 명함
소속 직급 성명 출장내용 출장기간 출장지
여비지급
대상여부
데이터보안·활
용혁신융합대학
사업단
비전임산학협력
중점교수 홍길동
비교과 교육과정 운
영을 위한 합성데이
터 제공 협의
2026.10.20. (화) 09:00 가나다라정보
활용지원센터
(원주)
예~
2026.10.20. (화) 18:00
출장목적 업무회의
이동사항 및
출장비고
출장추가비고
회계구분 지급기관
연구비
지급
공용차량
이용
"""


def test_reads_real_gongmun_table_layout():
    """담당자 2026-11-10 "여기 PDF파일을 읽으면 되는데 뭐가 문제인가요" — 표 칸이 칸마다 줄을 바꿔 나와, 출장지가 기간 줄들 사이에 끼고
    '예'(여비지급 대상여부)가 '~' 에 붙어 나온다. 시작 · 끝 날짜가 네 줄 떨어져 있다."""
    app = application.parse_text(GONGMUN)
    assert app.travelers == ["홍길동"]
    assert (app.start, app.end) == (date(2026, 10, 20), date(2026, 10, 20))
    assert app.places == ["가나다라정보활용지원센터 (원주)"] and application.vague_place(app.places[0]) == ""
    assert app.purpose == "업무회의" and not app.notes


def test_naver_search_queries_drop_parentheses():
    assert navermap.search_queries("가나다라정보활용지원센터 (원주)") == [
        "가나다라정보활용지원센터 (원주)", "가나다라정보활용지원센터", "원주 가나다라정보활용지원센터"]
    assert navermap.search_queries("연세대학교 원주캠퍼스") == ["연세대학교 원주캠퍼스"]


def test_shape_hides_names_and_places_but_keeps_labels_and_dates():
    lines = application.shape("가. 출 장 자: 연구원 홍길동\n나. 출장기간: 2026. 11. 10.(화) ~ 11. 12.(목)\n다. 출장지: 연세대학교 원주캠퍼스\n"
                              "연락처 01012345678")
    text = "\n".join(lines)
    assert "홍길동" not in text and "연세대학교" not in text and "01012345678" not in text
    assert "출장기간" in text and "2026. 11. 10.(화) ~ 11. 12.(목)" in text and "연구원" in text and "□□□" in text


def test_application_with_several_trips_picks_by_folder_date():
    """담당자 2026-11-10 "그럴땐 저장폴더명에 있는 날짜를 기준으로 출장증빙 생성"."""
    app = application.parse_text(TWO_FORMS)
    assert [t.label() for t in app.trips] == ["2026-11-03 ~ 11-04 · 삼척 쏠비치", "2026-11-10 ~ 11-12 · 연세대학교 원주캠퍼스"]
    assert app.trips[1].travelers == ["홍길동", "김철수"] and app.everyone == ["홍길동", "김철수"]
    chosen = application.select(app, Path("출장비 지급(26.11.10. 원주)"))
    assert chosen.chosen == 1 and (chosen.start, chosen.end) == (date(2026, 11, 10), date(2026, 11, 12))
    assert chosen.places == ["연세대학교 원주캠퍼스"] and chosen.travelers == ["홍길동", "김철수"] and chosen.purpose == "공동 교육과정 협의"
    assert "폴더 이름" in chosen.notes[0] and "2026-11-10" in chosen.notes[0]
    again = application.select(application.parse_text(TWO_FORMS), Path("26.11.04 삼척"))     # 기간 안의 날짜
    assert again.chosen == 0 and again.travelers == ["홍길동"]
    rows = application.parse_text(TWO_ROWS)
    assert [(t.start, t.places) for t in rows.trips] == [(date(2026, 11, 3), ["삼척 쏠비치"]), (date(2026, 11, 10), ["연세대학교 원주캠퍼스"])]
    assert application.select(rows, Path("2026-11-10 원주")).destination == "연세대학교 원주캠퍼스"
    blank = application.select(application.parse_text(TWO_FORMS), Path("원주 출장"))
    assert blank.chosen == 0 and "폴더 이름에 날짜가 없어" in blank.notes[0]
    far = application.select(application.parse_text(TWO_FORMS), Path("출장비(26.11.09.)"))
    assert far.chosen == 1 and "가장 가까운" in far.notes[0]
    single = application.select(application.parse_text(LABELED), Path("26.12.01"))       # 하나면 그대로
    assert single.start == date(2026, 11, 10) and len(single.trips) == 1
    assert "신청서의 출장 2건 중 2번째" in application.log_line(chosen, [Path("a.pdf")])


def test_folder_date_forms():
    assert application.folder_date("출장비 지급(26.05.28. 삼척)", 2026) == date(2026, 5, 28)
    assert application.folder_date("26.08.26-30. 학회", 2026) == date(2026, 8, 26)
    assert application.folder_date("2026-11-10 원주", 2025) == date(2026, 11, 10)
    assert application.folder_date("1110 원주", 2026) == date(2026, 11, 10)
    assert application.folder_date("11월 10일 원주", 2026) == date(2026, 11, 10)
    assert application.folder_date("원주 출장", 2026) is None


def test_merge_files_for_different_trips_keeps_both():
    """출장마다 신청서 파일이 따로여도 출장을 모두 모아 둔다 — 고르기는 폴더 날짜로."""
    first = application.parse_text(TWO_FORMS.split("국내 출장 신청서\n출장자 연구원 홍길동, ")[0])
    second = application.parse_text(LABELED)
    merged = application.merge([first, second])
    assert len(merged.trips) == 2 and merged.chosen == 0 and merged.start == date(2026, 11, 3)
    assert application.select(merged, Path("26.11.11")).places == ["원주"]
    same = application.merge([application.parse_text(LABELED), application.parse_text(LABELED.replace("홍길동, 연구원 김철수", "이순신"))])
    assert len(same.trips) == 1 and same.travelers == ["홍길동", "김철수", "이순신"]


# ── 출장자 · 증빙 ─────────────────────────────────────────────────────
def test_person_from_file_name_convention():
    """담당자 2026-11-10 — 파일명은 이름_체류증빙 · 이름_하이패스 증빙 · 이름_숙박비 증빙 · 이름_대중교통 증빙."""
    names = ["홍길동", "김철수"]
    assert model.person_hint(Path("홍길동_체류증빙 1110.jpg")) == "홍길동"
    assert model.person_hint(Path("체류/0528.png")) == ""
    assert model.person_of(Path("김철수_하이패스 증빙.pdf"), names) == "김철수"
    assert model.person_of(Path("증빙/홍길동/0528.png"), names) == "홍길동"
    assert model.person_of(Path("0528.png"), names) == "" and model.person_of(Path("0528.png"), ["홍길동"]) == "홍길동"
    assert model.names_in_files([Path("홍길동_체류증빙.png"), Path("김철수_숙박비 증빙.pdf"), Path("영수증.png")]) == ["홍길동", "김철수"]
    assert model.kind_of("홍길동_숙박비 증빙") == model.LODGING and model.kind_of("홍길동_대중교통 증빙") == model.PUBLIC
    assert model.split_names("홍길동, 김철수 · 이영희") == ["홍길동", "김철수", "이영희"]


def ev(name, day=None, amount=None, person="", nights=1):
    return Evidence(Path(name), day, amount, nights=nights, person=person)


def test_split_by_traveler_and_review():
    d = lambda n: date(2026, 11, n)  # noqa: E731
    trip = Trip(name="홍길동, 김철수", start=d(10), end=d(12), destination="원주",
                stay=[ev("a.png", d(10), person="홍길동"), ev("b.png", d(12), person="홍길동"), ev("c.png", d(10), person="김철수"),
                      ev("d.png", d(15), person="김철수")],
                tolls=[ev("h.png", d(10), 3100, person="홍길동")],
                lodging=[ev("l.png", d(10), 150000, person=model.SHARED, nights=3)],
                legs=[76], route_maps=[Path("map.png")], fuel="휘발유")
    names = ["홍길동", "김철수"]
    hong, kim = (model.for_traveler(trip, n, names) for n in names)
    assert [e.path.name for e in hong.stay] == ["a.png", "b.png"] and len(hong.tolls) == 1 and hong.lodging and hong.fuel == "휘발유"
    assert not kim.tolls and kim.route_maps == [] and kim.legs == [] and kim.fuel == "" and kim.lodging    # 공통 숙박은 둘 다
    review = model.review(hong)
    assert any("체류 증빙이 없는 날: 11월 11일(수)" in r for r in review)
    assert any("숙박 3박" in r for r in review)
    assert not any("자차" in r for r in review)                      # 지도 · km · 연료가 있다
    kim_review = model.review(kim)
    assert any("출장기간 밖의 날짜(11월 15일(일))" in r for r in kim_review) and any("교통비 증빙" in r for r in kim_review)
    trip.stay.append(ev("e.png", d(11)))
    trip.stay.append(ev("f.png", d(11), person="이몽룡"))
    probs = model.traveler_problems(trip, names)
    assert any("e.png: 어느 출장자" in p for p in probs) and any("'이몽룡' 는 출장자 목록에 없습니다" in p for p in probs)
    no_route = model.review(Trip(name="가", start=d(10), end=d(10), stay=[ev("a", d(10))], tolls=[ev("h", d(10), 100)]))
    assert any("최단거리 그림" in r for r in no_route) and any("km" in r for r in no_route) and any("연료" in r for r in no_route)


def test_one_map_for_a_round_trip_and_fuel_in_head():
    """담당자 2026-11-10 — 출발지와 목적지가 같으면(왕복) 지도 하나, 경유지가 있을 때만 구간마다. 자차 쪽에 연료도."""
    trip = Trip(name="가", tolls=[ev("h.png", date(2026, 11, 10), 3100)], legs=[76], route_maps=[Path("go.png")], fuel="경유")
    hipass, page = model.car_pages(trip)
    assert hipass.head == ["* 교통비 증빙 (자차-하이패스)", "3,100원"] and page.head == ["* 교통비 증빙 (자차-이동경로)", "연료 경유"]
    route = page.blocks[-1]
    assert route.title == ["2026년 11월 10일 화요일", "출발지→도착지 76km", "도착지→출발지 76km", "총 이동경로 152km"]
    assert [p.name for p in route.images] == ["go.png"] and route.captions == []
    trip.route_stops, trip.legs = ["원주시청", "연세대학교 원주캠퍼스"], [80, 5, 79]
    trip.route_maps = [Path("1.png"), Path("2.png"), Path("3.png")]
    route = model.car_pages(trip)[-1].blocks[-1]
    assert route.title == ["2026년 11월 10일 화요일", "출발지→원주시청 80km", "원주시청→연세대학교 원주캠퍼스 5km", "연세대학교 원주캠퍼스→출발지 79km",
                           "총 이동경로 164km"]
    assert route.captions[0] == "출발지→원주시청 80km" and len(route.images) == 3


def test_scan_finds_go_and_back_maps(tmp_path):
    for name in ("홍길동_하이패스 증빙.png", "지도 가는 길.png", "지도 오는 길.png"):
        (tmp_path / name).write_bytes(b"x")
    scan = model.scan_folder(tmp_path)
    assert [p.name for p in scan.route_maps] == ["지도 가는 길.png", "지도 오는 길.png"]
    assert scan.route_map.name.endswith("가는 길.png") and [p.name for p in scan.files["toll"]] == ["홍길동_하이패스 증빙.png"]


def test_scan_skips_map_pictures_an_old_version_left_in_the_trip_folder(tmp_path):
    """2026-11-11 전 판은 찍을 때마다 출장 폴더에 '네이버지도 최단거리_<이름> 가는 길(오는 길도 같은 거리)_7.png' 를 남겼다(좁은 창이라 경로가 잘린 것도) —
    담당자 "이건 필요없습니다". 지도로도 증빙으로도 쓰지 않는다(새로 찍은 그림은 앱 사용자 폴더에)."""
    for name in ("홍길동_하이패스 증빙.png", "네이버지도 최단거리_홍길동 가는 길(오는 길도 같은 거리).png",
                 "네이버지도 최단거리_홍길동 가는 길(오는 길도 같은 거리)_7.png"):
        (tmp_path / name).write_bytes(b"x")
    scan = model.scan_folder(tmp_path, ["홍길동"])
    assert scan.route_map is None and not any(scan.route_maps)
    assert [p.name for kind in scan.files.values() for p in kind] == ["홍길동_하이패스 증빙.png"] and not scan.unsorted


def test_fuels_setting_round_trip(isolated_home):
    from claim_downloader import settings
    assert model.parse_fuels("홍길동=휘발유\n김철수 = 경유\n잘못된 줄\n=LPG") == {"홍길동": "휘발유", "김철수": "경유"}
    settings.update(travel_fuels=model.format_fuels({"홍길동": "휘발유"}))
    assert model.parse_fuels(settings.load().travel_fuels) == {"홍길동": "휘발유"}


# ── 네이버 지도 ───────────────────────────────────────────────────────
ROUTE_TEXT = """강원대학교 춘천캠퍼스 → 연세대학교 원주캠퍼스
1 추천 1시간 8분 79km 택시비 128,000원
2 큰길우선 1시간 7분 83km 택시비 136,500원 중앙고속도로 75km
3 무료우선 1시간 21분 76km 통행료 무료
4 거리우선 1시간 10분 76km 택시비 124,220원 중앙고속도로 52km 경강로 3km
1시간 10분"""


def test_route_km_reads_the_shortest_route():
    assert model.route_km(ROUTE_TEXT) == 76
    assert model.route_km(ROUTE_TEXT.replace("4 거리우선 1시간 10분 76km", "4 거리우선 1시간 9분 75.4km")) == 75.4
    assert model.route_km("1 추천 52분 61km\n2 큰길우선 58분 66km") == 61          # 거리우선이 없으면 가장 짧은 것
    assert model.route_km("중앙고속도로 52km") is None


def test_directions_url_uses_web_mercator():
    x, y = navermap.mercator(127.7300, 37.8700)
    assert 14_218_000 < x < 14_220_000 and 4_558_000 < y < 4_562_000
    url = navermap.directions_url(navermap.Place("강원대학교", 127.73, 37.87, "11591563"), navermap.Place("원주시청", 127.92, 37.34, ""))
    assert url.startswith("https://map.naver.com/p/directions/1421") and url.endswith("ADDRESS_POI/-/car")
    assert "PLACE_POI" in url and "%EA%B0%95" in url


MOCK_PAGE = """<!doctype html><html><body style="margin:0">
<div id="panel" style="position:absolute;left:0;top:0;width:400px"></div>
<div id="mapArea" style="position:absolute;left:420px;top:0;right:0;bottom:0"><canvas id="map" width="900" height="800"></canvas>
<button id="fitAll" style="position:absolute;right:20px;bottom:40px" onclick="window.fitted=(window.fitted||0)+1"><span>전체</span></button></div>
<script>
// 2026-11-10 담당자 그림 — '거리우선' 을 고르면 지도 위에 같은 머리의 세부 경로 창이 뜬다(지도를 가림)
window.vislog = [];
function showDetail() {
  if (document.getElementById('detail')) return;
  const d = document.createElement('div');
  d.id = 'detail';
  d.style.cssText = 'position:absolute;right:10px;top:10px;width:380px;height:600px;background:#fff';
  d.innerHTML = '<div><h3><span>4</span><span>거리우선</span></h3> 1시간 10분 76km</div><ol><li>출발 강원대</li><li>우회전 26m</li></ol>'
              + '<button onclick="this.parentNode.remove()"><span class="blind">닫기</span></button>';
  document.getElementById('mapArea').appendChild(d);
  new MutationObserver(() => window.vislog.push(d.style.visibility || 'visible')).observe(d, {attributes: true, attributeFilter: ['style']});
}
const routes = location.pathname.includes('/-/car');
document.getElementById('panel').innerHTML = routes ? `
  <ul><li>1 <b>추천</b> 1시간 8분 79km</li><li>2 <b>큰길우선</b> 1시간 7분 83km</li>
  <li><a href="#" onclick="document.body.dataset.picked='1';showDetail();return false;"><span>거리우선</span></a> 1시간 10분 76km</li></ul>` : '<input placeholder="출발지를 입력하세요">';
</script></body></html>"""


@pytest.fixture
def browser_page():
    sync_api = pytest.importorskip("playwright.sync_api")
    pw = None
    try:
        import os
        pw = sync_api.sync_playwright().start()
        path = "/opt/pw-browsers/chromium"
        browser = pw.chromium.launch(executable_path=path if os.path.exists(path) else None)
    except Exception as exc:  # noqa: BLE001 — 브라우저가 없는 곳
        if pw is not None:
            pw.stop()   # 멈추지 않고 건너뛰면 뒤 Playwright 테스트가 'asyncio 루프 안' 오류로 실패한다(CI)
        pytest.skip(str(exc))
    page = browser.new_page(viewport=navermap.VIEWPORT)
    yield page
    browser.close()
    pw.stop()


def _apollo(items: list, ad: dict | None = None) -> dict:
    """네이버 장소 목록 프레임의 Apollo 상태 꼴 — 곳마다 'PlaceSummary:번호', 보이는 차례는 ROOT_QUERY 의 목록(상태 사전의 차례는 뒤섞여 있다).
    맨 위 광고는 따로('AdBusiness')."""
    state: dict = {}
    refs = []
    for item in items:
        key = f"PlaceSummary:{item['id']}"
        state[key] = {"__typename": "PlaceSummary", **item}
        refs.append({"__ref": key})
    root: dict = {"__typename": "Query"}
    if ad is not None:
        state[f"AdBusiness:{ad['id']}"] = {"__typename": "AdBusiness", **ad}
        root['adBusinesses({"input":{}})'] = {"items": [{"__ref": f"AdBusiness:{ad['id']}"}]}
    root['places({"input":{"query":"q"}})'] = {"total": len(items), "items": refs}
    state = dict(reversed(list(state.items())))
    state["ROOT_QUERY"] = root
    return state


def _naver_world(page, places: dict, calls: list, *, entry_state: bool = True, direct: tuple = (), ad: dict | None = None):
    """네이버 지도를 흉내 낸다(2026-11-10 19:34 담당자 PC 의 꼴) — 검색 화면 · 장소 화면의 내용은 pcmap.place.naver.com 프레임이 HTML 로 받아
    그 프레임의 Apollo 상태에 있고, 지도 화면이 받는 JSON 답(주변 가게 · 광고 표시)에는 검색 결과가 없다.
    places = {검색어: [곳, …]}(목록 차례). direct 의 검색어는 곳 하나를 바로 연다(주소 /place/번호 + 장소 화면).
    장소 화면의 [출발] · [도착] 은 그 곳을 넣은 길찾기 주소로 바꾼다. entry_state=False 면 장소 화면에 상태가 없다(좌표는 [출발] · [도착] 으로만)."""
    import re as _re
    from urllib.parse import parse_qs, quote, unquote, urlparse
    by_id = {p["id"]: p for items in places.values() for p in items}
    by_id.update({p["id"]: p for p in places.get("@ids", [])})

    def directions(place: dict, word: str) -> str:
        spot = navermap.Place(place["name"], float(place["x"]), float(place["y"]), place["id"])
        url = navermap.directions_url(spot, None) if word == "출발" else navermap.directions_url(None, spot)
        return url.replace("/car", "/transit") + "?c=15.00,0,0,0,dh"

    def html(body: str) -> dict:
        return {"status": 200, "content_type": "text/html; charset=utf-8", "body": "<!doctype html><html><body>" + body + "</body></html>"}

    def entry_html(place: dict) -> str:
        state = {"ROOT_QUERY": {"placeDetail": {"__ref": f"PlaceDetailBase:{place['id']}"}},
                 f"PlaceDetailBase:{place['id']}": {"__typename": "PlaceDetailBase", "id": place["id"], "name": place["name"],
                                                    "roadAddress": place.get("roadAddress", ""),
                                                    "coordinate": {"x": place["x"], "y": place["y"], "mapZoomLevel": 17}},
                 "PlaceSummary:1": {"__typename": "PlaceSummary", "id": "1", "name": "춘천 닭갈비 골목", "x": "127.72", "y": "37.88"}}
        script = f"<script>window.__APOLLO_STATE__ = {json.dumps(state, ensure_ascii=False)};</script>" if entry_state else ""
        buttons = "".join(f"<a href='#' onclick='parent.postMessage({json.dumps(directions(place, w))}, \"*\");return false;'><span>{w}</span></a>"
                          for w in ("출발", "도착"))
        return f"<h1>{place['name']}</h1>{buttons}{script}"

    top_script = "<script>window.addEventListener('message', e => location.assign(e.data));fetch('/p/api/ads/brand-marker');</script>"

    def handle(route):
        url = route.request.url
        parsed = urlparse(url)
        path = unquote(parsed.path)
        calls.append(parsed.netloc + path)
        if parsed.netloc == "pcmap.place.naver.com":
            if path == "/place/list":
                query = parse_qs(parsed.query)["query"][0]
                state = _apollo(places.get(query, []), ad)
                route.fulfill(**html(f"<ul>목록</ul><script>window.__APOLLO_STATE__ = {json.dumps(state, ensure_ascii=False)};</script>"))
                return
            hit = _re.match(r"/place/(\d+)/home", path)
            place = by_id.get(hit.group(1)) if hit else None
            route.fulfill(**html(entry_html(place) if place else "없는 곳"))
        elif "/p/api/ads/brand-marker" in path:
            route.fulfill(status=200, content_type="application/json; charset=utf-8", body=json.dumps(
                {"markers": [{"id": "1821854896", "name": "포랑 춘천점", "x": "127.7417", "y": "37.8747"}]}))
        elif path.startswith("/p/search/") and "/place/" not in path:
            query = path[len("/p/search/"):]
            if query in direct and places.get(query):
                place = places[query][0]
                route.fulfill(**html(f"<script>history.replaceState(null, '', location.pathname + '/place/{place['id']}');</script>"
                                     f'<iframe id="entryIframe" src="https://pcmap.place.naver.com/place/{place["id"]}/home"></iframe>' + top_script))
            else:
                route.fulfill(**html(f'<iframe id="searchIframe" src="https://pcmap.place.naver.com/place/list?query={quote(query)}"></iframe>' + top_script))
        elif path.startswith("/p/entry/place/"):
            place_id = path.rsplit("/", 1)[-1]
            route.fulfill(**html(f'<iframe id="entryIframe" src="https://pcmap.place.naver.com/place/{place_id}/home"></iframe>' + top_script))
        else:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=MOCK_PAGE)
    page.route("https://map.naver.com/**", handle)
    page.route("https://pcmap.place.naver.com/**", handle)


@pytest.fixture
def fast_naver(monkeypatch):
    """시험에서는 기다림을 줄인다 — wait 는 초 × 300ms."""
    monkeypatch.setattr(navermap, "LOOK_POLLS", 12)
    monkeypatch.setattr(navermap, "CLICK_AFTER", 5)
    monkeypatch.setattr(navermap, "ROUTE_POLLS", 20)


CAMPUS = {"id": "11591476", "name": "강원대학교 춘천캠퍼스", "x": "127.7445", "y": "37.8690", "roadAddress": "강원 춘천시 강원대학길 1"}
CENTER = {"id": "2008011046", "name": "강원 가명정보 활용지원센터", "x": "127.9550", "y": "37.3260", "roadAddress": "강원 원주시 혁신로 19"}
NEAR = {"id": "1", "name": "춘천 닭갈비 골목", "x": "127.72", "y": "37.88", "roadAddress": "강원 춘천시 금강로"}
AD = {"id": "777", "name": "원주 맛집 광고", "x": "127.95", "y": "37.33"}


def test_find_route_in_mock_naver_map(browser_page, tmp_path, fast_naver):
    page = browser_page
    calls: list = []
    _naver_world(page, {"연세대학교 원주캠퍼스": [{"id": "11622019", "name": "연세대학교 미래캠퍼스", "x": "127.9030", "y": "37.2777"}],
                        "@ids": [CAMPUS]}, calls)
    logs = []
    trip_folder = tmp_path / "출장비 지급(26.10.20. 협의)"
    out = navermap.shot_path(trip_folder, "홍길동 가는 길(오는 길도 같은 거리)")
    # 지도 그림은 출장 폴더가 아니라 앱 사용자 폴더에(담당자 2026-11-11 "네이버지도 최단거리 이미지가 생성되는데 … 이건 필요없습니다")
    from claim_downloader import settings
    assert settings.data_dir() / navermap.MAP_DIR in out.parents and trip_folder not in out.parents
    result = navermap.find_route(page, "강원대학교 춘천캠퍼스", "연세대학교 원주캠퍼스", out, logs.append,
                                 wait=lambda s: page.wait_for_timeout(int(s * 300)), label="가는 길")
    assert result.ok and result.km == 76 and Path(result.image).exists() and Path(result.image).stat().st_size > 1000, result.lines()
    assert page.evaluate("document.body.dataset.picked") == "1"           # '거리우선' 을 눌렀다
    assert "/-/car" in page.url and "PLACE_POI" in page.url and "11591476" in page.url and "11622019" in page.url
    assert page.evaluate("window.fitted") == 1                              # 넓힌 화면에서 지도의 '전체'(경로 전체 보기)
    assert page.evaluate("[innerWidth, innerHeight]") == [navermap.VIEWPORT["width"], navermap.VIEWPORT["height"]]   # 찍은 뒤 되돌림
    # 목적지가 검색되지 않으면 그 곳을 돌려준다 — 화면이 그 출장자의 출장목적지를 묻는다
    missing = navermap.find_route(page, "강원대학교 춘천캠퍼스", "원주", tmp_path / "x.png", logs.append,
                                  wait=lambda s: page.wait_for_timeout(int(s * 300)))
    assert not missing.ok and missing.need_place == "원주" and "찾지 못했습니다" in missing.note
    assert any("화면에서 곳을 읽지 못했습니다" in step and "pcmap.place.naver.com/place/list" in step for step in missing.steps)
    again = navermap.shot_path(trip_folder, "홍길동 가는 길(오는 길도 같은 거리)")
    assert again != out and again.parent == out.parent                     # 찍을 때마다 새 이름(미리 보기가 옛 그림을 다시 쓰지 않게)
    assert _png_size(result.image) == navermap.CAPTURE_SIZE                  # 창 크기와 상관없이 가로로 긴 화면으로 찍는다


def test_one_search_reads_the_result_list_and_picks_similar_or_first(browser_page, tmp_path, fast_naver):
    """담당자 2026-11-10 19:34 — 화면에는 결과가 바로 떴는데 앱은 읽지 못해 검색어를 바꿔 네 번 다시 찾았다("똑같은 목적지를 계속 검색해봤자
    똑같은 결과만 · 처음 검색했을 때 가장 유사한 … 맨 처음에 뜬 장소를 선택 · 너무 느립니다"). 이제 곳마다 한 번 열고 그 화면의 결과 목록에서
    이름이 같은(비슷한) 곳, 없으면 맨 위(광고 빼고) — 출발지는 장소 번호의 장소 화면. 찾은 곳은 기억해 다음에는 열지 않는다."""
    page = browser_page
    calls: list = []
    _naver_world(page, {"원주 강원가명정보활용지원센터": [NEAR, CENTER], "원주 인터불고호텔": [
        {"id": "55", "name": "원주 시내 주차장", "x": "127.94", "y": "37.34"}, {"id": "56", "name": "호텔인터불고 원주", "x": "127.95", "y": "37.33"}],
        "삼척 어딘가": [{"id": "88", "name": "삼척 첫 결과", "x": "129.16", "y": "37.44"}, {"id": "89", "name": "둘째", "x": "129.1", "y": "37.4"}],
        "@ids": [CAMPUS]}, calls, ad=AD)
    known: dict = {}
    logs: list = []
    wait = lambda s: page.wait_for_timeout(int(s * 300))  # noqa: E731
    pending = navermap.find_route(page, "강원대학교 춘천캠퍼스", "강원가명정보활용지원센터 (원주)", tmp_path / "a.png", logs.append,
                                  wait=wait, label="출장자 1 가는 길", known=known, confirm=True)
    assert pending.pending and "11591476" in page.url and "2008011046" in page.url and "/-/car" in page.url, pending.lines()
    assert sum(c.startswith("map.naver.com/p/search/") for c in calls) == 1                    # 목적지 검색은 한 번
    assert "map.naver.com/p/search/원주 강원가명정보활용지원센터" in calls                       # 괄호 속 지역을 앞에 둔 검색어로
    assert not any(c.startswith("map.naver.com/p/search/강원대학교") for c in calls)           # 출발지는 검색하지 않는다
    assert any("네이버 장소 11591476" in step for step in pending.steps)
    assert any("강원 가명정보 활용지원센터 (이름이 같은 곳)" in step for step in pending.steps)
    assert known[navermap.norm("강원가명정보활용지원센터")]["id"] == "2008011046"
    assert known[navermap.norm("강원대학교 춘천캠퍼스")]["id"] == "11591476"
    # 이름이 조금 다른 곳은 가장 비슷한 것, 이름이 하나도 안 맞으면 맨 위 결과(광고는 빼고)
    place, _, steps = navermap.search_place(page, "인터불고호텔 (원주)", wait, {}, None)
    assert place.id == "56" and "가장 비슷한" in steps[-1]
    place, _, steps = navermap.search_place(page, "삼척 어딘가", wait, {}, None)
    assert place.id == "88" and "첫 결과" in steps[-1]
    # 두 번째부터는 기억한 곳 — 열지 않는다
    calls.clear()
    again = navermap.find_route(page, "강원대학교 춘천캠퍼스", "강원가명정보활용지원센터 (원주)", tmp_path / "b.png", logs.append,
                                wait=wait, label="출장자 1 가는 길", known=known, confirm=True)
    assert again.pending and not any("search" in c or "entry" in c or "pcmap" in c for c in calls)


def test_search_that_opens_one_place_and_place_screen_buttons(browser_page, tmp_path, fast_naver):
    """검색이 곳 하나를 바로 열면(주소 /place/번호) 그 곳. 장소 화면에서 좌표를 못 읽으면 그 화면의 [출발] · [도착] 을 눌러(담당자 "검색하면 바로 뜨고
    출발을 누르면 경로 탐색이 됩니다") 네이버가 여는 길찾기 주소에서 읽는다."""
    page = browser_page
    calls: list = []
    _naver_world(page, {"원주시청": [{"id": "3100031", "name": "원주시청", "x": "127.92", "y": "37.34", "roadAddress": "강원 원주시 시청로 1"}],
                        "@ids": [CAMPUS]}, calls, entry_state=False, direct=("원주시청",))
    wait = lambda s: page.wait_for_timeout(int(s * 300))  # noqa: E731
    known: dict = {}
    origin, why, steps = navermap.search_place(page, "강원대학교 춘천캠퍼스", wait, known, None, "출발지")
    assert origin is not None and origin.id == "11591476" and origin.x == pytest.approx(127.7445), (why, steps)
    assert "[출발]" in steps[-1]
    goal, why, steps = navermap.search_place(page, "원주시청", wait, known, None, "목적지")
    assert goal is not None and goal.id == "3100031" and "[도착]" in steps[-1], (why, steps)
    # 장소 화면에 상태가 있으면 누르지 않고 읽는다
    page.unroute("https://map.naver.com/**")
    page.unroute("https://pcmap.place.naver.com/**")
    _naver_world(page, {"원주시청": [{"id": "3100031", "name": "원주시청", "x": "127.92", "y": "37.34"}], "@ids": [CAMPUS]}, calls, direct=("원주시청",))
    goal, why, steps = navermap.search_place(page, "원주시청", wait, {}, None, "목적지")
    assert goal.id == "3100031" and "/directions/" not in page.url and "네이버가 연 곳" in steps[-1], steps


def test_places_in_any_shape_and_ranking():
    data = {"result": {"place": {"list": [{"id": "9", "name": "<b>강원대학교</b> 춘천캠퍼스", "x": "127.74", "y": "37.86"}]}},
            "other": [{"title": "주소", "mapx": "1279550000", "mapy": "373260000"}, {"name": "바다 위", "x": "10", "y": "10"}]}
    found = navermap.places_in(data)
    assert [(p.name, p.id) for p in found] == [("강원대학교 춘천캠퍼스", "9"), ("주소", "")] and found[1].x == pytest.approx(127.955)
    near = navermap.Place("춘천 닭갈비 골목", 127.72, 37.88, "1")
    center = navermap.Place("강원 가명정보 활용지원센터", 127.955, 37.326, "2008011046")
    assert navermap.rank("강원가명정보활용지원센터 (원주)", [near, center])[0] is center
    assert navermap.rank("아무 곳", [near, center]) == (near, "첫 결과(이름이 같은 곳 없음)")
    assert navermap.rank("아무 곳", [near, center], prefer_id="2008011046")[0] is center
    assert navermap.shape({"result": {"type": "place", "place": None}}) == "{result:{type,place=null}}"


def test_apollo_state_order_ads_and_place_screen_coordinate():
    """네이버 결과 목록 · 장소 화면 프레임의 Apollo 상태 — 보이는 차례는 ROOT_QUERY 의 목록, 맨 위 광고는 빼고, 장소 화면은 이름 곁의 좌표 묶음."""
    state = _apollo([NEAR, CENTER], AD)
    assert list(state)[0] != "ROOT_QUERY" and list(state)[1].startswith("PlaceSummary:2008")       # 상태 사전 차례는 뒤섞여 있다
    found = navermap.places_in(navermap.apollo_tree(state), limit=200)
    assert [p.id for p in found] == ["1", "2008011046"]                                              # 광고(777)는 없다 · 목록 차례
    entry = {"PlaceDetailBase:9": {"__typename": "PlaceDetailBase", "id": "9", "name": "원주시청", "roadAddress": "강원 원주시 시청로 1",
                                   "coordinate": {"x": "127.92", "y": "37.34", "mapZoomLevel": 17}}}
    (place,) = navermap.places_in(entry)
    assert (place.id, place.x, place.y, place.address) == ("9", 127.92, 37.34, "강원 원주시 시청로 1")
    assert navermap.similarity("인터불고호텔", "호텔인터불고원주") > 0.6 > navermap.similarity("삼척어딘가", "삼척첫결과")


def test_places_from_directions_url_learns_both_ends():
    start = navermap.Place("강원대학교 춘천캠퍼스", 127.7445, 37.8690, "11591476")
    goal = navermap.Place("강원 가명정보 활용지원센터", 127.955, 37.326, "2008011046")
    learned = navermap.places_from_url(navermap.directions_url(start, goal) + "?c=15.00,0,0,0,dh")
    assert [(p.name, p.id) for p in learned] == [("강원대학교 춘천캠퍼스", "11591476"), ("강원 가명정보 활용지원센터", "2008011046")]
    assert learned[0].x == pytest.approx(127.7445, abs=1e-6) and learned[1].y == pytest.approx(37.326, abs=1e-6)
    known: dict = {}
    navermap.remember(known, "강원가명정보활용지원센터 (원주)", learned[1])
    assert navermap.search_place(None, "강원가명정보활용지원센터 (원주)", known=known)[0].id == "2008011046"
    assert navermap.places_from_url("https://map.naver.com/p/entry/place/1") == []


# ── 화면 ─────────────────────────────────────────────────────────────
@pytest.fixture
def qapp():
    pytest.importorskip("PySide6")
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:
        pytest.skip(str(exc))
    return QApplication.instance() or QApplication([])


def _image(path: Path) -> Path:
    from PySide6.QtGui import QColor, QImage
    image = QImage(200, 260, QImage.Format_RGB32)
    image.fill(QColor("#cccccc"))
    image.save(str(path))
    return path


class FakeWorker:
    """브라우저 스레드 흉내 — 찾기를 부르면 바로 결과를 돌려준다(목적지가 '원주' 면 못 찾음)."""

    def __init__(self, tmp_path: Path):
        from PySide6.QtCore import QObject, Signal

        class _Sig(QObject):
            routes_found = Signal(object)
        self._sig = _Sig()
        self.routes_found = self._sig.routes_found
        self.calls = []
        self.tmp = tmp_path

    def find_routes(self, legs, folder, keys, owner="travel"):
        self.calls.append(legs)
        out = []
        for (origin, goal, label, *_shot), key in zip(legs, keys):
            if goal == "원주":
                out.append((key, navermap.RouteResult(origin, goal, label, need_place="원주", note="'원주' 를 네이버 지도에서 찾지 못했습니다")))
            else:
                image = _image(Path(folder) / f"지도 {len(self.calls)}.png")
                out.append((key, navermap.RouteResult(origin, goal, label, km=76.0, image=str(image), ok=True)))
        self.routes_found.emit(out)

    def open_site(self, site):
        pass


def test_page_reviews_application_and_checks_per_traveler(qapp, tmp_path, isolated_home, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from claim_downloader import settings
    from claim_downloader.ui.pages import travel as travel_page
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    settings.update(travel_fuels="홍길동=휘발유")
    folder = tmp_path / "출장비 지급(26.11.10. 원주)"
    folder.mkdir()
    (folder / "국내 출장신청서(1110).txt").write_text(LABELED, encoding="utf-8")
    for name in ("홍길동_체류증빙 1110.png", "홍길동_체류증빙 1111.png", "홍길동_체류증빙 1112.png", "홍길동_하이패스 증빙 1110 3,100원.png",
                 "김철수_체류증빙 1110.png", "김철수_대중교통 증빙 KTX 1110 8,400원.png", "김철수_숙박비 증빙 1110 150,000원.png"):
        _image(folder / name)
    worker = FakeWorker(tmp_path)
    page = travel_page.TravelPage(worker=worker)
    page.show()
    # ① 폴더만 고르면 — 출장신청서를 먼저 검토(출장자 · 기간 · 출장지)
    page.load_folder(str(folder))
    assert page._stage == "review" and page.name_edit.text() == "홍길동, 김철수"
    assert page.start_edit.date().toPython() == date(2026, 11, 10) and page.dest_edit.text() == "원주"
    assert "출장자 2명: 홍길동, 김철수" in page.review_label.text()
    # 하이패스가 있는 홍길동만 자차 — 목적지 '원주' 는 분명하지 않아 홍길동의 출장목적지를 묻는다
    assert page._drivers() == ["홍길동"] and not page.goal_box.isHidden() and "홍길동" in page.goal_edits
    assert not page.car_box.isHidden() and page._fuel_of["홍길동"] == "휘발유"      # 설정의 연료를 이름으로
    assert not page.info_next.isEnabled() and not page.route_ok.isEnabled()          # 목적지 · 확인 전에는 못 넘어간다
    page.goal_edits["홍길동"].setText("연세대학교 원주캠퍼스")
    page.goal_edits["홍길동"].editingFinished.emit()
    assert page.goal_box.isHidden() and page.route_ok.isEnabled()
    # 경유지를 더하면 구간마다 — 빼면 지도 하나(왕복)
    page._add_via("원주시청")
    assert len(page._legs_for("홍길동")) == 3
    page._drop_via(page.via_edits[0].parentWidget(), page.via_edits[0])
    assert len(page._legs_for("홍길동")) == 1
    page.route_ok.setChecked(True)
    assert page.info_next.isEnabled()
    page.info_next.click()
    qapp.processEvents()
    # ③ 들어가면 보이지 않는 브라우저에서 최단거리를 저절로 찾는다
    assert worker.calls and worker.calls[-1][0][1] == "연세대학교 원주캠퍼스"
    # 기록용 이름표에는 출장자 이름이 없고(출장자 N), 지도 그림 이름표에만 있다
    leg = worker.calls[-1][0]
    assert leg[2].startswith("출장자 1 가는 길") and "홍길동" not in leg[2] and leg[3].startswith("홍길동 가는 길")
    assert page._routes[("홍길동", 0)]["km"] == 76.0 and page.route_table.rowCount() == 1
    assert not page.tables["stay"].isColumnHidden(page.tables["stay"].person_col)
    people = page.people_table
    whose = {people.item(r, travel_page.PEOPLE_SPAN + 1).data(travel_page.REF_ROLE)[0] for r in range(people.rowCount())}
    assert whose == {0, 1} and people.item(0, 0).text() == "홍길동"
    hong, kim = page.trips()
    assert hong.name == "홍길동" and len(hong.stay) == 3 and hong.legs == [76.0] and hong.fuel == "휘발유" and len(hong.route_maps) == 1
    assert kim.name == "김철수" and len(kim.public) == 1 and kim.lodging and not kim.tolls and not kim.route_maps
    # ③ 의 확인할 것은 증빙마다 한 줄 — 김철수 줄들(담당자 2026-11-16 "확인할게 있는 증빙별로 행을 나눠서")
    kim_rows = [r for r in range(people.rowCount()) if people.item(r, travel_page.PEOPLE_SPAN + 1).data(travel_page.REF_ROLE)[0] == 1]
    review_kim = [people.item(r, travel_page.PEOPLE_SPAN + 1).text() for r in kim_rows]
    assert any("체류 증빙이 없는 날" in t for t in review_kim)
    where_kim = [people.item(r, travel_page.PEOPLE_SPAN).text() for r in kim_rows]
    assert "출장 전체" in where_kim and any(w.startswith("대중교통 · 김철수_대중교통") for w in where_kim)
    assert people.rowSpan(kim_rows[0], 0) == len(kim_rows) and people.item(kim_rows[0], 0).text() == "김철수"
    # 두 번 누르면 ④ 미리 보기가 그 출장자 · 그 증빙으로
    public_row = next(r for r in kim_rows if people.item(r, travel_page.PEOPLE_SPAN).text().startswith("대중교통"))
    page._on_people_row(public_row, travel_page.PEOPLE_SPAN + 1)
    assert page.preview_panel.trip().name == "김철수" and page.preview_panel._selected[0] == "public"
    assert page.preview_panel.person_buttons[1].isChecked() and "확인" in page.preview_panel.person_buttons[1].text()
    page.preview_panel.person_buttons[0].click()
    assert page.preview_panel.trip().name == "홍길동"
    # ④ 출장자마다 만든다 — 확인할 것이 있으면 묻는 글 대신 미리 보기가 뜬다(여기서는 [이대로 만들기])
    # 체류 영수증은 출장지(원주)와 같은 시 · 군이어야 한다 — 그림 영수증은 앱이 못 읽어 확인할 것으로 남는다(담당자 2026-11-10)
    assert any("가맹점이 원주 안인지" in r for r in model.review(page.trips()[0]))
    for ev in page.tables["stay"].evidence(2026):
        if ev.person == "홍길동":
            page.apply_edit(ev.ref, {"shop_region": "원주"})
    assert not any("가맹점" in r for r in model.review(page.trips()[0]))
    opened = []
    monkeypatch.setattr(travel_page.TravelPreview, "exec", lambda self: opened.append(self.trip().name) or travel_page.PREVIEW_MAKE)
    page._make()
    assert opened == ["김철수"]                       # 확인할 것이 있는 사람부터
    made = sorted(p.name for p in folder.glob("* 출장증빙_*.pdf"))
    assert made == ["김철수 출장증빙_26.11.10-12.pdf", "홍길동 출장증빙_26.11.10-12.pdf"]   # 여러 날이면 기간(2026-11-17)
    # 기록(_실행로그.txt)에는 출장자 이름을 남기지 않는다 — 파일 이름은 화면에만(28절)
    assert "홍길동 출장증빙_26.11.10-12.pdf" in page.result_label.text()
    page.log("출장신청서 없음: 김철수 원주 출장")          # 그래도 섞인 이름은 가린다(신청서 · 폴더 이름)
    written = settings.log_path().read_text(encoding="utf-8")
    assert "출장증빙 만듦: 출장자 1 · 26.11.10-12 —" in written and "출장증빙 만듦: 출장자 2 · 26.11.10-12 —" in written
    assert "출장신청서 없음: 김○○ 원주 출장" in written
    for secret in ("홍길동", "김철수"):
        assert secret not in written, secret
    # 목적지를 못 찾으면 다시 그 출장자의 출장목적지를 묻는다
    page._set_goal("홍길동", "원주")
    page._find_routes(force=True)
    assert "홍길동" in page._needs_goal() and "찾지 못했습니다" in page._needs_goal()["홍길동"]


def test_session_find_routes_keeps_names_out_of_the_log(tmp_path, isolated_home, monkeypatch):
    """구간 이름표는 (출발지, 목적지, 기록용, 그림용) — 기록에는 '출장자 N', 그림 파일 이름에는 출장자 이름. 옛 3칸 꼴도 받는다."""
    from claim_downloader import session as session_mod
    shots = []

    def fake_find_route(page, origin, goal, out, log, wait, label="", known=None, **_kw):
        shots.append(out.name)
        log(f"네이버 지도 최단거리 {label}: 76km — 지도 그림 저장")
        return navermap.RouteResult(origin=origin, goal=goal, label=label, km=76.0, image=str(out), ok=True)
    monkeypatch.setattr(navermap, "find_route", fake_find_route)
    logs: list = []
    s = session_mod.ErpSession(logs.append, lambda m: True)
    s._map_page = lambda: object()
    found = s.find_routes([("강원대학교 춘천캠퍼스", "연세대학교 원주캠퍼스", "출장자 1 가는 길", "홍길동 가는 길"),
                           ("강원대학교 춘천캠퍼스", "원주시청", "출장자 2 구간 1")], tmp_path)
    assert [r.ok for r in found] == [True, True]
    assert [n.rsplit("_", 1)[0] for n in shots] == ["최단거리_홍길동 가는 길", "최단거리_출장자 2 구간 1"]     # 앱 사용자 폴더에 · 찍은 때를 붙여
    assert not list(tmp_path.glob("*.png"))
    assert any("✓ 네이버 지도 최단거리 출장자 1 가는 길" in line for line in logs)
    assert not any("홍길동" in line for line in logs), logs


def test_page_picks_trip_by_folder_date_and_can_switch(qapp, tmp_path, isolated_home):
    """신청서에 출장이 여럿이면 출장 그룹마다 한 줄 — 폴더 날짜의 출장만 '만들기', 줄을 고르면 그 그룹을 칸에서 고친다(담당자 2026-11-16)."""
    from PySide6.QtCore import Qt

    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.11.10. 원주)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(TWO_FORMS, encoding="utf-8")
    _image(folder / "홍길동_체류증빙 1110.png")
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    table = page.group_table
    assert not table.isHidden() and table.rowCount() == 2 and page._group_i == 1
    assert [g["on"] for g in page._groups] == [False, True]         # 11/03 출장의 사람(홍길동)은 11/10 그룹에도 있어 만들지 않는다
    assert page.start_edit.date().toPython() == date(2026, 11, 10) and page.name_edit.text() == "홍길동, 김철수"
    assert "폴더 이름" in page.review_label.text() and "출장 그룹 2개" in page.review_label.text()
    table.selectRow(0)                                # 사람이 다른 그룹을 고르면 그 그룹을 칸에
    assert page.start_edit.date().toPython() == date(2026, 11, 3) and page.dest_edit.text() == "삼척 쏠비치"
    assert page.name_edit.text() == "홍길동" and page._groups[1]["names"] == ["홍길동", "김철수"]
    assert [t.start for t in page.trips()] == [date(2026, 11, 10)] * 2          # 만들기를 켠 그룹만
    table.item(0, 0).setCheckState(Qt.Checked)
    assert [(t.name, t.start) for t in page.trips()] == [("홍길동", date(2026, 11, 3)), ("홍길동", date(2026, 11, 10)),
                                                         ("김철수", date(2026, 11, 10))]
    # 한 사람이 두 그룹이면 증빙은 그 그룹의 기간 안 것만
    hong_1103, hong_1110 = page.trips()[0], page.trips()[1]
    assert not hong_1103.stay and len(hong_1110.stay) == 1
    one = tmp_path / "하나"
    one.mkdir()
    (one / "국내 출장신청서.txt").write_text(LABELED, encoding="utf-8")
    page.load_folder(str(one))
    assert page.group_table.isHidden() and len(page._groups) == 1


ROW_GROUPS = """국내 출장신청서
출장자: 연구원 홍길동, 연구원 김철수, 연구원 이영희
목적: 업무협의
연번 성명 출장기간 출장지
1 홍길동 2026.11.10 ~ 2026.11.11 원주
2 김철수 2026.11.10 ~ 2026.11.11 원주
3 이영희 2026.11.10 ~ 2026.11.11 강릉
"""


def test_application_rows_with_names_make_trip_groups():
    """담당자 2026-11-16 "출장신청서를 근거로 출장 그룹을 나누어서" — 표의 줄에 이름이 있으면 사람 · 곳이 다른 줄은 다른 그룹."""
    app = application.parse_text(ROW_GROUPS)
    assert [(t.places, t.travelers) for t in app.trips] == [(["원주"], ["홍길동", "김철수"]), (["강릉"], ["이영희"])]
    assert all(t.purpose == "업무협의" for t in app.trips)
    other_day = application.parse_text(ROW_GROUPS.replace("3 이영희 2026.11.10 ~ 2026.11.11 강릉", "3 이영희 2026.11.12 ~ 2026.11.12 서울"))
    assert [(t.start, t.travelers) for t in other_day.trips] == [(date(2026, 11, 10), ["홍길동", "김철수"]), (date(2026, 11, 12), ["이영희"])]
    assert len(application.parse_text(TWO_ROWS).trips) >= 1          # 줄에 이름이 없는 일정 표는 전과 같다


def test_lead_name_is_the_traveler():
    """담당자 2026-11-16 "파일제목 맨앞에 있는 이름으로 출장자 구분" — 밑줄 · 띄어쓰기 · 붙여 쓴 꼴 모두, 곳 이름 · 서류 낱말은 아님."""
    assert model.lead_name("홍길동_체류증빙") == "홍길동"
    assert model.lead_name("홍길동 체류증빙 1110") == "홍길동"
    assert model.lead_name("홍길동체류증빙") == "홍길동"
    assert model.lead_name("남궁민수 하이패스 증빙") == "남궁민수"
    assert model.lead_name("01_김철수_숙박비 증빙") == "김철수"
    assert model.lead_name("이영희-대중교통 KTX") == "이영희"
    assert model.lead_name("김철수 교육 수료증", ["김철수"]) == "김철수" and model.lead_name("김철수수료증", ["김철수"]) == "김철수"
    assert model.lead_name("이영희_체류", ["이영"]) == "이영희"           # 아는 이름 '이영' 뒤에 한글이 붙으면 다른 사람
    for not_person in ("부산_체류증빙", "원주시 체류증빙", "서울역_대중교통", "행사 사진", "숙박 영수증", "체류증빙 1110", "공통_숙박비 증빙"):
        assert model.lead_name(not_person) == "", not_person
    assert model.person_of(Path("홍길동 체류증빙.png"), ["홍길동", "김철수"]) == "홍길동"
    assert model.person_of(Path("김철수숙박비증빙.pdf"), ["홍길동", "김철수"]) == "김철수"
    assert model.person_of(Path("홍길동_김철수_숙박비 증빙.pdf"), ["홍길동", "김철수"]) == ""     # 둘이 같이 쓴 영수증일 수 있다
    # 윈도우 사용자 폴더 같은 출장 폴더 위의 이름은 출장자가 아니다
    root = Path("/Users/박담당/Desktop/출장비 지급(26.11.10. 원주)")
    assert model.person_hint(root / "체류" / "0528.png", root) == "" and model.person_hint(root / "홍길동" / "0528.png", root) == "홍길동"
    assert model.names_in_files([root / "홍길동 체류증빙.png", root / "김철수체류증빙.png", root / "체류" / "1.png"], root=root) == ["홍길동", "김철수"]
    assert model.other_label(Path("01_홍길동_참가확인서.pdf")) == "참가확인서"


def test_one_folder_many_people_from_file_names(qapp, tmp_path, isolated_home, monkeypatch):
    """담당자 2026-11-16 "한폴더에 여러명이 있을 경우 · 파일제목 맨앞에 있는 이름으로 출장자 구분 · 한번에 증빙자료 만들 수 있도록" —
    신청서에 한 명만 읽혀도 파일 이름 맨 앞의 사람을 출장자에 더해 사람마다 출장증빙을 한 번에 만든다."""
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.10.20. 협의)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(GONGMUN, encoding="utf-8")
    names = ("홍길동 체류증빙 1020.png", "김철수체류증빙 1020.png", "이영희_체류증빙 1020.png", "이영희_대중교통 증빙 1020 8,400원.png")
    for name in names:
        _image(folder / name)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    assert page.name_edit.text() == "홍길동, 김철수, 이영희" and page._extra == ["김철수", "이영희"]
    assert "신청서에 없는 출장자 2명" in page.review_label.text()
    stay = page.tables["stay"]
    assert sorted(stay.item(r, stay.person_col).text() for r in range(stay.rowCount())) == ["김철수", "이영희", "홍길동"]
    # 하이패스가 없는 사람은 차량 연료가 처음부터 '해당없음' — 자차 확인 없이 넘어간다
    assert set(page.fuel_boxes) == {"홍길동", "김철수", "이영희"} and all(page._fuel(n) == model.NO_CAR for n in page.fuel_boxes)
    assert page.car_box.isHidden() and page.info_next.isEnabled()
    page.info_next.click()
    monkeypatch.setattr(travel_page.TravelPreview, "exec", lambda self: travel_page.PREVIEW_MAKE)
    page._make()
    made = sorted(p.name for p in folder.glob("* 출장증빙_26.10.20.pdf"))
    assert made == ["김철수 출장증빙_26.10.20.pdf", "이영희 출장증빙_26.10.20.pdf", "홍길동 출장증빙_26.10.20.pdf"]


def test_same_route_is_found_once_and_can_be_shared(qapp, tmp_path, isolated_home):
    """담당자 2026-11-16 "자차 이동경로는 연료를 선택한 출장자만 검색" · "목적지가 같은경우 … 경로 및 사진이 있는 출장자와 없는 출장자를
    선택하면 경로 및 사진이 똑같이 적용되도록"."""
    from PySide6.QtWidgets import QTableWidgetSelectionRange

    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.11.10. 원주)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(LABELED.replace("출장지 원주", "출장지 연세대학교 원주캠퍼스")
                                            .replace("연구원 김철수", "연구원 김철수, 연구원 이영희"), encoding="utf-8")
    for name in ("홍길동_체류증빙 1110.png", "김철수_체류증빙 1110.png", "이영희_체류증빙 1110.png",
                 "홍길동_하이패스 증빙 1110 3,100원.png", "김철수_하이패스 증빙 1110 3,100원.png"):
        _image(folder / name)
    worker = FakeWorker(tmp_path)
    page = travel_page.TravelPage(worker=worker)
    page.show()
    page.load_folder(str(folder))
    assert page._undecided() == ["홍길동", "김철수"] and page._fuel("이영희") == model.NO_CAR
    for name in ("홍길동", "김철수"):
        page._set_fuel(name, "휘발유")
    assert page._drivers() == ["홍길동", "김철수"]
    page.route_ok.setChecked(True)
    page.info_next.click()
    qapp.processEvents()
    # 같은 출발지 → 목적지는 한 번만 찾고 나눠 쓴다 — 이영희(해당없음)는 찾지 않는다
    assert len(worker.calls) == 1 and len(worker.calls[0]) == 1
    hong, kim = page._routes[("홍길동", 0)], page._routes[("김철수", 0)]
    assert hong["km"] == kim["km"] == 76.0 and kim["image"] == hong["image"]
    assert sorted(r["status"] for r in (hong, kim)) == ["같은 경로 적용", "찍음(거리우선)"]
    assert not any(k[0] == "이영희" for k in page._routes)
    # 목적지 글이 달라 따로 잡히면 — 두 사람의 줄을 함께 고르고 [같은 경로 적용]
    page._goal_of["홍길동"] = "연세대 원주"
    page._on_route_inputs()
    assert page._routes[("홍길동", 0)]["km"] is None and page._routes[("김철수", 0)]["km"] == 76.0
    page.route_table.setRangeSelected(QTableWidgetSelectionRange(0, 0, page.route_table.rowCount() - 1, 0), True)
    page.route_same.click()
    hong = page._routes[("홍길동", 0)]
    assert hong["km"] == 76.0 and hong["image"] == page._routes[("김철수", 0)]["image"] and page._goal("홍길동") == "연세대학교 원주캠퍼스"
    trips = {t.name: t for t in page.trips()}
    assert trips["홍길동"].legs == [76.0] and trips["홍길동"].fuel == "휘발유" and not trips["이영희"].has_route()
    assert page.make_button.text().startswith("출장증빙 내보내기")


def test_drop_current_folder_and_read_again(qapp, tmp_path, isolated_home, monkeypatch):
    """담당자 2026-11-16 "폴더 내 파일을 수정해가지고 다시 만들기를 시작하려고 하는데 고른 줄 빼기를 눌러도 빠지지 않고 다시 시작할 수 있는
    기능이 없네요" — 지금 폴더도 뺄 수 있고(읽은 것을 비움), [처음부터 다시 읽기] 는 고친 파일로 처음부터."""
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.11.10. 원주)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(LABELED.replace("홍길동, 연구원 김철수", "홍길동"), encoding="utf-8")
    _image(folder / "홍길동_체류증빙 1110.png")
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    page._go("files")
    monkeypatch.setattr(travel_page.TravelPreview, "exec", lambda self: travel_page.PREVIEW_MAKE)
    page._make()
    assert str(folder) in page._done_folders
    page.preview_panel._cache["x"] = "옛 그림"
    # 파일을 고쳤다 — 이름 맨 앞에 다른 사람
    _image(folder / "김철수 체류증빙 1110.png")
    page._go("folder")
    assert not page.reload_button.isHidden()
    page.reload_button.click()
    assert page._stage == "review" and page.name_edit.text() == "홍길동, 김철수" and str(folder) not in page._done_folders
    assert not page.preview_panel._cache                                # 고친 파일은 새 그림으로
    # ③ 의 [폴더에서 다시 읽기] 도 새 사람을 더한다
    _image(folder / "이영희_체류증빙 1110.png")
    page._rescan()
    assert page.name_edit.text() == "홍길동, 김철수, 이영희" and page.tables["stay"].rowCount() == 3
    # 지금 폴더를 뺀다 — 고른 줄이 없으면 지금 줄
    page._go("folder")
    page.folder_list.setCurrentRow(0)
    page.folder_list.clearSelection()
    page._drop_folders()
    assert page.folder_list.count() == 0 and page.folder_edit.text() == "" and page._stage == "folder"
    assert all(t.rowCount() == 0 for t in page.tables.values()) and not page._groups and page.reload_button.isHidden()
    page.load_folder(str(folder))                                       # 다시 넣으면 새로
    assert page.name_edit.text() == "홍길동, 김철수, 이영희"


def test_no_car_fuel_means_no_car_evidence(qapp, tmp_path, isolated_home):
    """담당자 2026-11-16 "동승하는 경우가 있어 해당없음 옵션을 추가해 해당없음을 선택하면 자차 증빙 없어도 됨"."""
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.11.10. 원주)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(LABELED, encoding="utf-8")
    for name in ("홍길동_체류증빙 1110.png", "김철수_체류증빙 1110.png", "공통_하이패스 증빙 1110 3,100원.png"):
        _image(folder / name)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    tolls = page.tables["toll"]
    assert tolls.item(0, tolls.person_col).text() == model.SHARED      # '공통_…' 파일은 모두의 것
    assert page._drivers() == [] and page._undecided() == ["홍길동", "김철수"]      # 둘 다 연료를 골라야(자차 · 동승)
    page.fuel_boxes["홍길동"].setCurrentIndex(page.fuel_boxes["홍길동"].findData("휘발유"))
    box = page.fuel_boxes["김철수"]
    box.setCurrentIndex(box.findData(model.NO_CAR))                    # 동승
    assert page._drivers() == ["홍길동"] and not page._undecided() and "김철수" not in str(page.route_summary.text())
    kim = next(t for t in page.trips() if t.name == "김철수")
    assert not kim.tolls and kim.fuel == model.NO_CAR and not kim.has_route()
    assert not any("자차" in r or "하이패스" in r for r in model.review(kim))
    assert any("동승" in r for r in model.review(kim))                  # 교통비 없음은 '그대로 둡니다' 로
    assert model.parse_fuels(__import__("claim_downloader.settings", fromlist=["load"]).load().travel_fuels).get("김철수") is None
    # 연료를 골랐는데 하이패스가 없으면 알린다
    trip = model.for_traveler(Trip(name="가", stay=[ev("a.png", date(2026, 11, 10))]), "가", ["가"], fuel="휘발유")
    assert any("하이패스 증빙이 없습니다" in r for r in model.review(trip))


def test_public_table_has_route_columns_and_marks_unclear(qapp, tmp_path):
    from claim_downloader.ui.pages import travel as travel_page
    from claim_downloader.ui.pages.travel import EvidenceTable
    table = EvidenceTable(model.PUBLIC)
    table.add_files([_image(tmp_path / "홍길동_대중교통 증빙_1110_춘천-용산_8,400원.png"), _image(tmp_path / "홍길동_대중교통 증빙 1110 KTX.png")], 2026)
    got = table.evidence(2026)
    assert [(e.origin, e.goal, e.amount) for e in got] == [("춘천", "용산", 8400), ("", "", None)]
    assert table.mark_unclear() == 2                 # 첫 줄은 이동편이 없다(이름에 KTX 없음), 둘째 줄은 금액 · 이동편 · 출발지 · 목적지
    assert table.item(1, 4).toolTip() and not table.item(0, 4).toolTip() and table.item(1, 4).data(travel_page.UNCLEAR_ROLE)
    table.item(0, 3).setText("열차")
    table.item(1, 2).setText("8,400")
    table.item(1, 3).setText("열차")
    table.item(1, 4).setText("용산")
    table.item(1, 5).setText("원주")
    assert table.mark_unclear() == 0 and table.evidence(2026)[1].goal == "원주"


def test_preview_marks_unclear_and_edits_in_place(qapp, tmp_path, isolated_home):
    """담당자 2026-11-10 "확인필요한 건은 어플내에서 증빙양식 미리보기 처럼 나오는데 확인이 필요한 부분을 직접 편집할 수 있게"."""
    from claim_downloader.ui.pages import travel as travel_page
    from claim_downloader.ui.travel_preview import TravelPreview
    folder = tmp_path / "출장비 지급(26.11.10. 원주)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(LABELED.replace("홍길동, 연구원 김철수", "홍길동"), encoding="utf-8")
    for name in ("홍길동_체류증빙 1110.png", "홍길동_체류증빙 1111.png", "홍길동_대중교통 증빙_1110_춘천-원주_8,400원.png",
                 "홍길동_대중교통 증빙 1112.png", "홍길동_하이패스 증빙 1110 3,100원.png"):
        _image(folder / name)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.load_folder(str(folder))
    page._set_fuel("홍길동", "휘발유")                 # 연료를 고른 사람만 자차 — ② 에서 고른다(담당자 2026-11-16)
    page._go("files")
    dialog = TravelPreview(page, page, make_text="이대로 만들기")
    flagged = dialog._flagged
    public = {e.path.name: e.ref for e in page.trip().public}
    assert flagged[public["홍길동_대중교통 증빙_1110_춘천-원주_8,400원.png"]] == ["이동편"]
    assert flagged[public["홍길동_대중교통 증빙 1112.png"]] == ["금액", "이동편", "출발지", "목적지"]
    assert set(flagged[("route", "홍길동")]) >= {"km", "지도 그림"}
    hits = {h.ref for h in dialog._hits}
    assert public["홍길동_대중교통 증빙 1112.png"] in hits and ("route", "홍길동") in hits          # 칸 · 이동경로 줄을 누를 수 있다
    assert dialog._selected and dialog.todo_list.count() == len(flagged)
    # 칠한 칸을 누르면 그 증빙의 값을 고치는 칸 — 고치면 증빙 표에 적고 다시 그린다
    dialog._select(public["홍길동_대중교통 증빙 1112.png"])
    fields = dialog._editor_fields
    fields["amount"].setText("3300")
    fields["mode"].setCurrentText("시외버스")
    fields["origin"].setText("원주")
    fields["goal"].setText("춘천")
    dialog._apply()
    row = public["홍길동_대중교통 증빙 1112.png"][1]
    table = page.tables["public"]
    assert [table.item(row, c).text() for c in (2, 3, 4, 5)] == ["3,300", "시외버스", "원주", "춘천"]
    assert public["홍길동_대중교통 증빙 1112.png"] not in dialog._flagged
    assert dialog._selected != public["홍길동_대중교통 증빙 1112.png"]                     # 다음 확인할 것으로 넘어간다
    # 이동경로 줄 — 구간 km · 연료
    dialog._select(("route", "홍길동"))
    kms = dialog._editor_fields["kms"]
    next(iter(kms.values())).setText("76")
    dialog._editor_fields["fuel"].setCurrentIndex(dialog._editor_fields["fuel"].findData("경유"))
    dialog._apply()
    assert page.trip().legs == [76.0] and page.trip().fuel == "경유"
    assert "km" not in dialog._flagged.get(("route", "홍길동"), [])
    dialog.close()


def test_page_puts_named_other_files_into_other_table(qapp, tmp_path, isolated_home):
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.11.10. 원주)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(LABELED, encoding="utf-8")
    for name in ("홍길동_체류증빙 1110.png", "김철수_체류증빙 1110.png", "홍길동_참가확인서.png", "김철수 교육 수료증.png"):
        _image(folder / name)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.load_folder(str(folder))
    table = page.tables["other"]
    rows = {table.item(r, 0).text(): (table.item(r, 2).text(), table.item(r, table.person_col).text()) for r in range(table.rowCount())}
    assert rows == {"김철수 교육 수료증.png": ("교육 수료증", "김철수"), "홍길동_참가확인서.png": ("참가확인서", "홍길동")}
    hong, kim = page.trips()
    assert [e.label for e in hong.other] == ["참가확인서"] and [e.label for e in kim.other] == ["교육 수료증"]
    assert model.pages(hong)[-1].head[0] == "* 기타 증빙"
    page.apply_edit(hong.other[0].ref, {"label": "학회 참가확인서"})
    assert page.trips()[0].other[0].label == "학회 참가확인서"


def test_route_check_turns_on_after_fuel_is_picked(qapp, tmp_path, isolated_home):
    """담당자 2026-11-10 "출발지경유지목적지와 연료를 확인했습니다. 이부분 체크하려고 하는데 체크가 안됩니다" — 설정에 연료가 없는 사람은
    ② 에서 연료를 고르는데, 고른 뒤에도 확인 칸이 꺼진 채('아직 빈 것: 연료')라 눌리지 않았다."""
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.10.20. 협의)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(GONGMUN, encoding="utf-8")
    for name in ("홍길동_체류 증빙.png", "홍길동_하이패스 증빙.png"):
        _image(folder / name)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    # 하이패스는 있는데 연료를 안 골랐으면 자차인지 모른다 — 연료(또는 해당없음)를 골라야 넘어간다(담당자 2026-11-16 "연료를 선택한 출장자만")
    assert page._drivers() == [] and page._undecided() == ["홍길동"] and page.goal_box.isHidden()
    assert page._car_missing() == ["연료"] and not page.route_ok.isEnabled() and "연료" in page.route_summary.text()
    assert not page.car_box.isHidden() and "해당없음" in page.car_note.text()
    box = page.fuel_boxes["홍길동"]
    box.setCurrentIndex(box.findData("휘발유"))
    assert page._drivers() == ["홍길동"] and page.route_ok.isEnabled() and "아직 빈 것" not in page.route_summary.text()
    page.route_ok.click()
    assert page.route_ok.isChecked() and page.info_next.isEnabled()
    # 연료를 다시 비우면 확인도 풀린다
    box.setCurrentIndex(0)
    assert not page.route_ok.isEnabled() and not page.route_ok.isChecked() and not page.info_next.isEnabled()


def test_origin_search_failure_does_not_ask_for_destination(qapp, tmp_path, isolated_home, monkeypatch):
    """담당자 2026-11-10 "목적지가 검색이 안된다고 하는데 둘다 검색이 됩니다" — 출발지부터 앱의 검색이 비어 왔는데 화면은 목적지를 물었다.
    이제 목적지 이름 탓이 아니면 ③ 에 남아 사람이 할 길([브라우저에서 직접] → [지금 화면 찍기])을 알린다."""
    from PySide6.QtWidgets import QMessageBox

    from claim_downloader import settings
    from claim_downloader.ui.pages import travel as travel_page
    told = []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: told.append(a[2]))
    settings.update(travel_fuels="홍길동=휘발유")
    folder = tmp_path / "출장비 지급(26.10.20. 협의)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(GONGMUN, encoding="utf-8")
    for name in ("홍길동_체류 증빙.png", "홍길동_하이패스 증빙.png"):
        _image(folder / name)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    page.route_ok.click()
    page.info_next.click()
    qapp.processEvents()
    assert page._stage == "files"
    key = ("홍길동", 0)
    page._routes[key].update(km=None, image="", status="")
    note = "출발지 '강원대학교 춘천캠퍼스' 를 네이버 지도에서 찾지 못했습니다 (검색 결과 없음)"
    page._on_routes([(key, navermap.RouteResult("강원대학교 춘천캠퍼스", "가나다라정보활용지원센터 (원주)", "가는 길", note=note))])
    assert page._stage == "files" and not page._needs_goal() and page.goal_box.isHidden()
    assert told and "[네이버 지도 창 열기]" in told[-1] and "[이 경로로 찍기 · 거리 넣기]" in told[-1] and note in told[-1]
    assert page._routes[key]["status"] == "못 찾음 — " + note


def test_folder_dialog_opens_in_the_travel_folder(qapp, tmp_path, isolated_home, monkeypatch):
    """담당자 2026-11-10 "…\\Desktop\\★★지출진행\\3. 출장비 및 프로그램참여지원비 — 출장비 폴더추가할 때는 바로 이폴더가 뜨도록" —
    바탕화면의 '…지출진행' 안 '…출장비…' 폴더(설정 travel_root 가 있으면 그것)에서 고르기 창이 열린다."""
    from PySide6.QtWidgets import QFileDialog

    from claim_downloader import settings
    from claim_downloader.ui.pages import travel as travel_page
    desk = tmp_path / "Desktop"
    root = desk / "★★지출진행" / "3. 출장비 및 프로그램참여지원비"
    (desk / "★★지출진행" / "2. 카드").mkdir(parents=True)
    root.mkdir(parents=True)
    assert model.trip_root("", [tmp_path / "없음", desk]) == str(root)
    assert model.trip_root(str(tmp_path), [desk]) == str(tmp_path)                 # 설정이 먼저
    assert model.trip_root(str(tmp_path / "지운 폴더"), [desk]) == str(root)       # 설정한 폴더가 없어졌으면 찾는다
    assert model.trip_root("", [tmp_path / "없음"]) == ""
    monkeypatch.setattr(travel_page.Path, "home", staticmethod(lambda: tmp_path))
    asked: list = []
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: asked.append(a[2]) or "")
    monkeypatch.setattr(travel_page.folder_picker, "pick_folders", lambda parent, title, start: asked.append(start) or [])
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.folder_edit.setText(str(tmp_path / "하던 폴더"))
    page._pick_folder()
    page._pick_parent()
    assert asked == [str(root), str(root)]
    settings.update(travel_root=str(desk))
    page._pick_folder()
    assert asked[-1] == str(desk)


def test_several_folders_one_after_another(qapp, tmp_path, isolated_home, monkeypatch):
    """담당자 2026-11-10 "여러 폴더를 선택할 수 있도록" — ① 에 폴더 여럿, 차례로 ② → ③ → ④, 만든 뒤 [다음 폴더]."""
    from PySide6.QtWidgets import QFileDialog

    from claim_downloader.ui.pages import travel as travel_page
    parent = tmp_path / "★완료"
    for name, day in (("출장비 지급(26.11.03. 삼척)", "1103"), ("출장비 지급(26.11.10. 원주)", "1110")):
        folder = parent / name
        folder.mkdir(parents=True)
        (folder / "국내 출장신청서.txt").write_text(TWO_FORMS, encoding="utf-8")
        _image(folder / f"홍길동_체류증빙 {day}.png")
    (parent / "빈 폴더").mkdir()
    assert model.looks_like_trip(parent / "출장비 지급(26.11.03. 삼척)") and not model.looks_like_trip(parent / "빈 폴더")
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: str(parent))
    page._pick_parent()
    assert page.folder_list.count() == 2 and "2개" in page.folder_note.text()
    assert page._stage == "folder" and page.start_button.text() == "2개 폴더 차례로 시작"
    page.start_button.click()
    first, second = (str(parent / n) for n in ("출장비 지급(26.11.03. 삼척)", "출장비 지급(26.11.10. 원주)"))
    assert page.folder_edit.text() == first and page.start_edit.date().toPython() == date(2026, 11, 3)   # 폴더 날짜로 그 출장
    assert "지금" in page.folder_list.item(0).text() and page.next_button.text() == "다음 폴더 — 출장비 지급(26.11.10. 원주)"
    page._go("files")
    monkeypatch.setattr(travel_page.TravelPreview, "exec", lambda self: travel_page.PREVIEW_MAKE)
    page._make()
    assert list(Path(first).glob("홍길동 출장증빙_26.11.03-04.pdf")) and page.folder_list.item(0).text().startswith("✓")
    assert "다음 폴더" in page.result_label.text()
    page.next_button.click()
    assert page.folder_edit.text() == second and page._stage == "review" and page.start_edit.date().toPython() == date(2026, 11, 10)
    page._go("files")
    page._make()
    assert list(Path(second).glob("홍길동 출장증빙_26.11.10-12.pdf")) and page.next_button.isHidden()
    page._go("folder")
    assert page.start_button.text() == "모두 만들었습니다" and not page.start_button.isEnabled()


STRUCTURE = """════ 화면 구조 3번째 ════
창 1 — 출장명령부(국내)교통비
  프레임 0: https://knu-icf.kangwon.ac.kr/rcomm_0027_07.act
<input radio>  #TRIP_CHANGE  name=TRIP_CHANGE  값: 1  라벨: 자차
<select>  #TRIP_FUEL  name=TRIP_FUEL  라벨: 연비/전비/수소  값: 수소  보기: 연비/전비/수소 | 휘발유 | 경유 | LPG | 전기 | 수소  [비활성]
<select>  #TRIP_GRAD  name=TRIP_GRAD  보기: 연비/전비/수소 | 휘발유 | 경유
<select>  #CAR_USE  name=CAR_USE  보기: 선택 | 하중이 무거운 수하물을 운송해야 하는 경우
"""


def test_fuel_options_come_from_erp_structure_record(isolated_home):
    """담당자 2026-11-10 "연료는 erp에서 출장 교통비 세부내역 작성할 때 연비/전비/수소에 있는 항목 중에 선택 … 화면구조저장 … 기록 찾아서"."""
    from claim_downloader import settings
    from claim_downloader.travel import fuels
    assert fuels.from_text(STRUCTURE) == ["휘발유", "경유", "LPG", "전기", "수소"]            # 안내 글 '연비/전비/수소' 는 보기가 아니다
    assert fuels.from_text("<select>  #X  라벨: 연비/전비/수소  보기: 선택 | 하이브리드 | 수소") == ["하이브리드", "수소"]
    assert fuels.from_text("<select>  #CAR_USE  보기: 선택 | 무거운 짐") == []
    options, source = fuels.options()
    assert options == list(model.FUELS) and "찾지 못해" in source                      # 기록이 없으면 기본 보기
    settings.data_dir().mkdir(parents=True, exist_ok=True)
    settings.structure_book_path().write_text(STRUCTURE, encoding="utf-8")
    options, source = fuels.options()
    assert options == ["휘발유", "경유", "LPG", "전기", "수소"] and "_화면구조_모음.txt" in source
    settings.structure_book_path().unlink()                                          # 모음이 새로 시작해도 남겨 둔 보기로
    assert fuels.options()[0] == ["휘발유", "경유", "LPG", "전기", "수소"] and settings.load().travel_fuel_options


def test_fuel_box_shows_whole_option_text(qapp):
    """설정의 연료 칸이 '…' 로만 보이던 것(담당자 2026-11-10 그림) — 칸 · 펼친 목록 폭을 글자만큼."""
    from claim_downloader.ui.travel_fuel_card import fuel_box
    box = fuel_box(["휘발유", "경유", "전기(전비)"], "경유")
    assert box.currentData() == "경유" and box.count() == 4
    width = box.fontMetrics().horizontalAdvance("전기(전비)")
    assert box.view().minimumWidth() >= width and box.sizeHint().width() >= width


def test_settings_fuel_card(qapp, isolated_home):
    from claim_downloader import settings
    from claim_downloader.ui.travel_fuel_card import TravelFuelCard
    settings.update(travel_fuels="홍길동=휘발유")
    card = TravelFuelCard()
    assert card.fuels() == {"홍길동": "휘발유"}
    card._add_row("김철수", "")
    card.table.cellWidget(1, 1).setCurrentIndex(card.table.cellWidget(1, 1).findData("경유"))
    assert model.parse_fuels(settings.load().travel_fuels) == {"홍길동": "휘발유", "김철수": "경유"}


def test_stay_receipt_must_be_in_the_destination_city(tmp_path):
    """담당자 2026-11-10 "체류증빙은 영수증 가맹점의 주소지와 출장 목적지가 같아야" · "강원도 원주시 인터불고호텔이 출장지이면
    체류증빙은 강원도 원주시 내 영수증이면 됩니다" — 시 · 군까지만 견준다."""
    day = date(2026, 10, 20)

    def stub(path: Path) -> Path:          # 그림 내용은 보지 않는다 — CI 에는 PySide6 가 없다
        path.write_bytes(b"\x89PNG\r\n\x1a\n")
        return path
    assert model.region_of("강원도 원주시 인터불고호텔") == "원주" and model.region_of("가나다라정보활용지원센터 (원주)") == "원주"
    assert model.region_of("연세대학교 원주캠퍼스") == "원주" and model.region_of("강원 춘천시 강원대학길 1") == "춘천"
    assert model.shop_region_of("상호: 원주식당\n주소: 강원 원주시 혁신로 19\n합계 9,000원") == "원주"
    same = model.Evidence(stub(tmp_path / "홍길동_체류증빙_원주.png"), day)
    other = model.Evidence(stub(tmp_path / "홍길동_체류증빙 강릉.png"), day)
    unread = model.Evidence(stub(tmp_path / "홍길동_체류증빙.png"), day)
    for ev in (same, other, unread):
        ev.shop_region = model.guess(ev.path, 2026, stay=True).shop_region
    assert (same.shop_region, other.shop_region, unread.shop_region) == ("원주", "강릉", "")
    trip = model.Trip(name="홍길동", start=day, end=day, destination="강원도 원주시 인터불고호텔", stay=[same, other, unread])
    assert model.stay_regions(trip, same) == ["원주"]
    assert model.unclear(trip, model.STAY, same) == []
    assert model.unclear(trip, model.STAY, other) == ["가맹점 지역(다름)"]
    assert model.unclear(trip, model.STAY, unread) == ["가맹점 지역"]
    assert any("강릉" in p and "원주" in p for p in model.problems(trip))
    review = model.review(trip)
    assert any("다른 시 · 군" in r for r in review) and any("1건 — 영수증 가맹점이 원주 안인지" in r for r in review)
    # 출장지 글에 시 · 군이 없으면 네이버에서 찾은 주소의 시 · 군으로
    trip.destination = "가나다라 연구소"
    assert model.stay_regions(trip, same) == [] and not model.unclear(trip, model.STAY, unread)
    trip.place_regions = {"가나다라 연구소": "원주"}
    assert model.stay_regions(trip, same) == ["원주"] and model.unclear(trip, model.STAY, other) == ["가맹점 지역(다름)"]


def test_bar_drops_star_and_empty_right_cell():
    """담당자 2026-11-10 — 체류 증빙 머리 줄 오른쪽은 들어갈 것이 없어 칸 나누기가 필요 없다 · 엑셀식 '*' 대신 앱 디자인으로."""
    pytest.importorskip("PySide6")
    from claim_downloader.travel import render
    assert render._bar_cells(["* 체류 증빙", ""]) == ["체류 증빙"]
    assert render._bar_cells(["* 교통비 증빙 (자차)", "연료 경유", "8,200원"]) == ["교통비 증빙 (자차)", "연료 경유", "8,200원"]
    assert render._bar_cells(["2026년 10월 20일", "", "하이패스 8,200원"]) == ["2026년 10월 20일", "", "하이패스 8,200원"]


def test_step_five_preview_in_the_page(qapp, tmp_path, isolated_home):
    """담당자 2026-11-10 "5단계로 미리보기를 넣어주세요" — ③ 증빙 확인 · ④ 만들기 아래 ⑤ 에 PDF 와 같은 쪽, 눌러서 고친다."""
    from claim_downloader import settings
    from claim_downloader.ui.pages import travel as travel_page
    settings.update(travel_fuels="홍길동=휘발유")
    folder = tmp_path / "출장비 지급(26.10.20. 협의)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(GONGMUN, encoding="utf-8")
    for name in ("홍길동_체류 증빙.png", "홍길동_하이패스 증빙 4,100원.png"):
        _image(folder / name)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    assert page.step_preview.isHidden()                      # ② 에서는 아직
    page.route_ok.click()
    page.info_next.click()
    qapp.processEvents()
    assert page._stage == "files" and not page.step_preview.isHidden()
    page._refresh_preview()
    panel = page.preview_panel
    assert panel._views and panel.todo_list.count() >= 1
    stay = next(ev for ev in page.tables["stay"].evidence(2026))
    assert "가맹점 지역" in panel._flagged.get(stay.ref, [])          # 출장지는 원주 — 그림 영수증이라 앱이 못 읽음
    panel._select(stay.ref)
    panel._editor_fields["shop_region"].setText("원주")
    panel._apply()
    assert page.tables["stay"].item(0, travel_page.SHOP_COL).text() == "원주"
    assert not any(f.startswith("가맹점") for f in panel._flagged.get(stay.ref, []))


def test_preview_dates_typed_as_digits_and_zoom(qapp, tmp_path, isolated_home):
    """담당자 2026-11-10 "5단계에서 일자 20261020 이렇게 입력해도 2026-10-20으로" · "미리보기가 너무 확대되어 있습니다 … 확대 축소 화면을
    이미지 보는 것 처럼" — 숫자만 적은 일자도 읽고, 미리 보기는 처음에 한 쪽이 다 보이게(쪽 맞춤), [−] [+] · Ctrl+휠 · 폭 맞춤."""
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent

    from claim_downloader import settings
    from claim_downloader.ui import travel_preview
    from claim_downloader.ui.pages import travel as travel_page
    assert model.guess_day("20261020", 2026) == date(2026, 10, 20) and model.guess_day("20261340", 2026) is None
    assert model.guess_day("승인 20261399 일자 2026.10.21", 2026) == date(2026, 10, 21)
    settings.update(travel_fuels="홍길동=휘발유")
    folder = tmp_path / "출장비 지급(26.10.20. 협의)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(GONGMUN, encoding="utf-8")
    _image(folder / "홍길동_하이패스 증빙.png")
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.resize(1400, 1000)
    page.show()
    page.load_folder(str(folder))
    page.route_ok.click()
    page.info_next.click()
    qapp.processEvents()
    page._refresh_preview()
    panel = page.preview_panel
    hipass = next(iter(page.tables["toll"].evidence(2026)))
    panel._select(hipass.ref)
    panel._editor_fields["day"].setText("20261020")
    panel._apply()
    assert page.tables["toll"].item(0, 1).text() == "2026-10-20"
    page.tables["toll"].item(0, 1).setText("20261021")                       # ③ 표에 바로 적어도
    assert page.tables["toll"].item(0, 1).text() == "2026-10-21"
    # 금액 칸은 엑셀처럼 셈도(담당자 2026-11-10 "더하기 빼기 나누기 정도는 금액 칸에서")
    panel._select(hipass.ref)
    panel._editor_fields["amount"].setText("4100+4100")
    panel._apply()
    assert page.tables["toll"].item(0, 2).text() == "8,200"
    page.tables["toll"].item(0, 2).setText("=(10000-1800)/2")
    assert page.tables["toll"].item(0, 2).text() == "4,100"
    assert model.amount_of("4,100×2원") == 8200 and model.amount_of("7/0") is None and model.amount_of("4,100원(카드)") == 4100
    # 미리 보기 · 고치기(④) 다음에 PDF 만들기(⑤) — 만들기가 마지막 단계(담당자 "4단계와 5단계 스위치")
    qapp.processEvents()
    assert page.step_preview.y() < page.step_make.y()
    # 처음은 쪽 맞춤 — 한 쪽이 미리 보기 칸 높이 안에
    panel.resize(1100, 760)
    qapp.processEvents()
    panel._fit_pages()
    view = panel._views[0]
    assert view.height() <= panel.scroll.viewport().height() and panel.zoom_label.text().endswith("%")
    small = view.width()
    panel.zoom_step(1)
    assert view.width() > small and panel._zoom_mode == travel_preview.FREE
    bigger = view.width()
    wheel = QWheelEvent(QPointF(20, 20), QPointF(20, 20), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.ControlModifier,
                        Qt.NoScrollPhase, False)
    qapp.sendEvent(panel.scroll.viewport(), wheel)                          # Ctrl+휠 아래 = 축소
    assert view.width() < bigger
    panel.set_zoom(travel_preview.FIT_WIDTH)
    assert abs(view.width() - (panel.scroll.viewport().width() - 6)) <= 20
    panel.set_zoom(travel_preview.FIT_PAGE)
    assert view.width() == small


CAPTCHA_PAGE = """<!doctype html><html><body><div id="list">검색 중</div><script>
const q = decodeURIComponent(location.pathname.split('/p/search/')[1] || '');
fetch('/p/api/ads/brand-marker').then(r => r.json());
function search() {
  fetch('/p/api/mockgraphql?q=' + encodeURIComponent(q)).then(r => r.json()).then(j => {
    if (j.result && j.result.ncaptcha) { document.getElementById('list').textContent = '보안문자'; setTimeout(search, 400); }
    else document.getElementById('list').textContent = 'ok';
  });
}
search();
</script></body></html>"""


def test_naver_captcha_waits_for_the_person(browser_page, tmp_path, monkeypatch, fast_naver):
    """2026-11-10 담당자 PC — 네이버가 자동 검색에 보안문자(ncaptcha)를 요구했다. 앱은 풀거나 피하지 않고, 앱 브라우저 창에서 사람이 풀 때까지 기다린다.
    여기서는 보안문자 답이 한 번 온 뒤 (사람이 풀어) 화면이 다시 검색하면 곳이 온다."""
    from urllib.parse import parse_qs, urlparse
    page = browser_page
    places = {"원주시청": {"id": "1", "name": "원주시청", "x": "127.92", "y": "37.34", "roadAddress": "강원 원주시 시청로 1"}}
    asked: dict = {}
    captcha = {"result": {"place": None, "ncaptcha": {"uuid": "x", "ip": "x", "confirmRules": [], "timestamp": 1}}}

    def handle(route):
        url = route.request.url
        if "/p/api/ads/brand-marker" in url:
            # 2026-11-10 담당자 PC — 지도 화면이 함께 받는 주변 가게 표시. 앱이 이것을 검색 결과로 집어 '포랑 춘천점' → '호담' 길을 찾았다
            route.fulfill(status=200, content_type="application/json; charset=utf-8", body=json.dumps(
                {"markers": [{"id": "1821854896", "name": "포랑 춘천점", "x": "127.7417", "y": "37.8747"},
                             {"id": "123", "name": "호담", "x": "127.7404", "y": "37.8751"}]}))
        elif "/p/api/mockgraphql" in url:
            query = parse_qs(urlparse(url).query)["q"][0]
            asked[query] = asked.get(query, 0) + 1
            body = captcha if asked[query] == 1 else {"data": {"items": [places[query]] if query in places else []}}
            route.fulfill(status=200, content_type="application/json; charset=utf-8", body=json.dumps(body))
        elif "/p/search/" in url:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=CAPTCHA_PAGE)
        else:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=MOCK_PAGE)
    page.route("https://map.naver.com/**", handle)
    logs: list = []
    known: dict = {}
    navermap.remember(known, "강원대학교 춘천캠퍼스", navermap.Place("강원대학교 춘천캠퍼스", 127.7445, 37.8690, "11591476"))
    result = navermap.find_route(page, "강원대학교 춘천캠퍼스", "원주시청", tmp_path / "a.png", logs.append,
                                 wait=lambda s: page.wait_for_timeout(int(s * 300)), label="가는 길", known=known)
    assert result.ok and result.km == 76, result.lines()
    assert "1821854896" not in page.url and "%ED%98%B8%EB%8B%B4" not in page.url      # 주변 가게(포랑 춘천점 · 호담)를 고르지 않았다
    assert "11591476" in page.url
    assert any(navermap.CAPTCHA_NOTE in line for line in logs)                       # 사람에게 알렸다
    assert known[navermap.norm("원주시청")]["address"] == "강원 원주시 시청로 1"
    # 2분 안에 풀지 않으면 그 곳만 그만두고 다른 검색어로 되풀이하지 않는다(목적지를 묻지 않는다 — 곳 이름 탓이 아니므로)
    monkeypatch.setattr(navermap, "CAPTCHA_POLLS", 6)
    asked.clear()
    page.unroute("https://map.naver.com/**")

    def always_captcha(route):
        url = route.request.url
        if "/p/api/" in url:
            route.fulfill(status=200, content_type="application/json; charset=utf-8", body=json.dumps(captcha))
        elif "/p/search/" in url:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=CAPTCHA_PAGE)
        else:
            route.fulfill(status=200, content_type="text/html; charset=utf-8", body=MOCK_PAGE)
    page.route("https://map.naver.com/**", always_captcha)
    stuck = navermap.find_route(page, "강원 가명정보 (원주)", "원주시청", tmp_path / "b.png", logs.append,
                                wait=lambda s: page.wait_for_timeout(int(s * 300)), known={})
    assert not stuck.ok and stuck.need_place == "" and navermap.CAPTCHA_NOTE in stuck.note
    assert sum("검색 '" in step for step in stuck.steps) == 1


def test_route_km_reads_meters_and_divider():
    """2026-11-10 담당자 그림 — 새 네이버 길찾기는 '2분 | 540m' 꼴(칸막이 · 가까우면 m)."""
    assert model.route_km("1 실시간 추천 2분 | 540m 택시비 4,600원") == pytest.approx(0.54)
    assert model.route_km("실시간 추천 1시간 8분 | 79km 거리우선 1시간 10분 | 76km") == 76


def test_places_from_directions_url_with_encoded_commas():
    """2026-11-10 담당자가 앱 브라우저에서 띄운 길찾기(82km)를 찍었는데 곳을 못 배웠다 — 주소의 쉼표가 %2C 로 적힌 꼴도 읽는다."""
    start = navermap.Place("강원대학교 춘천캠퍼스", 127.7445, 37.8690, "11591476")
    goal = navermap.Place("강원 가명정보 활용지원센터", 127.955, 37.326, "2008011046")
    url = navermap.directions_url(start, goal).replace(",", "%2C")
    assert [p.id for p in navermap.places_from_url(url)] == ["11591476", "2008011046"]


def test_remembered_places_drop_wrong_picks_but_keep_found_destinations(isolated_home):
    """2026-11-10 — 앞 판이 주변 가게('포랑 춘천점' · '호담')를 잘못 집어 기억했을 수 있다: 이름이 다르고 이 판이 찾은 표시가 없는 기억은 버린다.
    목적지는 신청서 이름과 네이버 이름이 거의 다르므로(담당자) 이 판이 검색으로 찾은 곳은 이름이 달라도 쓴다."""
    import json as _json

    from claim_downloader import session, settings
    bad = {navermap.norm("강원대학교 춘천캠퍼스"): {"name": "포랑 춘천점", "x": 127.74, "y": 37.87, "id": "1", "address": ""},
           navermap.norm("강원가명정보활용지원센터 (원주)"): {"name": "호담", "x": 127.74, "y": 37.87, "id": "2", "address": ""}}
    known: dict = {}
    navermap.remember(known, "인터불고 원주", navermap.Place("호텔인터불고 원주", 127.95, 37.33, "9"))
    settings.update(travel_places=_json.dumps({**bad, **known}, ensure_ascii=False))
    kept = session.ErpSession._known_places()
    assert navermap.norm("강원대학교 춘천캠퍼스") not in kept and navermap.norm("강원가명정보활용지원센터 (원주)") not in kept
    assert kept[navermap.norm("인터불고 원주")]["name"] == "호텔인터불고 원주"
    place, _, steps = navermap.search_place(None, "인터불고 원주", known=kept)
    assert place.id == "9" and "전에 찾은 곳" in steps[0]
    assert navermap.search_place(None, "강원가명정보활용지원센터 (원주)", known=bad)[0] is None


def test_confirm_mode_opens_route_and_waits_then_capture_picks_shortest(browser_page, tmp_path, fast_naver):
    """담당자 2026-11-10 "네이버 브라우저 열어서 경로 검색하고 사용자가 목적지를 확인하거나 틀리면 재설정해가지고 그 상태를 어플에서
    캡쳐하고 이동거리를 자동입력" — 앱은 길찾기를 띄워 두고(찍지 않음) 기다리고, [이 경로로 찍기] 가 '거리우선' 을 골라 찍고 km 를 읽는다."""
    page = browser_page
    _naver_world(page, {"연세대학교 원주캠퍼스": [{"id": "11622019", "name": "연세대학교 미래캠퍼스", "x": "127.9030", "y": "37.2777"}],
                        "@ids": [CAMPUS]}, [])
    logs: list = []
    shot = tmp_path / "가는 길.png"
    pending = navermap.find_route(page, "강원대학교 춘천캠퍼스", "연세대학교 원주캠퍼스", shot, logs.append,
                                  wait=lambda s: page.wait_for_timeout(int(s * 300)), label="가는 길", confirm=True)
    assert pending.pending and not pending.ok and not shot.exists()                 # 찍지 않고 기다린다
    assert "/-/car" in page.url and "11622019" in page.url and navermap.CONFIRM_NOTE == pending.note
    assert page.evaluate("document.body.dataset.picked") == "1"                    # '거리우선' 을 골라 둔다
    assert page.evaluate("!!document.getElementById('detail')")                     # 세부 경로 창이 지도를 가린 채
    # 사람이 확인한 뒤 [이 경로로 찍기] — 지도를 가리는 세부 경로 창은 찍는 동안만 숨기고 되돌린다(담당자 2026-11-10)
    got = navermap.capture(page, shot, "가는 길", wait=lambda s: page.wait_for_timeout(int(s * 300)))
    assert got.ok and got.km == 76 and shot.exists()
    assert page.evaluate("window.vislog") == ["hidden", "visible"], page.evaluate("window.vislog")
    assert page.evaluate("document.getElementById('detail').style.visibility") == ""
    assert page.evaluate("getComputedStyle(document.getElementById('map')).visibility") == "visible"   # 지도는 숨기지 않는다
    assert any("세부 경로 창을 숨기고" in step for step in got.steps)
    # 사람이 세부 창을 닫고 다른 경로를 보고 있었으면 '거리우선' 을 다시 골라 찍는다
    page.evaluate("document.getElementById('detail').remove(); document.body.dataset.picked = ''")
    got = navermap.capture(page, shot, "가는 길", wait=lambda s: page.wait_for_timeout(int(s * 300)))
    assert got.ok and got.km == 76 and page.evaluate("document.body.dataset.picked") == "1"
    assert [p.id for p in got.places] == ["11591476", "11622019"] and got.goal == "연세대학교 미래캠퍼스"
    # 목적지를 못 찾으면 출발지만 넣어 띄우고 사람이 그 창에서 목적지를 넣는다 — ② 로 되돌려 묻지 않는다
    missing = navermap.find_route(page, "강원대학교 춘천캠퍼스", "없는 곳", tmp_path / "x.png", logs.append,
                                  wait=lambda s: page.wait_for_timeout(int(s * 300)), label="가는 길", confirm=True)
    assert missing.pending and missing.need_place == "" and "목적지를 찾지 못했습니다" in missing.note
    assert page.url.split("?")[0].endswith("/-/-/car") and "11591476" in page.url


def test_page_waits_for_confirmation_then_continues(qapp, tmp_path, isolated_home):
    """확인 기다리는 구간은 안내 줄을 띄우고, [이 경로로 찍기 · 거리 넣기] 는 그 구간에 찍는다 — 찍으면 다음 구간을 이어 띄운다."""
    from claim_downloader import settings
    from claim_downloader.ui.pages import travel as travel_page
    settings.update(travel_fuels="홍길동=경유")
    folder = tmp_path / "출장비 지급(26.10.20. 협의)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(GONGMUN, encoding="utf-8")
    for name in ("홍길동_체류 증빙.png", "홍길동_하이패스 증빙.png"):
        _image(folder / name)
    worker = FakeWorker(tmp_path)
    captured = []
    worker.capture_route = lambda folder, label, key, owner="travel", shot="": captured.append((key, label, shot))
    page = travel_page.TravelPage(worker=worker)
    page.show()
    page.load_folder(str(folder))
    page._add_via("원주시청")                                        # 구간 셋 — 한 구간씩 확인
    page.route_ok.click()
    page.info_next.click()
    qapp.processEvents()
    first, second = sorted(page._routes)[:2]
    for key in page._routes:
        page._routes[key].update(km=None, image="", status="")
    page._searching.update(page._routes)
    page._on_routes([(first, navermap.RouteResult("강원대학교 춘천캠퍼스", "원주시청", "구간 1", pending=True, note=navermap.CONFIRM_NOTE)),
                     (second, navermap.RouteResult("원주시청", "x", "구간 2", deferred=True))])
    assert page._pending_route == first and not page.route_notice.isHidden() and "[이 경로로 찍기]" in page.route_notice.text()
    assert page._routes[first]["status"].startswith("확인 기다림") and page._routes[second]["status"] == "차례 기다림"
    assert not page._searching & {first, second}
    page.route_shoot.click()                                           # 표에서 줄을 고르지 않아도 기다리는 구간에
    assert [key for key, _label, _shot in captured] == [first]
    # 기록에 남는 이름표는 '출장자 N …', 출장자 이름은 지도 그림 파일 이름에만(28절)
    assert captured[0][1].startswith("출장자 1 ") and "홍길동" not in captured[0][1] and captured[0][2].startswith("홍길동 ")
    calls_before = len(worker.calls)
    page._on_routes([(first, navermap.RouteResult("강원대학교 춘천캠퍼스", "원주시청", "구간 1", km=82.0, image=str(_image(tmp_path / "m.png")), ok=True))])
    qapp.processEvents()
    assert page._routes[first]["km"] == 82.0 and page._pending_route is None and page.route_notice.isHidden()
    assert len(worker.calls) == calls_before + 1                       # 다음 구간을 이어 띄운다


def test_capture_in_the_app_browser_is_wide_and_leaves_the_window_as_it_was(tmp_path):
    """앱 브라우저는 창 크기를 따르는 화면(no_viewport)이다 — 좁은 창이어도 찍는 동안만 1600×900 으로 흉내 내고(CDP) 끝나면 창 크기로 되돌린다
    (담당자 2026-11-11 "지도 경로가 잘렸습니다 … 이게 보통 가로로 긴 이미지인데")."""
    sync_api = pytest.importorskip("playwright.sync_api")
    import os
    pw = None
    try:
        pw = sync_api.sync_playwright().start()
        path = "/opt/pw-browsers/chromium"
        browser = pw.chromium.launch(executable_path=path if os.path.exists(path) else None)
    except Exception as exc:  # noqa: BLE001 — 브라우저가 없는 곳
        if pw is not None:
            pw.stop()   # 멈추지 않고 건너뛰면 뒤 Playwright 테스트가 'asyncio 루프 안' 오류로 실패한다(CI)
        pytest.skip(str(exc))
    try:
        page = browser.new_context(no_viewport=True).new_page()
        page.set_content("<body style='margin:0;background:#e8efe4'><div style='width:100vw;height:100vh'></div></body>")
        before = page.evaluate("[innerWidth, innerHeight]")
        out = tmp_path / "shot.png"
        navermap.screenshot_clear(page, out, wait=lambda s: page.wait_for_timeout(int(s * 100)))
        assert _png_size(out) == navermap.CAPTURE_SIZE
        assert page.evaluate("[innerWidth, innerHeight]") == before
    finally:
        browser.close()
        pw.stop()


def _png_size(path) -> tuple[int, int]:
    """PNG 머리(IHDR)의 폭 · 높이 — PySide6 없는 곳(CI)에서도."""
    import struct
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def _read_stay(day: str) -> dict:
    """AI 가 체류 영수증 한 장을 읽은 꼴 — 일자(못 읽으면 빈 글) · 가맹점 주소."""
    return {"receipts": [{"date": day, "amount": 9000, "mode": "", "origin": "", "goal": "", "address": "부산 해운대구 가나로 1",
                          "approvalNo": "", "nights": None}]}


def test_stay_number_is_only_a_file_number(qapp, tmp_path):
    """체류 증빙 파일 이름 끝의 번호('체류 증빙1' · '2' …)는 증빙을 가르는 번호일 뿐 일자가 아니다 — 담당자 2026-11-26 "1,2,3 이렇게 숫자를
    붙인다고 했는데 이 규칙은 없애주세요. 증빙을 1,2,3으로 구분하는거고 일자랑은 상관없으니 영수증에 적힌 일자를 확인해주세요"(2026-11-16 ~ 11-26 에는
    출장 N일째로 적었다). 일자는 영수증에서(PDF 글자 · AI) — 번호 차례와 일자 차례가 달라도 그대로. 번호는 같은 영수증의 두 파일 중 남길 것을 고를 때만."""
    from claim_downloader.travel import ai_read
    from claim_downloader.ui.pages import travel as travel_page
    assert [model.stay_order(s) for s in ("홍길동_체류 증빙1", "체류증빙_2", "체류 증빙(3)", "체류 증빙 4", "체류1")] == [1, 2, 3, 4, 1]
    assert [model.stay_order(s) for s in ("홍길동_체류 증빙", "체류 증빙 1029", "체류 증빙_10.29", "체류증빙0", "체류 증빙1 영수증사진")] == [
        None, None, None, None, None]
    assert not hasattr(model, "order_day")
    table = travel_page.EvidenceTable(model.STAY)
    table.period_of = lambda person: (date(2026, 10, 29), date(2026, 10, 31))
    files = [_image(tmp_path / "홍길동_체류 증빙1.png"), _image(tmp_path / "홍길동_체류 증빙2.png"), _image(tmp_path / "홍길동_체류 증빙3.png")]
    table.add_files(files, 2026)
    assert table.apply_dates() == 0 and [table.item(r, 1).text() for r in range(3)] == ["", "", ""]   # 번호로 일자를 적지 않는다
    assert table.ai_wanted() == files                                   # 영수증에서 읽는다
    for path, day in zip(files, ("2026-10-31", "2026-10-29", "")):
        table.apply_ai(path, ai_read.summary(model.STAY, _read_stay(day)))
    table.apply_dates()
    assert [table.item(r, 1).text() for r in range(3)] == ["2026-10-31", "2026-10-29", ""]          # 영수증에 적힌 날 · 못 읽으면 빈 칸
    trip = model.Trip(name="홍길동", start=date(2026, 10, 29), end=date(2026, 10, 31), destination="부산", stay=table.evidence(2026))
    assert "일자" in model.unclear(trip, model.STAY, trip.stay[2]) and "일자" not in model.unclear(trip, model.STAY, trip.stay[0])
    root = Path("/x/출장")
    assert model.shown_name(root / "이전" / "a.pdf", root) == "이전/a.pdf" and model.shown_name(root / "a.pdf", root) == "a.pdf"


def test_header_words_are_not_the_place():
    """2026-11-16 담당자 미리 보기에 출장지 '대상여부' — 머리 줄 '출장지' 오른쪽 칸 '여비지급 대상여부' 를 출장지로 읽었다.
    사람이 여럿인 표에서는 다음 사람 줄의 소속도 출장지에 붙었다."""
    row = ("데이터보안·활\n용혁신융합대학\n사업단\n연구원 {name}\n학술대회 참가\n2026.10.29. (목) 09:00 가나다컨벤션\n(부산)\n예~\n"
           "2026.10.30. (금) 18:00\n")
    body = "".join(row.format(name=n) for n in ("홍길동", "김철수", "이영희")) + "출장목적 학회참가\n"
    for head in ("소속 직급 성명 출장내용 출장기간 출장지\n여비지급\n대상여부\n",
                 "소속 직급 성명 출장내용 출장기간\n출장지 여비지급\n대상여부\n",
                 "소속 직급 성명 출장내용 출장기간\n출장지\n여비지급\n대상여부\n",
                 "소속 직급 성명 출장내용 출장기간 출장지 여비지급\n대상여부\n"):
        app = application.parse_text("다음과 같이 출장을 명함\n" + head + body)
        assert app.places == ["가나다컨벤션 (부산)"], head
        assert app.travelers == ["홍길동", "김철수", "이영희"] and (app.start, app.end) == (date(2026, 10, 29), date(2026, 10, 30))
    assert application.clean_place("여비지급 대상여부") == [] and application.clean_place("벡스코 대상여부") == ["벡스코"]


def test_same_receipt_twice_and_folder_changes(qapp, tmp_path, isolated_home):
    """담당자 2026-11-16 "체류증빙이 2개가 있고 다 다른데 미리보기에서 체류증빙1만 2번 들어가있음" — 같은 날의 체류 증빙 둘(같은 영수증을
    PDF 와 그림으로)은 알리고, 폴더에서 파일을 지우거나 고치면 앱으로 돌아올 때 맞춘다(그대로인 파일의 고친 값은 둔다)."""
    from PySide6.QtCore import QDate

    from claim_downloader.travel import render
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.10.29. 부산)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(
        "출장자 연구원 홍길동\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 30.(금)\n출장지 부산 가나다컨벤션\n", encoding="utf-8")
    one, two = _image(folder / "홍길동_체류 증빙1.png"), _image(folder / "홍길동_체류 증빙2.png")
    old = _image(folder / "홍길동_체류 증빙 1029.png")                 # 같은 영수증을 먼저 둔 것
    (folder / "원본").mkdir()
    sub = _image(folder / "원본" / "홍길동_체류 증빙3.png")
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    page._go("files")
    stay = page.tables["stay"]
    days = {p.name: stay.item(r, 1).text() for r, p in enumerate(stay.paths)}
    assert days == {"홍길동_체류 증빙1.png": "", "홍길동_체류 증빙2.png": "",
                    "홍길동_체류 증빙 1029.png": "2026-10-29", "홍길동_체류 증빙3.png": ""}      # 이름 끝 번호는 일자가 아니다 — 영수증에서
    stay.item(stay.paths.index(one), 1).setText("2026-10-29")              # 영수증을 보고 적은 일자(AI 가 읽은 것과 같은 자리)
    stay.item(stay.paths.index(two), 1).setText("2026-10-30")
    trip = page.trips()[0]
    same = [r for r in model.review(trip) if "같은 날" in r]
    assert len(same) == 1 and "홍길동_체류 증빙1.png" in same[0] and "홍길동_체류 증빙 1029.png" in same[0]
    assert any(where.endswith("원본/홍길동_체류 증빙3.png") for _ref, where, _text in model.checks(trip, page._root()))
    # 기간을 고쳐도 영수증의 일자는 그대로(번호로 일자를 셈하지 않는다)
    row2 = stay.paths.index(two)
    stay.item(row2, 1).setText("2026-10-31")
    page.start_edit.setDate(QDate(2026, 10, 28))
    days = {p.name: stay.item(r, 1).text() for r, p in enumerate(stay.paths)}
    assert days["홍길동_체류 증빙1.png"] == "2026-10-29" and days["홍길동_체류 증빙2.png"] == "2026-10-31"
    page.start_edit.setDate(QDate(2026, 10, 29))
    # 폴더에서 옛 파일을 지우고 이전 폴더 것도 지웠다 — 앱으로 돌아오면 맞춘다(바뀐 것이 없으면 아무것도 안 함)
    assert page._rescan(quiet=True) is False
    page.preview_panel._cache[old] = "옛 그림"
    old.unlink()
    sub.unlink()
    assert page._rescan(quiet=True) is True
    assert sorted(p.name for p in stay.paths) == ["홍길동_체류 증빙1.png", "홍길동_체류 증빙2.png"]
    assert stay.item(stay.paths.index(two), 1).text() == "2026-10-31" and old not in page.preview_panel._cache
    assert not [r for r in model.review(page.trips()[0]) if "같은 날" in r]
    # 고친 파일은 다시 읽는다(사람이 고친 값은 그 파일이 바뀌었으니 새로)
    import os
    os.utime(two, ns=(two.stat().st_atime_ns, two.stat().st_mtime_ns + 5_000_000_000))
    assert page._rescan(quiet=True) is True
    assert stay.item(stay.paths.index(two), 1).text() == ""                # 새로 읽음 — 일자는 영수증에서 다시(이름 끝 번호로 채우지 않음)
    # 미리 보기는 지운 파일의 옛 그림을 쓰지 않는다
    cache = {old: [object()]}
    cells = render._cells(model.Block([old, one]), cache, {})
    assert cells[0].image is None and "없는 파일" in cells[0].caption and old not in cache


def _receipt_pdf(path: Path, lines: list[str]) -> Path:
    """글자가 든 영수증 PDF(카드 승인전표 꼴) — pypdf 가 글자를 읽는다."""
    from PySide6.QtGui import QFont, QPainter, QPdfWriter
    writer = QPdfWriter(str(path))
    writer.setResolution(150)
    painter = QPainter(writer)
    painter.setFont(QFont("Pretendard", 10))
    for i, line in enumerate(lines):
        painter.drawText(80, 120 + i * 60, line)
    painter.end()
    return path


def test_ai_read_clean_and_summary():
    """담당자 2026-11-16 KTX 영수증 "결제금액 및 일자, 이동편, 출발지 목적지 정보 다있음" — 그림 영수증은 AI 로 읽어 빈 칸만 채운다."""
    from claim_downloader.travel import ai_read
    files = ["/x/홍길동_대중교통 증빙.pdf", "/x/sub/홍길동_체류 증빙1.png"]
    data = ai_read.clean({"files": [
        {"file": "홍길동_대중교통 증빙.pdf", "receipts": [{"date": "2026년 10월 30일", "amount": "29,800원", "mode": "KTX", "origin": "동대구",
                                                          "goal": "평택지제", "approvalNo": "9876-5432", "nights": "x"}]},
        {"file": "/x/sub/홍길동_체류 증빙1.png", "receipts": [{"date": "2026.10.29", "amount": 13500, "address": "대구 동구 가나로 1"}]},
        {"file": "모르는 파일.png", "receipts": [{"amount": 1}]}, "x"]}, files)
    assert set(data) == set(files)
    ktx = ai_read.summary(model.PUBLIC, data[files[0]])
    assert (ktx["date"], ktx["amount"], ktx["mode"], ktx["origin"], ktx["goal"], ktx["approvalNo"]) == (
        "2026-10-30", 29800, "열차", "동대구", "평택지제", "98765432")
    two = ai_read.summary(model.PUBLIC, {"receipts": [
        {"date": "2026-10-30", "amount": 8000, "mode": "시외버스", "origin": "춘천", "goal": "서울", "approvalNo": "", "address": "", "nights": None},
        {"date": "2026-10-30", "amount": 2000, "mode": "시내버스", "origin": "서울", "goal": "강남", "approvalNo": "", "address": "", "nights": None}]})
    assert (two["amount"], two["mode"], two["origin"], two["goal"], two["date"]) == (10000, "", "춘천", "강남", "2026-10-30")
    assert ai_read.summary(model.STAY, {"receipts": []}) == {}
    prompt = ai_read.build_prompt([(files[0], model.PUBLIC)], "/tmp/out.json")
    assert "승차(출발)일" in prompt and "발행" in prompt and files[0] in prompt
    assert "29800" not in ai_read.found_text(data) and "동대구" not in ai_read.found_text(data)        # 기록에는 값을 남기지 않는다


def test_ai_fills_blank_cells_and_same_receipt_once(qapp, tmp_path, isolated_home, monkeypatch):
    """그림 영수증의 빈 칸을 AI 로 채우고, 같은 영수증(승인번호 같음)이 PDF 와 그림으로 둘 다 있으면 한 번만 넣는다
    (담당자 2026-11-16 "아니 왜 똑같은게 두번 들어가죠?" — 차례 번호를 붙인 그림 쪽을 남긴다)."""
    import time

    from claim_downloader.travel import ai_read
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.10.29. 대구)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(
        "출장자 연구원 홍길동\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 30.(금)\n출장지 대구 가나컨벤션\n", encoding="utf-8")
    pdf = _receipt_pdf(folder / "홍길동_체류 증빙.pdf", ["하나카드 승인전표", "거래일시 2026.10.29 20:00:00", "승인번호 12345678",
                                                          "승인금액 13,500원", "가맹점주소 대구 동구 가나로 1"])
    one, two = _image(folder / "홍길동_체류 증빙1.png"), _image(folder / "홍길동_체류 증빙2.png")
    ktx = _image(folder / "홍길동_대중교통 증빙.png")
    ai_read.remember({str(one): {"receipts": [{"date": "2026-10-29", "amount": 13500, "mode": "", "origin": "", "goal": "",
                                               "address": "대구 동구 가나로 1", "approvalNo": "12345678", "nights": None}]}})
    calls = []
    qapp.processEvents()                     # 앞 시험의 화면들이 남긴 할 일(AI 읽기 시작)을 먼저 비운다 — 아래에서 claude 가 '있게' 바꾸므로

    def fake_read(files):
        files = [(p, k) for p, k in files if Path(p).is_relative_to(folder)]      # 앞 시험의 화면이 맡긴 것은 세지 않는다
        if files:
            calls.append([Path(p).name for p, _ in files])
        out = {}
        for path, _kind in files:
            if path.endswith("대중교통 증빙.png"):
                out[path] = {"receipts": [{"date": "2026-10-30", "amount": 29800, "mode": "열차", "origin": "동대구", "goal": "평택지제",
                                           "address": "", "approvalNo": "98765432", "nights": None}]}
            else:
                out[path] = {"receipts": [{"date": "2026-10-30", "amount": 9000, "mode": "", "origin": "", "goal": "",
                                           "address": "대구 중구 중앙대로 1", "approvalNo": "55556666", "nights": None}]}
        return out
    monkeypatch.setattr(ai_read, "find_claude", lambda: "claude")
    monkeypatch.setattr(ai_read, "read", fake_read)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    page._go("files")
    public, stay = page.tables["public"], page.tables["stay"]
    for _ in range(200):
        qapp.processEvents()
        if public.item(0, 2) and public.item(0, 2).text() and not page._ai_running:
            break
        time.sleep(0.02)
    assert calls == [["홍길동_체류 증빙2.png", "홍길동_대중교통 증빙.png"]]        # 전에 읽은 증빙1 은 캐시로, PDF 는 글자로
    assert [public.item(0, c).text() for c in range(1, 6)] == ["2026-10-30", "29,800", "열차", "동대구", "평택지제"]
    days = {p.name: (stay.item(r, 1).text(), stay.item(r, travel_page.SHOP_COL).text()) for r, p in enumerate(stay.paths)}
    assert days == {"홍길동_체류 증빙.pdf": ("2026-10-29", "대구"), "홍길동_체류 증빙1.png": ("2026-10-29", "대구"),
                    "홍길동_체류 증빙2.png": ("2026-10-30", "대구")}       # 일자는 AI 가 영수증에서 읽은 날(이름 끝 번호와 상관없이)
    assert "빈 칸" in page.ai_note.text() and not page.ai_note.isHidden()
    trip = page.trips()[0]
    assert sorted(e.path.name for e in trip.stay) == ["홍길동_체류 증빙1.png", "홍길동_체류 증빙2.png"]
    assert [(k, gone.path, kept.path) for k, gone, kept in trip.dropped] == [(model.STAY, pdf, one)]
    notes = model.review(trip)
    assert any("같은 영수증" in n and "홍길동_체류 증빙.pdf" in n for n in notes) and not any("같은 날" in n for n in notes)
    assert all(e.ai for e in trip.public) and not model.unclear(trip, model.PUBLIC, trip.public[0])
    # 다시 열어도 다시 읽지 않는다(캐시)
    page._reload(str(folder))
    qapp.processEvents()
    assert len(calls) == 1 and public.item(0, 2).text() == "29,800"


def test_skip_dirs_and_where_files_come_from(qapp, tmp_path, isolated_home):
    """담당자 2026-11-16 "폴더에 체류증빙이 1,2 각각 하나씩 밖에 없는데 계속 2개로 나오네요" — 앱은 하위 폴더까지 읽는다. '기타' 같은 폴더 ·
    숨은 · 임시 파일은 넣지 않고(카드청구와 같은 규칙), 하위 폴더에서 읽은 증빙은 ③ 에 어느 폴더인지 알린다."""
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.10.29. 부산)"
    (folder / "기타").mkdir(parents=True)
    (folder / "원본").mkdir()
    (folder / "국내 출장신청서.txt").write_text(
        "출장자 연구원 홍길동\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 30.(금)\n출장지 부산 가나컨벤션\n", encoding="utf-8")
    _image(folder / "홍길동_체류 증빙1.png")
    _image(folder / "홍길동_체류 증빙2.png")
    _image(folder / "기타" / "홍길동_체류 증빙.png")                 # 빼 둔 옛 파일
    _image(folder / "원본" / "홍길동_대중교통 증빙.png")
    _image(folder / "~$홍길동_체류 증빙3.png")
    scan = model.scan_folder(folder)
    assert sorted(p.name for p in scan.files[model.STAY]) == ["홍길동_체류 증빙1.png", "홍길동_체류 증빙2.png"]
    assert len(scan.skipped) == 2
    other = tmp_path / "옛 출장"
    (other / "기타").mkdir(parents=True)
    _image(other / "기타" / "홍길동_체류 증빙.png")
    assert not model.looks_like_trip(other)                          # '기타' 에만 증빙이 있으면 출장 폴더로 보지 않는다
    assert model.skip_part(Path("기 타/a.png")) and model.skip_part(Path("Old/a.png")) and not model.skip_part(Path("체류/a.png"))
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    page._go("files")
    note = page.scan_note.text()
    assert "'원본' 1개" in note and "2개는 넣지 않았습니다" in note
    tip = page.people_table.item(0, 1).toolTip()
    assert tip.splitlines() == ["홍길동_체류 증빙1.png", "홍길동_체류 증빙2.png"]
    assert page.people_table.item(0, 2).toolTip() == "원본/홍길동_대중교통 증빙.png"


def _hipass_image(path: Path, receipts: list[tuple[str, str]]) -> Path:
    """하이패스 영수증 인쇄 화면을 본뜬 그림 — 테두리를 나눠 쓰는 상자 여럿(값은 지어낸 것)."""
    from PySide6.QtGui import QColor, QImage, QPainter, QPen
    w, h = 270, 360
    image = QImage(w * len(receipts) + 10, h + 10, QImage.Format_RGB32)
    image.fill(QColor("white"))
    painter = QPainter(image)
    painter.setPen(QPen(QColor("black"), 2))
    for i, (when, amount) in enumerate(receipts):
        x = 5 + i * w
        painter.drawRect(x, 5, w, h)
        for j, line in enumerate(["하이패스는", "영수증", "가나도로공사 가나영업소", when, "입구영업소 : 다라", f"1 종  {amount}(카드)"]):
            painter.drawText(x + 20, 40 + j * 40, line)
    painter.end()
    image.save(str(path))
    return path


def test_hipass_picture_with_two_days_is_split_per_receipt(qapp, tmp_path, isolated_home, monkeypatch):
    """담당자 2026-11-16 "이 하이패스 증빙에서 날짜를 식별 못하겠나요?" — 10월 29일 · 30일 영수증 두 장이 한 그림에 있어 AI 가 읽어도 일자가
    하나로 정해지지 않아 비었다. 그림의 영수증 상자 수와 AI 가 읽은 수가 같으면 영수증마다 한 줄(그 상자만 오려 그림), 아니면 첫 날 · 합계로 한 줄."""
    import time

    from claim_downloader.travel import ai_read, render
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.10.29. 춘천)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(
        "출장자 연구원 홍길동\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 30.(금)\n출장지 가나시 가나센터\n", encoding="utf-8")
    two = _hipass_image(folder / "홍길동_하이패스 증빙.png", [("2026년10월30일 14시57분", "12,800원"), ("2026년10월29일 13시32분", "13,300원")])
    other = tmp_path / "옛 출장"
    other.mkdir()
    lone = _hipass_image(other / "한 장.png", [("2026년10월29일 13시32분", "13,300원")])
    assert len(render.receipt_images(two)) == 2 and len(render.receipt_images(lone)) == 1
    assert len(render.load_images(two)) == 1                     # 그림 파일 전체는 여전히 오리지 않는다(휴대폰 캡처)
    # 보이는 차례(왼쪽 → 오른쪽)로 읽는다
    read = {"receipts": [{"date": "2026-10-30", "amount": 12800, "mode": "", "origin": "", "goal": "", "address": "", "approvalNo": "",
                          "nights": None},
                         {"date": "2026-10-29", "amount": 13300, "mode": "", "origin": "", "goal": "", "address": "", "approvalNo": "",
                          "nights": None}]}
    summary = ai_read.summary(model.TOLL, read)
    assert summary["date"] == "2026-10-29" and summary["amount"] == 26100 and summary["days"] == ["2026-10-29", "2026-10-30"]
    assert "여럿이면 보이는 차례로" in ai_read.build_prompt([(str(two), model.TOLL)], "x.json")
    # 옛 판(차례를 정하지 않고)에서 읽은 여러 장은 다시 읽는다 — 한 장은 그대로
    import json
    ai_read.remember({str(two): read, str(lone): {"receipts": read["receipts"][1:]}})
    data = json.loads(ai_read.cache_path().read_text(encoding="utf-8"))
    for entry in data["items"].values():
        entry.pop("v")
    ai_read.cache_path().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    assert ai_read.lookup(two) is None and ai_read.lookup(lone) is not None

    calls = []
    qapp.processEvents()

    def fake_read(files):
        files = [(p, k) for p, k in files if Path(p).is_relative_to(folder)]
        if files:
            calls.append([Path(p).name for p, _ in files])
        return {p: read for p, _ in files}
    monkeypatch.setattr(ai_read, "find_claude", lambda: "claude")
    monkeypatch.setattr(ai_read, "read", fake_read)
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    page._go("files")
    tolls = page.tables["toll"]
    for _ in range(200):
        qapp.processEvents()
        if len(tolls.paths) == 2 and not page._ai_running:
            break
        time.sleep(0.02)
    assert calls == [["홍길동_하이패스 증빙.png"]]
    rows = [(tolls.parts[r], tolls.item(r, 1).text(), tolls.item(r, 2).text(), tolls.item(r, tolls.person_col).text()) for r in range(2)]
    assert rows == [(0, "2026-10-30", "12,800", "홍길동"), (1, "2026-10-29", "13,300", "홍길동")]
    assert tolls.ai_wanted() == []
    trip = page.trips()[0]
    assert sorted((e.day.isoformat(), e.amount, e.part) for e in trip.tolls) == [("2026-10-29", 13300, 1), ("2026-10-30", 12800, 0)]
    assert model.route_days(trip).startswith("2026년 10월 29일")
    pages = model.car_pages(trip)
    assert [b.title[0] for b in pages[0].blocks] == ["2026년 10월 29일 목요일", "2026년 10월 30일 금요일"]
    # 그릴 때는 그 상자만 — 칸마다 그림 한 장
    images, _hits = render.preview(pages[:1], cache={}, needs={})
    assert images
    cells = render._cells(pages[0].blocks[0], {}, {})
    assert len(cells) == 1 and cells[0].w < 400                   # 그림 전체(550 넓이)가 아니라 오른쪽 상자

    # 그림을 영수증마다 못 오려도 날이 다르면 일자별로 나눈다(담당자 2026-11-23 "일자별로 구분해주세요") — 그 줄들에는 파일 전체가 들어간다
    page._ai_tried.clear()
    monkeypatch.setattr(render, "receipt_pieces", lambda path, n: [])
    tolls.clear_all()
    tolls.add_files([two], 2026)
    filled = tolls.apply_ai(two, summary)
    assert filled == 4 and len(tolls.paths) == 2 and tolls.parts == [0, 1]
    assert "파일 전체" in tolls.item(0, 0).toolTip()
    whole = render._cells(model.car_pages(page.trips()[0])[0].blocks[0], {}, {})
    assert len(whole) == 1 and whole[0].w > 500                     # 못 오렸으면 그림 전체
    # 같은 날 영수증끼리인데 그림도 못 오리면 나누지 않는다(같은 그림을 두 번 넣지 않게) — 첫 날 · 합계로 한 줄(말풍선에 날짜들)
    same_day = ai_read.summary(model.TOLL, {"receipts": [dict(r, date="2026-10-29") for r in read["receipts"]]})
    tolls.clear_all()
    tolls.add_files([two], 2026)
    filled = tolls.apply_ai(two, same_day)
    assert filled == 2 and len(tolls.paths) == 1 and tolls.parts[0] is None
    assert tolls.item(0, 1).text() == "2026-10-29" and tolls.item(0, 2).text() == "26,100"
    # 사람이 적은 일자가 어느 영수증의 일자도 아니면 나누지 않는다
    tolls.clear_all()
    tolls.add_files([two], 2026)
    tolls.item(0, 1).setText("2026-10-31")
    monkeypatch.undo()
    assert tolls._split_receipts(two, summary) == 0 and len(tolls.paths) == 1
    # 적은 일자가 그 가운데 한 장의 일자면 나눈다(담당자 2026-11-26 — AI 가 읽는 동안 첫날을 적어 둘째 · 셋째 날 영수증이 첫날 칸에 남았다)
    tolls.clear_all()
    tolls.add_files([two], 2026)
    tolls.item(0, 1).setText("2026-10-30")
    assert tolls._split_receipts(two, summary) > 0 and len(tolls.paths) == 2


def test_each_traveler_keeps_own_period():
    """담당자 2026-11-16 — 신청서의 출장기간은 10.29~10.30 인데 10.30 체류 증빙이 '출장기간 밖'. 같은 곳의 하루 출장 신청서와 한 그룹으로 합쳐지며
    첫 신청서의 기간(10.29 하루)만 남았다. 사람이 다르고 기간이 다르면 그룹을 나누고, 합칠 때는 두 기간을 다 덮는다."""
    two_days = application.parse_text("출장자 연구원 홍길동\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 30.(금)\n출장지 가나이공대(대구)\n")
    one_day = application.parse_text("출장자 연구원 김철수\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 29.(목)\n출장지 가나이공대(대구)\n")
    for apps in ([one_day, two_days], [two_days, one_day]):
        merged = application.merge(apps)
        periods = {tuple(t.travelers): (t.start, t.end) for t in merged.trips}
        assert periods == {("홍길동",): (date(2026, 10, 29), date(2026, 10, 30)), ("김철수",): (date(2026, 10, 29), date(2026, 10, 29))}
    same = application.merge([two_days, application.parse_text(
        "출장자 연구원 김철수\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 30.(금)\n출장지 가나이공대(대구)\n")])
    assert len(same.trips) == 1 and same.trips[0].travelers == ["홍길동", "김철수"]       # 같은 기간 · 같은 곳은 한 그룹
    # 이름을 못 읽은 신청서라도 기간이 다르면 다른 출장 그룹(담당자 2026-11-26 "출장일자가 다른데 같은 그룹으로 묶여 있습니다")
    nameless = application.merge([one_day, application.parse_text("출장기간 2026. 10. 29.(목) ~ 2026. 10. 30.(금)\n출장지 가나이공대(대구)\n")])
    assert [(t.start, t.end) for t in nameless.trips] == [(date(2026, 10, 29), date(2026, 10, 29)), (date(2026, 10, 29), date(2026, 10, 30))]
    # 같은 사람의 겹치는 신청서는 한 출장 — 두 기간을 다 덮는다
    longer = application.parse_text("출장자 연구원 김철수\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 31.(토)\n출장지 가나이공대(대구)\n")
    one = application.merge([one_day, longer])
    assert [(t.start, t.end, t.travelers) for t in one.trips] == [(date(2026, 10, 29), date(2026, 10, 31), ["김철수"])]


def test_traveler_not_on_application_gets_period_from_evidence(qapp, tmp_path, isolated_home):
    """신청서에 없는데 파일 이름 맨 앞에 있는 사람은 고른 출장 그룹에 더하지만, 그 사람의 기간은 신청서가 모른다 — 증빙 일자로 맞추고 알린다.
    '출장기간 밖' 으로 칠할 때는 어느 기간과 견줬는지 함께 보인다."""
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.10.29. 대구)"
    folder.mkdir()
    (folder / "국내 출장신청서.txt").write_text(
        "출장자 연구원 김철수\n출장기간 2026. 10. 29.(목) ~ 2026. 10. 29.(목)\n출장지 가나이공대(대구)\n", encoding="utf-8")
    _image(folder / "김철수_체류증빙_2026-10-29.png")
    _image(folder / "홍길동_체류증빙_2026-10-29.png")
    _image(folder / "홍길동_체류증빙_2026-10-30.png")
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    page._go("files")
    trips = {t.name: t for t in page.trips()}
    assert set(trips) == {"김철수", "홍길동"}
    hong, kim = trips["홍길동"], trips["김철수"]
    assert (hong.start, hong.end) == (date(2026, 10, 29), date(2026, 10, 30))
    assert (kim.start, kim.end) == (date(2026, 10, 29), date(2026, 10, 29))          # 신청서의 사람은 신청서 기간 그대로
    assert not any("출장기간 밖" in hint for _, _, hint in model.checks(hong))
    assert any("증빙 일자에 맞춰" in n for n in model.review(hong)) and not kim.notes
    # 먼 날짜의 증빙이 섞였으면 넓히지 않고, 칠할 때는 견준 기간을 보인다
    far = model.Trip(name="홍길동", start=date(2026, 10, 29), end=date(2026, 10, 29),
                     stay=[model.Evidence(path=Path("a.png"), day=date(2026, 12, 1))])
    assert model.fit_period(far) == "" and (far.start, far.end) == (date(2026, 10, 29), date(2026, 10, 29))
    hint = [h for _, _, h in model.checks(far) if "밖" in h][0]
    assert "2026-12-01" in hint and "(2026-10-29)" in hint and "② 출장 그룹" in hint


def test_yes_no_column_is_not_part_of_place():
    """출장지 칸 오른쪽의 여비지급 대상여부 '예' 가 출장지 끝에 붙어 나와도('구) 예') 출장지에 넣지 않는다."""
    head = GONGMUN[:GONGMUN.index("데이터보안·활\n용혁신융합대학\n사업단")]
    body = ("데이터보안·활\n용혁신융합대학\n사업단\n비전임산학협력\n중점교수 홍길동\n견학 및 벤치마\n킹\n"
            "2026.10.29. (목) 09:00 가나이공대(대\n~ 구) 예\n2026.10.30. (금) 18:00\n출장목적 업무회의\n")
    app = application.parse_text(head + body)
    assert (app.start, app.end) == (date(2026, 10, 29), date(2026, 10, 30)) and app.places == ["가나이공대(대구)"]


# 2026-11-26 담당자 기록 — 표의 직급 칸이 '책임연구(전' / '문직) 이름' 처럼 줄에서 나뉘어 이름을 못 읽는 신청서(이름 · 곳은 바꿈)
_GROUP_HEAD = """『가나다라(實事求是)』
가나다라대학교
수신 내부결재
팀장
부단장
(서명)
전결
2026.11.16.
부서명 가나다라·활용혁신융합대학 사업단
국내 출장신청서({title})
1.
다음과 같이 출장을 명함
소속 직급 성명 출장내용 출장기간 출장지
여비지급
대상여부
"""
_GROUP_TAIL = """출장목적 학회참가
출장비고
협조자 사업단장 이몽룡
시행 가나다라·활용혁신융합대학 사업단-4114 ( ) 접수 ( )
"""


def _group_form(title: str, names: list[str], start: str, end: str) -> str:
    rows = "".join(f"데이터보안·활\n용혁신융합대\n학사업단\n책임연구(전\n문직) {name}\nAI-SPARK 컨퍼런스\n및 IEEE 워크숍\n참가\n"
                   f"{start} 09:00 전남광주특\n별시 나주\n시 및 서구\n예~\n{end} 18:00\n" for name in names)
    return _GROUP_HEAD.format(title=title) + rows + _GROUP_TAIL


FIVE = ["홍길동", "김철수", "이영희", "박민수", "최지우"]
TWO = ["강감찬", "을지문덕"]
FORM_1820 = _group_form("11/18~20, 홍길동 외", FIVE, "2026.11.18. (수)", "2026.11.20. (금)")
FORM_1721 = _group_form("강감찬 외,11/17~21", TWO, "2026.11.17. (화)", "2026.11.21. (토)")


def test_trips_with_different_dates_stay_in_different_groups():
    """담당자 2026-11-26 "출장일자가 다른데 같은 그룹으로 묶여 있습니다" — 11.18~20 신청서(5명, 이름을 못 읽음)가 같은 곳의 11.17~21 신청서와
    기간이 겹친다고 한 출장이 되어 11.17~21 로 늘어났다. 기간이 다르면 다른 출장이고, 폴더 이름의 기간(26.11.17-21)으로도 합치지 않는다."""
    a = application.parse_text(FORM_1820, Path("a.pdf"))
    b = application.parse_text(FORM_1721, Path("b.pdf"))
    assert a.travelers == [] and b.travelers == []          # 이 꼴은 이름을 못 읽는다 — 파일 이름의 사람으로 맞춘다(아래)
    merged = application.merge([a] * 5 + [b] * 2)           # 같은 신청서를 사람마다 하위 폴더에 둔 사본
    periods = [(t.start, t.end) for t in merged.trips]
    assert periods == [(date(2026, 11, 18), date(2026, 11, 20)), (date(2026, 11, 17), date(2026, 11, 21))]
    chosen = application.select(merged, "/x/출장비 지급(26.11.17-21. 광주 학회)")
    assert [(t.start, t.end) for t in chosen.trips] == periods and (chosen.start, chosen.end) == periods[1]
    # 신청서 글에 적힌 이름으로 출장을 정한다 — 협조자 줄의 이름 · 어디에도 없는 이름은 넣지 않는다
    owners = application.owners(chosen, FIVE + TWO + ["이몽룡", "장보고"])
    assert owners == {**{n: 0 for n in FIVE}, **{n: 1 for n in TWO}}
    log = application.log_line(chosen, [Path("a.pdf")] * 5 + [Path("b.pdf")] * 2)
    assert "a.pdf 5개, b.pdf 2개" in log and "2026-11-17~2026-11-21" in log
    # 같은 사람이 날마다 따로 낸 신청서는 폴더 기간으로 전처럼 하나로(기간이 겹치지 않는 것만)
    day1 = application.parse_text("출장자 연구원 홍길동\n출장기간 2026. 11. 17.(화) ~ 2026. 11. 17.(화)\n출장지 나주\n")
    day2 = application.parse_text("출장자 연구원 홍길동\n출장기간 2026. 11. 18.(수) ~ 2026. 11. 18.(수)\n출장지 광주\n")
    joined = application.select(application.merge([day1, day2]), "/x/출장비 지급(26.11.17-18. 광주)")
    assert len(joined.trips) == 1 and (joined.start, joined.end) == (date(2026, 11, 17), date(2026, 11, 18))
    # 고른 출장에 이름이 없으면 다른 출장에 적힌 사람을 끌어오지 않는다 — 줄에 이름이 없는 출장 표는 머리의 출장자가 줄마다의 출장자
    assert application.select(merged, "/x/출장비 지급(26.11.18-20. 광주)").travelers == []
    assert application.select(application.parse_text(TWO_ROWS), Path("2026-11-10 원주")).travelers == ["홍길동"]


def test_itinerary_rows_inside_the_period_stay_one_trip():
    """한 신청서의 일정 줄(출장기간 안의 날마다)은 그 출장의 일정 — 기간이 다르다고 출장을 나누지 않는다."""
    text = ("출장자 연구원 홍길동\n출장기간 2026. 11. 17.(화) ~ 2026. 11. 19.(목)\n출장지 광주\n일정\n"
            "1 2026.11.17 ~ 11.17 나주\n2 2026.11.18 ~ 11.19 광주\n")
    app = application.parse_text(text)
    assert [(t.start, t.end) for t in app.trips] == [(date(2026, 11, 17), date(2026, 11, 19))]


def test_people_found_in_application_text_go_to_their_own_group(qapp, tmp_path, isolated_home):
    """이름을 못 읽은 신청서 둘 — 증빙 파일 이름의 사람은 그 이름이 적힌 신청서의 출장 그룹으로, 사람마다 제 기간(담당자 2026-11-26)."""
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.11.17-21. 광주 학회)"
    folder.mkdir()
    for name in FIVE + TWO:
        sub = folder / name
        sub.mkdir()
        form = FORM_1820 if name in FIVE else FORM_1721
        (sub / ("국내 출장신청서(11_18~20, 홍길동 외).txt" if name in FIVE else "국내 출장신청서(강감찬 외,11_17~21).txt")).write_text(
            form, encoding="utf-8")
        day = "2026-11-19"
        _image(sub / f"{name}_체류증빙_{day}.png")
    page = travel_page.TravelPage(worker=FakeWorker(tmp_path))
    page.show()
    page.load_folder(str(folder))
    groups = [(g["start"], g["end"], sorted(g["names"]), g["on"]) for g in page._groups]
    assert groups == [(date(2026, 11, 18), date(2026, 11, 20), sorted(FIVE), True),
                      (date(2026, 11, 17), date(2026, 11, 21), sorted(TWO), True)]
    assert page._extra == [] and sorted(page._from_text) == sorted(FIVE + TWO)
    assert "그 이름이 적힌 신청서의 출장 그룹에 넣었습니다" in page.review_label.text()
    assert "출장자 이름을 찾지 못했습니다" not in page.review_label.text()
    page._go("files")
    trips = {t.name: (t.start, t.end) for t in page.trips()}
    assert all(trips[n] == (date(2026, 11, 18), date(2026, 11, 20)) for n in FIVE)
    assert all(trips[n] == (date(2026, 11, 17), date(2026, 11, 21)) for n in TWO)
    log = (isolated_home / "_실행로그.txt").read_text(encoding="utf-8")
    assert log.count("출장신청서 글 모양 —") == 2                       # 같은 신청서 사본은 한 번만
    assert "출장 그룹 1: 2026-11-18~11-20 · 출장자 5명" in log and "출장 그룹 2: 2026-11-17~11-21 · 출장자 2명" in log
    assert not any(n in log for n in FIVE + TWO)                       # 기록에 이름을 남기지 않는다
