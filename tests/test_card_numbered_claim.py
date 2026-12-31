"""카드청구 — 대괄호 없이 앞 번호만 둔 청구서 폴더(담당자 2026-12-16 그림 · "비목은 폴더 앞에 숫자만 보고 판단하지 않았나요?").

'03_SK프로젝트 카드 결제 건(26.11.09.-12.08.)' 처럼 [비목명] 이 없는 청구서 폴더를 앱이 청구서로 보지 않아, 청구서 폴더를 고르면 비목을 몰랐고
기간 폴더를 고르면 청구서 폴더 하나하나를 결제 건 하나로 읽어 같은 번호(03)의 셋을 한 청구서로 합쳤다. 이제 앞 번호가 비목이다.
폴더 · 파일은 코드로 만든 가짜(증빙 없음).
"""
from __future__ import annotations

import datetime as dt

from claim_downloader.claims import card

PERIOD = "26-11(11.09. ~ 12.08.)"
CLAIMS = ["03_SK프로젝트 카드 결제 건(26.11.09.-12.08.)", "03_소학회 카드 결제 건(26.11.09.-12.08.)", "03_카드 결제 건(26.11.09.-12.08.)",
          "07_WE-Meet프로젝트 카드 결제 건(26.11.09.-12.08.)", "09_카드 결제 건(26.11.09.-12.08.)"]
NO_TEXT = lambda path, **_k: ""        # noqa: E731 — 증빙 글자 없음


def _make(tmp_path, claims=CLAIMS, item="261112_(90)_테스트_45,000원"):
    root = tmp_path / PERIOD
    for name in claims:
        (root / name / item).mkdir(parents=True)
    return root


def test_number_only_claim_folders_under_a_period_folder_are_each_their_own_sheet(tmp_path):
    root = _make(tmp_path)
    job = card.load_job(str(root), read_text=NO_TEXT)
    assert [s.code for s in job.sheets] == ["03", "03", "03", "07", "09"]          # 셋을 한 청구서로 합치지 않는다
    assert [s.main_summary for s in job.sheets] == CLAIMS                           # 폴더 이름이 그대로 대표적요
    for sheet in job.sheets:
        assert (sheet.start, sheet.end) == (dt.date(2026, 11, 9), dt.date(2026, 12, 8))
        assert [i.name for i in sheet.items] == ["261112_(90)_테스트_45,000원"]
        assert all(i.code == sheet.code and i.amount == 45000 for i in sheet.items)
    assert not job.skipped and not job.notes


def test_picking_one_number_only_claim_folder_reads_its_code_and_period(tmp_path):
    root = _make(tmp_path)
    job = card.load_job(str(root / CLAIMS[3]), read_text=NO_TEXT)
    [sheet] = job.sheets
    assert sheet.code == "07" and sheet.main_summary == CLAIMS[3]
    assert (job.start, job.end) == (dt.date(2026, 11, 9), dt.date(2026, 12, 8))
    assert sheet.items[0].code == "07"


def test_number_only_name_without_period_counts_when_payment_folders_are_inside(tmp_path):
    root = tmp_path / PERIOD
    (root / "03_SK프로젝트 카드" / "1112_(17)_회의").mkdir(parents=True)
    claim = card.claim_name("03_SK프로젝트 카드", str(root / "03_SK프로젝트 카드"))
    assert claim and claim.code == "03" and not claim.note
    job = card.load_job(str(root), read_text=NO_TEXT)
    [sheet] = job.sheets
    assert sheet.code == "03" and (sheet.start, sheet.end) == (dt.date(2026, 11, 9), dt.date(2026, 12, 8))   # 기간은 위 기간 폴더


def test_old_shapes_are_not_mistaken_for_claim_folders(tmp_path):
    assert card.claim_name("09_기타운영경비") is None                      # 옛 모양의 비목 폴더
    assert card.claim_name("09_기타운영경비 1015 회의") is None            # 옛 모양의 결제 건 폴더
    assert card.claim_name("99_카드 결제 건(26.11.09.-12.08.)") is None    # 없는 비목 번호
    assert card.claim_name("261112_(90)_테스트") is None                   # 새 모양의 결제 건 폴더
    root = tmp_path / PERIOD
    (root / "09_기타운영경비" / "기타운영경비 1115 회의").mkdir(parents=True)
    job = card.load_job(str(root), read_text=NO_TEXT)
    [sheet] = job.sheets
    assert sheet.code == "09" and not sheet.title and [i.name for i in sheet.items] == ["기타운영경비 1115 회의"]


def test_period_with_a_hyphen_is_read():
    assert card.parse_period("03_카드 결제 건(26.11.09.-12.08.)") == (dt.date(2026, 11, 9), dt.date(2026, 12, 8))
    assert card.parse_period("26.12.09.–27.01.08.") == (dt.date(2026, 12, 9), dt.date(2027, 1, 8))
    parent = (dt.date(2026, 11, 9), dt.date(2026, 12, 8))
    assert card.claim_period("03_카드 결제 건(11.09-12.08.)", parent) == parent
    assert card.parse_period("26-09(09.09. ~ 10.08.)") == (dt.date(2026, 9, 9), dt.date(2026, 10, 8))     # 옛 꼴 그대로
