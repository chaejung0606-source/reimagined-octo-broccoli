"""카드청구 — 결제 기간 폴더를 읽어 비목마다 청구서 하나 · 결제 건마다 한 줄로 나눈다(담당자 설명 2026-10-20, docs/roadmap.md 3절).

폴더 모양(담당자가 이미 쓰는 것 그대로 — `★★지출진행\\2. 카드\\<기간>\\<비목명> [청구종류 번호] MMDD <건명>\\`):

    26-09(09.09. ~ 10.08.)\\                  결제 기간 = 대표적요의 기간. '26.09.09. ~ 10.08.' 꼴도 읽는다
      기타운영경비 0915 사업단 운영회의\\        결제 1건: 비목 · 사용일(MMDD) · 건명. 금액(`45,000원`)은 있으면 쓴다
      교육연구프로그램개발운영비 17 1015 운영회의\\   청구종류 번호(17 회의비 · 85 소모성물품 · 90 기타 …)를 비목명 바로 뒤에(담당자 2026-11-11)
        0915 영수증.pdf · 2026-09-15 월 운영회의.hwpx · 서명부.pdf
      기타운영경비\\                            비목 이름만 있는 폴더 아래에 결제 건 폴더를 두어도 된다
        0920 사무용품 구입\\ …

결제 건을 ERP 의 미청구 카드내역에서 고르는 열쇠는 **사용일 + 금액**이고, 금액은 담당자 말대로("증빙 폴더 안에 영수증 pdf파일 or
회의록에 첨부된 영수증 or 카드번호 뒷자리와 지급공문 및 회의록을 보고") 폴더 이름 → 영수증 PDF 글자 → 회의록(.hwpx — 회의록 생성의
'금액' · '회의비 사용처' 칸) → 물품 표 엑셀 합계 → 공문 순으로 찾는다. 같은 날 같은 금액이 여럿이면 가맹점 · 카드 뒷자리 · 승인번호로
좁히고, 그래도 여럿이면 사람에게(`pick`).

청구구분: 폴더 이름의 청구종류(비목명 뒤의 번호 '17' · 이름 '회의비', 괄호 `[회의비]` · `(85)`)가 먼저 — ERP 에서 그 번호의 청구구분을 고른다.
없으면 회의록이 있으면 (17) 회의비, 물품 표가 있으면 (85) 소모성물품, 둘 다 없으면 (90) 기타.

이 파일은 AI 를 쓰지 않는다(pypdf · zipfile · openpyxl). 그림으로만 된 영수증 · 학생이 낸 회의록 PDF 처럼 글자로 못 읽는 증빙은
card_ai.py 가 AI(Claude Code)로 읽어 캐시에 남기고, 여기는 그 캐시를 `ai_lookup` 으로 받아 비운 자리만 채운다(담당자 2026-11-11).
ERP 카드청구 화면 자동화는 실측 뒤(roadmap 3절) — 이 파일은 폴더 읽기 · 검토 · 결제 건 고르기 규칙만 있다. Qt 없음.
"""
from __future__ import annotations

import datetime as dt
import html
import os
import re
import zipfile
from dataclasses import dataclass, field

from ..naming import BIMOK_NM, normnm
from . import idnums, minutes_pdf
from . import notice as notice_mod
from .schema import CATEGORY_CODES, category_code, parse_amount

AI_READING_NOTE = "AI 가 영수증 · 회의록을 읽는 중 — 끝나면 저절로 다시 읽습니다"
START_DAY = 9            # 결제 기간은 9일 ~ 다음 달 8일(14절 '카드청구')
# 카드청구 화면의 청구구분 보기(실측 14절 '카드청구 작성 화면' — name=REQ_DIV_CD). 앱이 증빙 창까지 하는 것은 (17) 회의비뿐이고,
# (85) 와 그 밖의 것은 앱이 라디오만 고르고 증빙 창은 사람이(미실측). (90) 기타는 증빙이 없다.
REQ_DIV_NAMES = {
    "17": "회의비", "33": "여비(국내)", "34": "여비(국외)", "22": "물품구매(카드)", "23": "도서구매(카드)", "89": "용역구매(카드)",
    "85": "소모성물품", "86": "위탁수행내역", "16": "식대", "87": "교육훈련내역", "99": "교육훈련내역", "60": "학회비", "72": "원고료",
    "73": "번역료", "84": "강사료", "83": "자문료", "97": "학회참가", "98": "세미나참가", "120": "연구장비통합계정적립", "90": "기타",
}
# 폴더 이름의 청구종류 — 비목명 바로 뒤(담당자 2026-11-11 "비목명 다음에 청구종류를 작성 · 청구종류에 맞게 erp에서 청구종류를 선택")나
# `[회의비]` · `(85)` 같은 괄호 표시. 낱말은 normnm(띄어쓰기 · 괄호 뗌)으로 견준다. 옛 표시 '회의' · '소모품' · '물품' 도 그대로 받는다.
REQ_DIV_WORDS = {
    "회의비": "17", "회의": "17", "여비": "33", "국내여비": "33", "여비국내": "33", "국외여비": "34", "여비국외": "34",
    "물품구매": "22", "물품구매카드": "22", "도서구매": "23", "도서구매카드": "23", "용역구매": "89", "용역구매카드": "89",
    "소모성물품": "85", "소모품": "85", "물품": "85", "위탁수행내역": "86", "위탁수행": "86", "식대": "16",
    "학회비": "60", "원고료": "72", "번역료": "73", "강사료": "84", "자문료": "83", "학회참가": "97", "세미나참가": "98",
    "연구장비통합계정적립": "120", "기타": "90",
}
# ERP 에 같은 이름이 둘 — (87) · (99) 교육훈련내역. 이름에 번호를 적어야 고른다
REQ_DIV_TWINS = {"교육훈련내역": ("87", "99"), "교육훈련": ("87", "99")}
TAG_RE = re.compile(r"[\[(（]\s*([^\])）]{1,12}?)\s*[\])）]")
DIV_TOKEN_RE = re.compile(r"^\(?(\d{2,3})\)?(.*)$")
# '원' 뒤에 한글이 이어지면 금액이 아니다 — '2026 원주 워크숍' · '2026 원격회의' 를 2,026원으로 읽었다(2026-11-16 검수)
AMOUNT_IN_NAME_RE = re.compile(r"(?<![\d,])(\d{1,3}(?:,\d{3})+|\d+)\s*원(?![가-힣])")
# 이름 끝의 콤마 금액은 '원' 이 없어도 금액 — '261012_(17)_안전한지피유_45,000'(담당자가 폴더 이름에 금액을 적는다 2026-11-11).
# 콤마가 없는 끝 숫자는 건명일 수 있어('회의 2') 보지 않는다
AMOUNT_AT_END_RE = re.compile(r"[\s_]+[(\[]?\s*(\d{1,3}(?:,\d{3})+)\s*[)\]]?\s*$")
EMPTY_BRACKETS_RE = re.compile(r"[\[(（]\s*[\])）]")
# 사용일 — '0915' · '09.15' · '9.15'. 뒤에 '원' 이 오면 금액이다
# 결제 건 폴더 이름 맨 앞의 해가 든 사용일 — '261012_(17)_안전한지피유'(YYMMDD, 담당자 2026-11-11) · '20261012_…'
FULL_DATE_IN_NAME_RE = re.compile(r"^\s*(?:20)?(\d{2})(\d{2})(\d{2})(?=$|[\s_\-(])")
DATE_IN_NAME_RE = re.compile(r"(?<![\d,.])(\d{1,2})\.?(\d{2})(?![\d,]|\s*원)")
CODE_PREFIX_RE = re.compile(r"^\s*(\d{2})\s*(?:_|\.(?=\s*[가-힣])|\s+(?=[가-힣]))\s*")

PERIOD_FULL_RE = re.compile(          # 26-09(09.09. ~ 10.08.)
    r"(?P<yy>\d{4}|\d{2})\s*-\s*(?P<ym>\d{1,2})\s*\(\s*(?P<m1>\d{1,2})\s*\.\s*(?P<d1>\d{1,2})\s*\.?\s*[~∼-]\s*"
    r"(?P<m2>\d{1,2})\s*\.\s*(?P<d2>\d{1,2})\s*\.?\s*\)")
PERIOD_DOTS_RE = re.compile(          # 26.09.09. ~ 10.08. · 26.09.09.~26.10.08. · 2026.09.09 ~ 2026.10.08
    r"(?P<yy>\d{4}|\d{2})\s*\.\s*(?P<m1>\d{1,2})\s*\.\s*(?P<d1>\d{1,2})\s*\.?\s*[~∼\-–—]\s*"
    r"(?:(?P<yy2>\d{4}|\d{2})\s*\.\s*)?(?P<m2>\d{1,2})\s*\.\s*(?P<d2>\d{1,2})\s*\.?")
PERIOD_MONTH_RE = re.compile(r"^\s*(?P<yy>\d{4}|\d{2})\s*-\s*(?P<ym>\d{1,2})\s*(?:카드.*)?$")     # '26-09' 만
# 청구서 폴더 — 이름이 대표적요 그대로(담당자 2026-11-11): '03_[교육연구프로그램개발운영비] 카드 결제 건(26.10.09.~26.11.08.)' ·
# '07_[기업지원협력활동비] 2026학년도 2학기 WE-Meet 회의비 1차 지원 (10.09~10.27.)'. 그 안이 결제 건 폴더 'YYMMDD_(NN)_건명'.
CLAIM_NAME_RE = re.compile(r"^\s*(\d{2})\s*[_.]\s*\[([^\]]{2,40})\]\s*\S")
PERIOD_SHORT_RE = re.compile(r"\(\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s*[~∼\-–—]\s*(\d{1,2})\s*\.\s*(\d{1,2})\s*\.?\s*\)")   # (10.09~10.27.)
# 대괄호 없이 번호만 앞에 둔 청구서 폴더 — '03_SK프로젝트 카드 결제 건(26.11.09.-12.08.)'(담당자 2026-12-16 "비목은 폴더 앞에 숫자만 보고 판단"):
# 비목은 앞 번호로 정한다. 옛 모양의 비목 폴더('09_기타운영경비') · 결제 건 폴더와 가리려고 이름에 기간이 있거나 안에 결제 건 폴더('YYMMDD_…')가 있을 때만.
CLAIM_CODE_RE = re.compile(r"^\s*(\d{2})\s*[_.]\s*(\S.*)$")
ITEM_FOLDER_RE = re.compile(r"^\s*\d{4}(?:\d{2}|\d{4})?\s*_")

RECEIPT_NAME_WORDS = ("영수증", "매출전표", "전표", "카드", "결제", "receipt", "invoice")
# 회의비가 식비가 아니라 다과비인지(담당자 2026-11-11 — 다과비는 회의록등록 창에서 식비청구 '아니오' · 회의비(다과) 칸에 금액).
# 폴더 이름 · 회의록에 '다과' 가 있으면 다과, '식비' · '식대' 면 식비. 없으면 가맹점 이름이 카페 · 빵집 꼴일 때 다과로 보고 알린다.
SNACK_WORDS = ("다과",)
MEAL_WORDS = ("식비", "식대", "식사")
SNACK_SHOP_WORDS = ("카페", "커피", "cafe", "coffee", "베이커리", "bakery", "제과", "디저트", "스타벅스", "starbucks", "투썸", "이디야",
                    "메가커피", "메가엠지씨", "컴포즈", "빽다방", "할리스", "파스쿠찌", "엔제리너스", "탐앤탐스", "폴바셋", "파리바게",
                    "뚜레쥬르", "던킨", "배스킨", "공차", "쥬씨", "더벤티")
RECEIPT_TEXT_WORDS = ("승인번호", "카드번호", "가맹점", "결제금액", "승인금액", "매출전표", "영수증")
MINUTES_NAME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\s+\S+\s+.+\.(hwpx|hwp|docx)$", re.I)
MINUTES_SUFFIXES = (".hwpx", ".hwp", ".docx", ".pdf")
GOODS_NAME_WORDS = ("구매의뢰", "구입의뢰", "물품", "품명", "소모품", "검수", "구입내역")
EXCEL_SUFFIXES = (".xlsx", ".xlsm")
NOT_RECEIPT_WORDS = ("회의록", "서명부", "공문", "계획", "결과", "사진", "구매의뢰")

STRONG_AMOUNT_WORDS = ("승인금액", "결제금액", "합계", "총액", "총금액", "총결제", "청구금액", "받을금액", "결제요청금액")
WEAK_AMOUNT_WORDS = ("금액", "total", "amount")
PAID_AMOUNT_WORDS = ("승인금액", "결제금액", "받을금액", "결제요청금액", "실결제", "최종결제")
# 외화 금액 — 통화 기호 · 이름 바로 곁의 숫자
FOREIGN_RE = re.compile(r"(?:US\s*\$|\$|€|£|¥|\b(?:USD|EUR|JPY|GBP|CNY)\b)\s*\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s*(?:USD|EUR|JPY|GBP|CNY)\b",
                        re.IGNORECASE)
MONEY_RE = re.compile(r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?\s*원|(?<![\d.,])(\d{1,3}(?:,\d{3})+)(?![\d,])")
DATE_RE = re.compile(r"(20\d{2})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})")
CARD_NO_RE = re.compile(r"카\s*드\s*번\s*호\s*[:：]?\s*([0-9*Xx×\-\s]{8,30})")
APPROVAL_RE = re.compile(r"승\s*인\s*번\s*호\s*[:：]?\s*(\d{6,12})")
MERCHANT_RE = re.compile(r"(?:가맹점\s*명|가맹점(?!\s*주\s*소)|상\s*호\s*명?|판매자\s*상호)\s*[:：]?\s*([^\n]+)")
ADDRESS_RE = re.compile(r"(?:가맹점\s*)?주\s*소\s*[:：]?\s*([^\n]+)")

# 시 · 군(과 특별 · 광역시) 이름 — 회의 장소와 가맹점 주소를 '도 · 시' 수준에서 맞춰 보려고(담당자 2026-10-20: 회의비 공문 장소(춘천시 정도)와
# 카드매출전표 가맹점 주소(도 · 시)가 상이하면 안 된다). 전국 시 이름 + 특별 · 광역시 + 강원 군. 없는 이름은 '모름' 이 될 뿐 틀리게 고르지 않는다.
REGION_NAMES = (
    "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종",
    "수원", "성남", "의정부", "안양", "부천", "광명", "평택", "동두천", "안산", "고양", "과천", "구리", "남양주", "오산", "시흥", "군포",
    "의왕", "하남", "용인", "파주", "이천", "안성", "김포", "화성", "양주", "포천", "여주",
    "춘천", "원주", "강릉", "동해", "태백", "속초", "삼척", "홍천", "횡성", "영월", "평창", "정선", "철원", "화천", "양구", "인제", "고성", "양양",
    "청주", "충주", "제천", "천안", "공주", "보령", "아산", "서산", "논산", "계룡", "당진", "전주", "군산", "익산", "정읍", "남원", "김제",
    "목포", "여수", "순천", "나주", "광양", "포항", "경주", "김천", "안동", "구미", "영주", "영천", "상주", "문경", "경산",
    "창원", "진주", "통영", "사천", "김해", "밀양", "거제", "양산", "제주", "서귀포",
)
REGION_RE = re.compile(r"(?<![가-힣])(" + "|".join(sorted(REGION_NAMES, key=len, reverse=True)) + r")"
                       r"(?:특별자치시|특별자치도|특별시|광역시|시|군|캠퍼스)?(?=$|[^가-힣]|에서|에|의|으로|로|역|시내|소재)")
# 회의 장소에 시 · 군이 없을 때(대개 '사업단 회의실' 처럼 학교 안) 보는 곳 — 사업단이 있는 곳
HOME_REGION = "춘천"
PLACE_LINE_RE = re.compile(r"(?:장\s*소|회의\s*장소|개최\s*장소|일시\s*및\s*장소)\s*[:：]?\s*([^\n]+)")


# ── 기간 · 이름 ──────────────────────────────────────────────────────
def _year(yy: str) -> int:
    return int(yy) if len(yy) == 4 else 2000 + int(yy)


def _date(year: int, month: int, day: int) -> dt.date | None:
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def parse_period(name: str) -> tuple[dt.date, dt.date] | None:
    """기간 폴더 이름 → (시작일, 끝일). '26-09(09.09. ~ 10.08.)' · '26.09.09. ~ 10.08.' · '26-09'(9일 ~ 다음 달 8일). 못 읽으면 None.
    끝 달이 시작 달보다 작으면 해를 넘긴 것('25-12(12.09. ~ 01.08.)')."""
    hit = PERIOD_FULL_RE.search(name) or PERIOD_DOTS_RE.search(name)
    if hit:
        year = _year(hit.group("yy"))
        m1, d1, m2, d2 = (int(hit.group(k)) for k in ("m1", "d1", "m2", "d2"))
        if "ym" in hit.groupdict() and hit.group("ym") and int(hit.group("ym")) != m1 and m1 == 12 and int(hit.group("ym")) == 1:
            year -= 1            # '27-01(12.09. ~ 01.08.)' 처럼 결제 달로 이름을 단 경우
        year2 = _year(hit.group("yy2")) if hit.groupdict().get("yy2") else year + (1 if m2 < m1 else 0)
        start, end = _date(year, m1, d1), _date(year2, m2, d2)
        return (start, end) if start and end and start <= end else None
    hit = PERIOD_MONTH_RE.match(name)
    if hit:
        year, month = _year(hit.group("yy")), int(hit.group("ym"))
        start = _date(year, month, START_DAY)
        end = _date(year + (month == 12), month % 12 + 1, START_DAY - 1)
        return (start, end) if start and end else None
    return None


@dataclass
class ClaimName:
    code: str
    bracket: str          # 대괄호 안 비목 이름(폴더에 적힌 그대로)
    note: str = ""        # 대괄호 안 이름이 번호의 비목과 다르면


def claim_name(name: str, folder: str = "") -> ClaimName | None:
    """청구서 폴더 이름(= 대표적요) '03_[비목명] …' · '03_SK프로젝트 카드 결제 건(…)' → 비목 번호(앞 번호). 청구서 폴더가 아니면 None.
    대괄호 안 이름이 번호와 다른 비목이거나 읽히지 않으면(오타 등) 알린다 — 폴더 이름이 그대로 ERP 대표적요가 된다.
    대괄호가 없으면 앞 번호만 보되, 이름에 기간이 있거나 안(folder)에 결제 건 폴더가 있을 때만 청구서 폴더로 본다."""
    hit = CLAIM_NAME_RE.match(name or "")
    if not hit:
        return _numbered_claim(name or "", folder)
    if hit.group(1) not in CATEGORY_CODES:
        return None
    code, bracket = hit.group(1), hit.group(2).strip()
    named = category_code(bracket)
    if not named:
        found = notice_mod.categories_in(bracket)
        named = found[0] if len(found) == 1 else ""
    note = ""
    if named != code:
        known = category_short(code)
        note = (f"대표적요의 [{bracket}] 가 {code} 비목 이름({known})과 다름 — 폴더 이름이 그대로 ERP 대표적요가 되니 오타인지 확인"
                if not named else f"대표적요의 번호 {code} 와 [{bracket}]({named}) 의 비목이 다름 — 폴더 이름을 확인")
    return ClaimName(code, bracket, note)


def _numbered_claim(name: str, folder: str) -> ClaimName | None:
    hit = CLAIM_CODE_RE.match(name)
    if not hit or hit.group(1) not in CATEGORY_CODES or is_category_folder(name):
        return None                                   # '09_기타운영경비' 는 옛 모양의 비목 폴더
    if claim_period(name, None) or _has_item_folders(folder):
        return ClaimName(hit.group(1), "")
    return None


def _has_item_folders(folder: str) -> bool:
    if not folder:
        return False
    try:
        return any(ITEM_FOLDER_RE.match(n) and os.path.isdir(os.path.join(folder, n)) for n in os.listdir(folder))
    except OSError:
        return False


def claim_period(name: str, parent: tuple[dt.date, dt.date] | None = None) -> tuple[dt.date, dt.date] | None:
    """청구서 폴더의 기간 — '(26.10.09.~26.11.08.)', 해가 없는 '(10.09~10.27.)' 는 위 기간 폴더의 해로. 없으면 위 기간 폴더의 기간."""
    full = parse_period(name)
    if full:
        return full
    hit = PERIOD_SHORT_RE.search(name or "")
    if hit:
        m1, d1, m2, d2 = (int(g) for g in hit.groups())
        today = dt.date.today()
        year = parent[0].year if parent else today.year
        start = _date(year, m1, d1)
        if start and parent and (parent[0] - start).days > 60:
            start = _date(year + 1, m1, d1)               # 위 기간이 12월이고 이 청구서가 1월인 때
        elif start and not parent and (start - today).days > 120:
            # 위 기간 폴더가 없으면 오늘의 해 — 1월에 지난해 11월 · 12월 결제를 청구하면 앞으로 올 기간이 되어 모든 건이 '목록에 없음' 이었다(2026-11-16 검수)
            start = _date(year - 1, m1, d1)
        if start:
            end = _date(start.year + (1 if (m2, d2) < (m1, d1) else 0), m2, d2)
            if end and start <= end:
                return start, end
    return parent


def period_text(start: dt.date, end: dt.date) -> str:
    """대표적요의 기간 글자 — '26.09.09.~26.10.08.'(지난 청구서 꼴)."""
    return f"{start:%y.%m.%d}.~{end:%y.%m.%d}."


def category_short(code: str) -> str:
    """대표적요 괄호 안의 비목 이름 — 실제 청구서 `09_[그밖의사업운영경비] 카드 결제 건(26.10.0…` · `03_[교육연구프로그램개발운영비] …`
    (ERP 대시보드 알림 실측 2026-10-20). ERP 보기('기타운영경비')가 아니라 보관 폴더식 이름(naming.BIMOK_NM)에서 점 · 띄어쓰기를 뺀 것이다."""
    return re.sub(r"[\s·ㆍ・]", "", BIMOK_NM.get(code, "") or CATEGORY_CODES.get(code, ""))


def main_summary(code: str, start: dt.date | None, end: dt.date | None) -> str:
    if not code or not start or not end:
        return ""
    return f"{code}_[{category_short(code)}] 카드 결제 건({period_text(start, end)})"


def _category_of(text: str, strict: bool = False) -> str:
    """이름 앞부분(비목 이름 · '09_기타운영경비' · '09') → 비목 번호. 모르면 ''.
    strict 면 비목 이름과 똑같아야 한다(폴더 이름 전체가 비목인지 볼 때 — '기타운영경비 사업단 회의' 는 비목 폴더가 아니다)."""
    text = text.strip()
    if not text:
        return ""
    hit = CODE_PREFIX_RE.match(text + " ")
    number = hit.group(1) if hit and hit.group(1) in CATEGORY_CODES else ""
    rest = text[hit.end():].strip() if hit else text
    code = category_code(rest) if rest else ""
    if not code and rest and not strict:
        found = notice_mod.categories_in(rest)
        code = found[0] if len(found) == 1 else ""
    if number:
        if code and code != number:
            return ""                    # '03_기타운영경비' 처럼 번호와 이름이 다르면 못 정함
        return number if (code or not rest or not strict) else ""
    return code


def is_category_folder(name: str) -> bool:
    """비목 이름만 있는 폴더('기타운영경비' · '09_기타운영경비') — 그 아래가 결제 건 폴더다."""
    return not _date_token(name) and bool(_category_of(name, strict=True))


@dataclass
class ItemName:
    code: str = ""
    used: dt.date | None = None
    title: str = ""
    amount: int | None = None
    req_div: str = ""
    head: str = ""          # 사용일 앞 글자(비목 자리) — 비목을 못 읽었을 때 알림에 쓴다
    mmdd: tuple[int, int] | None = None     # 이름의 사용일(월, 일) — 기간을 못 읽어도 결제 건 폴더인지는 이것으로
    div_word: str = ""      # 이름에서 읽은 청구종류 글자(비목명 뒤 · 괄호 표시)
    div_note: str = ""      # 청구종류로 보이는데 정하지 못한 까닭(같은 이름 둘 등)


def req_div_of(text: str) -> tuple[str, str]:
    """청구종류 글자 → (청구구분 번호, 못 정한 까닭). '회의비' · '(17)' · '17회의비' · '회의비(17)' · '식대'. 청구종류가 아니면 ('', '')."""
    word = normnm(text)
    if not word:
        return "", ""
    if word in REQ_DIV_WORDS:
        return REQ_DIV_WORDS[word], ""
    if word in REQ_DIV_TWINS:
        return "", f"청구종류 '{text.strip()}' 은 ERP 에 " + " · ".join(f"({c})" for c in REQ_DIV_TWINS[word]) + " 둘 — 이름에 (87) 처럼 번호를 적어 주세요"
    hit = DIV_TOKEN_RE.match(re.sub(r"\s+", "", str(text)))
    if hit:
        number, rest = hit.group(1), normnm(hit.group(2))
        if number in REQ_DIV_NAMES and (not rest or rest == normnm(REQ_DIV_NAMES[number]) or REQ_DIV_WORDS.get(rest) == number
                                        or number in REQ_DIV_TWINS.get(rest, ())):
            return number, ""
    tail = re.match(r"^(.*?)\(?(\d{2,3})\)?$", re.sub(r"\s+", "", str(text)))     # '회의비(17)'
    if tail and tail.group(1) and tail.group(2) in REQ_DIV_NAMES:
        number, rest = tail.group(2), normnm(tail.group(1))
        if rest == normnm(REQ_DIV_NAMES[number]) or REQ_DIV_WORDS.get(rest) == number or number in REQ_DIV_TWINS.get(rest, ()):
            return number, ""
    return "", ""


def _split_div(head: str) -> tuple[str, str, str, str]:
    """사용일 앞 글자 '<비목명> <청구종류>' → (비목 자리, 청구구분, 읽은 글자, 못 정한 까닭). 뒤쪽 낱말 1~3개를 청구종류로 보되,
    떼고 남은 글자가 비목으로 읽히거나(비어 있으면 위 비목 폴더) 할 때만 뗀다 — 비목 이름 안의 낱말을 잘못 떼지 않게."""
    words = head.split()
    for size in (3, 2, 1):
        if len(words) < size:
            continue
        tail = " ".join(words[-size:])
        code, note = req_div_of(tail)
        if not (code or note):
            continue
        rest = " ".join(words[:-size])
        if rest.strip(" _-") and not _category_of(rest.strip(" _-")):
            continue
        return rest, code, tail, note
    # 띄어 쓰지 않은 '기타운영경비회의비' — 끝이 청구종류 이름이고 앞이 비목이면
    squashed = normnm(head)
    for word in sorted(set(REQ_DIV_WORDS) | set(REQ_DIV_TWINS), key=len, reverse=True):
        if len(word) >= 2 and squashed.endswith(word) and len(squashed) > len(word):
            for cut in range(len(head) - 1, 0, -1):
                if normnm(head[cut:]) == word:
                    rest = head[:cut]
                    if _category_of(rest.strip(" _-")):
                        code, note = req_div_of(head[cut:])
                        return rest, code, head[cut:].strip(), note
                    break
    return head, "", "", ""


def parse_item_name(name: str, period: tuple[dt.date, dt.date] | None = None) -> ItemName:
    """결제 건 폴더 이름을 나눈다. 지금 꼴(담당자 2026-11-11)은 'YYMMDD_(NN)_건명' — '261012_(17)_안전한지피유'(비목은 청구서 폴더의 것).
    옛 꼴 '<비목명> [청구종류] MMDD <건명> [금액원] [회의비]' 도 읽는다 — 그때 사용일 해는 기간에서 정한다."""
    out = ItemName()
    rest = name
    for hit in list(TAG_RE.finditer(rest)):
        code, note = req_div_of(hit.group(1))
        if code or note:
            if code:
                out.req_div = out.req_div or code
            out.div_word = out.div_word or hit.group(1).strip()
            out.div_note = out.div_note or note
            rest = rest.replace(hit.group(0), " ")
    amount = AMOUNT_IN_NAME_RE.search(rest) or AMOUNT_AT_END_RE.search(rest)
    if amount:
        out.amount = parse_amount(amount.group(1))
        rest = rest[:amount.start()] + " " + rest[amount.end():]
        rest = EMPTY_BRACKETS_RE.sub(" ", rest)                  # '건명(45,000원)' 의 남은 괄호
    full = FULL_DATE_IN_NAME_RE.match(rest)
    used = _date(2000 + int(full.group(1)), int(full.group(2)), int(full.group(3))) if full else None
    if used:
        out.mmdd = (used.month, used.day)
        out.used = used
        out.title = re.sub(r"\s+", " ", rest[full.end():]).strip(" _-")
        return out
    date_hit = _item_date(rest)
    if date_hit:
        out.mmdd = (int(date_hit.group(1)), int(date_hit.group(2)))
        out.head = rest[:date_hit.start()].strip(" _-")
        head, div, word, note = _split_div(out.head)
        if div or note:
            out.head = head.strip(" _-")
            out.req_div = out.req_div or div
            out.div_word = out.div_word or word
            out.div_note = out.div_note or note
        out.code = _category_of(out.head)
        out.used = _use_date(int(date_hit.group(1)), int(date_hit.group(2)), period)
        out.title = re.sub(r"\s+", " ", rest[date_hit.end():]).strip(" _-")
    else:
        out.title = re.sub(r"\s+", " ", rest).strip(" _-")
    return out


def _date_token(text: str):
    for hit in DATE_IN_NAME_RE.finditer(text):
        if 1 <= int(hit.group(1)) <= 12 and 1 <= int(hit.group(2)) <= 31:
            return hit
    return None


def _item_date(text: str):
    """결제 건 이름의 사용일 — 청구종류 번호 '120'(연구장비통합계정적립)은 '1월 20일' 로도 읽히므로, 따로 떨어진 청구종류 번호 뒤에
    다른 날짜가 있으면 그 번호는 건너뛴다('기타운영경비 120 1015 …')."""
    hits = [h for h in DATE_IN_NAME_RE.finditer(text) if 1 <= int(h.group(1)) <= 12 and 1 <= int(h.group(2)) <= 31]
    for index, hit in enumerate(hits):
        alone = (hit.start() == 0 or text[hit.start() - 1].isspace()) and (hit.end() == len(text) or text[hit.end()].isspace())
        if alone and hit.group(0) in REQ_DIV_NAMES and index + 1 < len(hits):
            continue
        return hit
    return None


def _use_date(month: int, day: int, period: tuple[dt.date, dt.date] | None) -> dt.date | None:
    if not period:
        return None
    start, end = period
    for year in sorted({start.year, end.year}):
        found = _date(year, month, day)
        if found and start <= found <= end:
            return found
    # 기간 밖 — 시작 달 이후면 시작 해, 아니면 끝 해(사람에게 알린다)
    return _date(start.year if month >= start.month else end.year, month, day)


# ── 서류 읽기 ────────────────────────────────────────────────────────
def pdf_text(path: str, pages: int = 3) -> str:
    """PDF 글자(pypdf). 스캔 PDF · 깨진 PDF 는 ''."""
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages[:pages])
    except Exception:  # noqa: BLE001 — 못 읽는 PDF 는 빈 글
        return ""


# 영수증이 다른 서류의 한 쪽에 붙어 있을 때 — 학생이 낸 회의록 PDF · 공문 · 결과보고의 뒤쪽(2026-12-14 실제 — 회의록 PDF 2쪽의 카드 영수증을
# 못 보고 공문의 계획 금액을 썼다, 담당자 "이걸 못읽어?"). 쪽 하나에 이 낱말이 둘 이상이면 그 쪽은 영수증으로 읽는다
RECEIPT_PAGE_WORDS = ("승인번호", "승인일시", "승인일자", "카드번호", "카드사", "카드종류", "가맹점", "결제금액", "승인금액", "매출전표",
                      "할부", "거래일시", "결제일시")
RECEIPT_PAGES = 12              # 쪽마다 볼 쪽 수(PDF 하나에)
RECEIPT_PAGE_FILES = 8          # 쪽마다 볼 PDF 수(결제 건 폴더 하나에)
# 그림이 든 쪽 — 로고 같은 작은 그림은 빼고 영수증 · 결제 화면 캡처 · 사진만(픽셀)
PICTURE_MIN_SIDE = 150
PICTURE_MIN_AREA = 120_000
# 결제 금액이 아니라 계획 금액일 수 있는 출처 — 이 금액이면 영수증을 AI 로 한 번 더 본다(card_ai.needs). 공문 · 계획(안)의 금액은 아예
# 금액으로 쓰지 않는다(plan_amount — 담당자 2026-12-15 "계획안 금액은 무시하고"). '공문' 은 그 전에 읽은 결과 · 고친 값을 알아보려고 남긴다
PLAN_SOURCES = ("공문", "물품 표")


def pdf_pages(path: str, pages: int = RECEIPT_PAGES) -> list[str]:
    """PDF 쪽마다 글자(pypdf). 못 읽으면 []."""
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        return [(page.extract_text() or "") for page in reader.pages[:pages]]
    except Exception:  # noqa: BLE001 — 못 읽는 PDF 는 빈 목록
        return []


def _page_texts(read_text, path: str, pages: int = RECEIPT_PAGES) -> list[str]:
    """쪽마다 글자 — 시험의 가짜 읽기는 쪽을 '\f' 로 나눠 준다."""
    if read_text is pdf_text:
        return pdf_pages(path, pages)
    return _read_pages(read_text, path, pages).split("\f")


def _has_picture(resources, depth: int = 0) -> bool:
    try:
        resources = resources.get_object() if resources is not None else None
        xobjects = resources.get("/XObject") if resources else None
        xobjects = xobjects.get_object() if xobjects is not None else None
    except Exception:  # noqa: BLE001
        return False
    if not xobjects:
        return False
    for name in list(xobjects.keys()):
        try:
            obj = xobjects[name].get_object()
            kind = obj.get("/Subtype")
            if kind == "/Image":
                width, height = int(obj.get("/Width") or 0), int(obj.get("/Height") or 0)
                if min(width, height) >= PICTURE_MIN_SIDE and width * height >= PICTURE_MIN_AREA:
                    return True
            elif kind == "/Form" and depth < 3 and _has_picture(obj.get("/Resources"), depth + 1):
                return True
        except Exception:  # noqa: BLE001 — 깨진 그림 사전은 건너뛴다
            continue
    return False


def pdf_pictures(path: str, pages: int = RECEIPT_PAGES) -> list[int]:
    """큰 그림이 든 쪽(1부터) — 글자로 못 읽는 영수증 · 결제 화면 캡처가 회의록 · 공문 PDF 에 그림으로 붙은 자리를 AI · 사람에게 알려 준다.
    그림을 풀지 않고 쪽의 그림 사전(/XObject — 그 안의 Form 도 세 단계까지)에 적힌 가로 · 세로만 본다. 못 읽으면 []."""
    if not str(path).lower().endswith(".pdf"):
        return []
    try:
        import pypdf
        reader = pypdf.PdfReader(str(path))
        return [number for number, page in enumerate(reader.pages[:pages], 1) if _has_picture(page.get("/Resources"))]
    except Exception:  # noqa: BLE001
        return []


def receipt_page(text: str) -> bool:
    """쪽 하나의 글자가 카드 영수증 · 매출전표 같은지 — 영수증 낱말이 둘 이상."""
    flat = re.sub(r"\s+", "", text or "")
    return sum(1 for w in RECEIPT_PAGE_WORDS if w in flat) >= 2


@dataclass
class Receipt:
    path: str = ""
    amount: int | None = None
    card_last: str = ""
    approval: str = ""
    merchant: str = ""
    used: dt.date | None = None
    address: str = ""           # 가맹점 주소 — 회의비는 회의 장소와 같은 도 · 시여야 한다(region_conflict)
    page: int = 0               # 다른 서류(회의록 · 공문 PDF)의 몇째 쪽에서 읽었나 — 0 이면 영수증 파일 자체
    foreign: str = ""           # 외화 영수증의 금액('USD 550.00') — 원화 금액은 카드 결제 건에서(금액으로 쓰지 않는다)


def _money_in(line: str) -> list[int]:
    out = []
    for hit in MONEY_RE.finditer(line):
        value = parse_amount(hit.group(1) or hit.group(2))
        if value:
            out.append(value)
    return out


def read_receipt(text: str, path: str = "") -> Receipt:
    """카드 영수증 · 매출전표 글자에서 금액(합계 · 승인금액 줄의 가장 큰 값) · 카드 뒷자리 · 승인번호 · 가맹점 · 날짜."""
    out = Receipt(path=path)
    lines = [line.strip() for line in text.splitlines()]
    paid: list[int] = []
    strong: list[int] = []
    weak: list[int] = []
    for i, line in enumerate(lines):
        flat = line.replace(" ", "").lower()
        # 실제로 결제한 금액 줄이 먼저 — '주문금액 합계 48,000 / 쿠폰 할인 -3,000 / 결제금액 45,000' 을 48,000 으로 읽어
        # 승인번호까지 맞는 결제 건을 금액이 다르다고 버렸다(2026-11-16 검수)
        bucket = (paid if any(w in flat for w in PAID_AMOUNT_WORDS) else strong if any(w in flat for w in STRONG_AMOUNT_WORDS)
                  else weak if any(w in flat for w in WEAK_AMOUNT_WORDS) else None)
        if bucket is None or any(w in flat for w in ("공급가", "부가세", "세액", "봉사료", "면세")) and bucket is weak:
            continue
        hit = FOREIGN_RE.search(line)
        if hit and "원" not in line:
            # 외화 금액 줄 — '$1,234.56' 의 1,234 를 원으로 읽지 않는다. 원화 금액은 카드 결제 건에서(가맹점 · 날짜로 고른다)
            out.foreign = out.foreign or hit.group(0).strip()
            continue
        values = _money_in(line)
        if not values and i + 1 < len(lines):
            values = _money_in(lines[i + 1])         # 글자 뽑기에서 값이 다음 줄로 떨어진 PDF
        bucket.extend(values)
    if paid or strong or weak:
        out.amount = max(paid or strong or weak)
    hit = CARD_NO_RE.search(text)
    if hit:
        tail = re.sub(r"[\s\-]", "", hit.group(1))
        if re.search(r"\d{4}$", tail):
            out.card_last = tail[-4:]
    hit = APPROVAL_RE.search(text)
    if hit:
        out.approval = hit.group(1)
    hit = MERCHANT_RE.search(text)
    if hit:
        out.merchant = re.split(r"\s{2,}|사업자|대표자|전화|주소", hit.group(1).strip())[0].strip(" :：")
    hit = ADDRESS_RE.search(text)
    if hit:
        out.address = re.split(r"\s{2,}|전화|TEL|tel|사업자", hit.group(1).strip())[0].strip(" :：")
    for line in lines:
        if any(w in line.replace(" ", "") for w in ("거래일", "승인일", "결제일", "일시", "일자", "이용일")):
            found = DATE_RE.search(line)
            if found:
                out.used = _date(*(int(x) for x in found.groups()))
                break
    if out.used is None:
        found = DATE_RE.search(text)
        out.used = _date(*(int(x) for x in found.groups())) if found else None
    return out


def looks_like_receipt(text: str) -> bool:
    flat = text.replace(" ", "")
    return sum(1 for w in RECEIPT_TEXT_WORDS if w in flat) >= 1


def regions_in(text: str) -> list[str]:
    """글에 나온 시 · 군 이름(나온 차례, 겹치지 않게)."""
    out: list[str] = []
    for hit in REGION_RE.finditer(text or ""):
        if hit.group(1) not in out:
            out.append(hit.group(1))
    return out


def address_region(address: str) -> str:
    """가맹점 주소 → 시 · 군('강원 춘천시 공지로…' → 춘천, '서울특별시 강남구…' → 서울). 모르면 ''."""
    found = regions_in(address)
    return found[0] if found else ""


def meeting_region(place: str = "", notice_text: str = "") -> tuple[str, str]:
    """회의 장소의 시 · 군과 그 근거. 회의록 '회의장소' → 공문의 '장소' 줄 → 공문 전체(하나만 나올 때) → 사업단 소재지(HOME_REGION)."""
    found = regions_in(place)
    if found:
        return found[0], "회의록 회의장소"
    for line in PLACE_LINE_RE.findall(notice_text or ""):
        found = regions_in(line)
        if found:
            return found[0], "공문 장소"
    found = regions_in(notice_text)
    if len(found) == 1:
        return found[0], "공문"
    return HOME_REGION, "장소에 시 · 군이 없어 사업단 소재지로 봄"


def region_conflict(meeting: str, merchant_address: str) -> str:
    """회의비 — 회의 장소와 가맹점 주소의 시 · 군이 다르면 그 글, 같거나 주소를 모르면 ''(담당자 2026-10-20)."""
    shop = address_region(merchant_address)
    if not meeting or not shop or meeting == shop:
        return ""
    return f"회의 장소({meeting})와 가맹점 주소({shop})의 지역이 다름 — 회의비 증빙으로 쓸 수 없음(담당자 규칙)"


@dataclass
class Minutes:
    path: str = ""
    amount: int | None = None
    merchant: str = ""
    used: dt.date | None = None
    place: str = ""              # 회의장소 칸 — 실제 회의한 곳(식당이 아니다)
    agenda: str = ""             # 회의안건 → ERP 회의록등록 #CFRC_PURS(회의목적)
    start: str = ""              # 회의일시의 시각 'HH:MM' → #CFRC_ST_DTM · #CFRC_END_DTM
    end: str = ""
    end_guessed: bool = False    # 끝 시각이 회의록에 없어 시작 + 1시간으로 둠(MEETING_HOURS)
    # 칸마다 어디서 왔나 — 'hwpx'(회의록 생성의 .hwpx · .docx) · 'ai'(AI 가 읽음) · 'guess'(시작 + 1시간).
    # 미리 보기가 '무엇이 어디서 왔고 무엇을 확인할지' 를 칸마다 보이게(담당자 2026-11-11 "한눈에 뭐가 입력되고 뭐가 확인이 필요한 건지")
    sources: dict[str, str] = field(default_factory=dict)
    content: list[str] = field(default_factory=list)                    # 회의내용 문단 → #CFRC_CONT
    attendees: list[tuple[str, str]] = field(default_factory=list)      # (소속, 이름) — 이름이 빈 칸은 뺀다
    # 참석자의 학번 · 사번(띄어쓰기 뺀 이름 → 번호)과 그 출처 — ERP 에서 사람을 번호로 먼저 찾는다(담당자 2026-11-11, idnums)
    numbers: dict[str, str] = field(default_factory=dict)
    number_from: dict[str, str] = field(default_factory=dict)
    # 번호를 회의록 파일이 아닌 다른 서류(결제 건 폴더의 서명부 · 명단 · 청구서 폴더의 신청 엑셀)에서 찾은 사람(띄어쓰기 뺀 이름) —
    # 회의참석자 등록은 회의록 명단의 그 사람 줄에 적힌 학번 · 사번만 본다(담당자 2026-12-18). 이 번호는 미리 보기 · 확인할 것에 알리기만 한다
    side_numbers: set = field(default_factory=set)
    # 회의록이 따로 없어 결과보고 · 서명부 · 계획(또는 AI 가 그 문서들)로 명단을 읽었다 — 그 명단에는 학번 · 사번이 없을 수 있어 번호 없는 사람도
    # 내부참석자를 이름으로 찾는다(담당자 2026-12-18 "회의록이 없다면 결과보고나 서명부에 명단이 있을텐데 … 그럴땐 내부참석자도 이름으로 검색하기")
    stand_in: bool = False


# 회의록등록 창의 칸 이름 — 미리 보기 · 확인할 것 글에 쓴다
MEETING_LABELS = {"used": "회의일자", "start": "시작 시각", "end": "끝 시각", "place": "장소", "agenda": "목적(안건)",
                  "content": "내용", "attendees": "참석자"}
SOURCE_TEXT = {"hwpx": "회의록(.hwpx)", "pdf": "회의록 PDF 글자", "ai": "AI 가 회의록에서 읽음", "guess": "시작 + 1시간(끝 시각이 회의록에 없음)",
               "event": "특강 · 행사 문서(결과보고 · 계획 · 서명부) 글자", "edit": "미리 보기에서 고침"}


def _squash(text) -> str:
    """이름 열쇠 — 띄어쓰기를 뺀 것(idnums.numbers_for_names 와 같다)."""
    return re.sub(r"\s+", "", str(text or ""))


def mark_sources(minutes: "Minutes", source: str) -> None:
    """값이 있는 칸마다 출처를 적는다(이미 적힌 칸은 그대로)."""
    for key in MEETING_LABELS:
        if getattr(minutes, key) and key not in minutes.sources:
            minutes.sources[key] = source


def ai_keys(minutes: "Minutes | None") -> list[str]:
    """AI 가 채운 칸 — 사람이 회의록등록 창에서 맞는지 볼 것."""
    return [key for key in MEETING_LABELS if minutes is not None and minutes.sources.get(key) == "ai"]


EXTRA_LABEL = "기타"            # 회의록 표 맨 아래 영수증 칸의 라벨(minutes/receipt.EXTRA_LABEL)
MINUTES_LABELS = ("사 업 명", "회의안건", "회의일시", "회의장소", "회의비 사용처", "금액", "참석자", "소속", "이름")
CONTENT_LABEL = "회의내용"
TIME_RE = re.compile(r"(\d{1,2})\s*[:시]\s*(\d{2})?")
# 회의일시에 시각이 하나뿐이면 그것이 시작 — 끝 시각은 회의를 1시간으로 보고 정한다(담당자 2026-11-11
# "종료시간이 없을 경우 회의시간을 1시간으로 보고 종료시간을 1시간 책정해서 입력")
MEETING_HOURS = 1


def end_after(start: str, hours: int = MEETING_HOURS) -> str:
    """'HH:MM' 에 hours 를 더한 끝 시각 — 자정을 넘으면 23:59(ERP 는 같은 날의 시각만 받는다). 못 읽으면 ''."""
    hit = re.fullmatch(r"(\d{1,2}):(\d{2})", start or "")
    if not hit:
        return ""
    minutes = int(hit.group(1)) * 60 + int(hit.group(2)) + hours * 60
    return "23:59" if minutes >= 24 * 60 else f"{minutes // 60:02d}:{minutes % 60:02d}"


def fill_end(minutes: "Minutes | None") -> None:
    """시작 시각만 있으면 끝 시각을 시작 + 1시간으로(end_guessed 표시)."""
    if minutes is not None and minutes.start and not minutes.end:
        minutes.end = end_after(minutes.start)
        minutes.end_guessed = bool(minutes.end)
        if minutes.end:
            minutes.sources["end"] = "guess"


def minutes_texts(path: str) -> list[str]:
    """회의록(.hwpx · .docx) 글자 조각 — 표 칸마다 하나. 회의록 생성(13절)이 만든 꼴. 못 읽으면 []."""
    lower = path.lower()
    member, tag = ("Contents/section0.xml", "hp:t") if lower.endswith(".hwpx") else \
        ("word/document.xml", "w:t") if lower.endswith(".docx") else ("", "")
    if not member:
        return []
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read(member).decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return []
    return [html.unescape(t).strip() for t in re.findall(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", xml, re.S)]


def read_minutes(path: str) -> Minutes:
    """회의록의 '금액' · '회의비 사용처' · '회의일시' 칸 — 라벨 바로 다음 글자가 값(비어 있으면 다음 라벨이 온다)."""
    out = Minutes(path=path)
    texts = [t for t in minutes_texts(path) if t]

    def value(label: str) -> str:
        for i, text in enumerate(texts):
            if text.replace(" ", "") == label.replace(" ", "") and i + 1 < len(texts):
                nxt = texts[i + 1]
                return "" if nxt in MINUTES_LABELS else nxt
        return ""

    out.amount = parse_amount(value("금액")) if value("금액") else None
    out.merchant = value("회의비 사용처")
    out.place = value("회의장소")
    out.agenda = value("회의안건")
    when = value("회의일시")
    found = DATE_RE.search(when)
    out.used = _date(*(int(x) for x in found.groups())) if found else None
    # 'YYYY. M. D. (요일) HH:MM ~ HH:MM'(minutes/schema.py) — 날짜를 뗀 뒤의 시각 둘
    times = [f"{int(h):02d}:{m or '00'}" for h, m in TIME_RE.findall(when[found.end():] if found else when) if int(h) < 24]
    if times:
        out.start, out.end = times[0], times[1] if len(times) > 1 else ""
    people, out.content = minutes_rows(path)
    out.attendees = [(org, name) for org, name, _no in people]
    for _org, name, no in people:
        if no:
            out.numbers[_squash(name)] = no
            out.number_from[_squash(name)] = "회의록 표"
    mark_sources(out, "hwpx")
    return out


# ── AI 가 읽은 것(card_ai 의 캐시) → 영수증 · 회의록 ─────────────────────────
def _ai_path(folder: str, name: str) -> str:
    """AI 가 적은 파일 이름 → 그 결제 건 폴더 안의 실제 파일(없거나 폴더 밖이면 '')."""
    if not name:
        return ""
    base = os.path.normpath(folder)
    path = os.path.normpath(os.path.join(base, name))
    return path if path.startswith(base + os.sep) and os.path.isfile(path) else ""


def _iso_day(text: str) -> dt.date | None:
    found = DATE_RE.search(str(text or ""))
    return _date(*(int(x) for x in found.groups())) if found else None


def _hhmm(text: str) -> str:
    """'9:00' · '14시 30분' · '14:30:00' → 'HH:MM'. 못 읽으면 ''."""
    hit = TIME_RE.search(str(text or ""))
    if not hit or int(hit.group(1)) >= 24:
        return ""
    return f"{int(hit.group(1)):02d}:{hit.group(2) or '00'}"


# 원화 카드 결제로 보기 어려운 금액 — AI 가 외화 영수증($550.00)의 금액을 원으로 적은 것일 수 있다(2026-12-15 실제: 클로드 구독 영수증을
# 550원으로 읽어 그날 결제 738,906원을 못 골랐다). 이보다 적으면 금액으로 쓰지 않고 가맹점 · 날짜로 고른다
KRW_MIN = 1_000


def _ai_receipts(ai: dict | None, folder: str) -> list[Receipt]:
    out = []
    for raw in (ai or {}).get("receipts") or []:
        if not isinstance(raw, dict):
            continue
        amount = raw.get("amount") if isinstance(raw.get("amount"), int) else None
        foreign = str(raw.get("foreign") or "")
        if amount is not None and amount < KRW_MIN and not foreign:
            foreign, amount = f"{amount:,}(원화가 아닐 수 있음)", None
        out.append(Receipt(path=_ai_path(folder, str(raw.get("file") or "")), amount=amount,
                           card_last=str(raw.get("cardLast4") or ""), approval=re.sub(r"\D", "", str(raw.get("approvalNo") or "")),
                           merchant=str(raw.get("merchant") or ""), used=_iso_day(raw.get("date")), address=str(raw.get("address") or ""),
                           foreign=foreign))
    return out


def _ai_minutes(ai: dict | None, folder: str) -> Minutes | None:
    raw = (ai or {}).get("meeting")
    if not isinstance(raw, dict):
        return None
    content = [str(p).strip() for p in raw.get("content") or [] if str(p).strip()]
    raw_people = [p for p in raw.get("attendees") or [] if isinstance(p, dict) and str(p.get("name") or "").strip()]
    people = [(str(p.get("org") or "").strip(), str(p.get("name") or "").strip()) for p in raw_people]
    out = Minutes(path=_ai_path(folder, str(raw.get("file") or "")), used=_iso_day(raw.get("date")),
                  place=str(raw.get("place") or "").strip(), agenda=str(raw.get("agenda") or "").strip(),
                  start=_hhmm(raw.get("start")), end=_hhmm(raw.get("end")), content=content, attendees=people)
    for p in raw_people:                     # AI 가 회의록 · 서명부에서 읽은 학번 · 사번(card_ai — 적혀 있을 때만)
        no = idnums.clean(p.get("no"))
        if no:
            key = _squash(p.get("name"))
            out.numbers[key], out.number_from[key] = no, "AI"
    mark_sources(out, "ai")
    return out


def _fill_minutes(minutes: Minutes, ai: Minutes, source: str = "ai") -> None:
    """먼저 읽은 것(회의록 생성의 .hwpx · 회의록 PDF 글자)이 먼저 — 빈 칸만 다음 것(회의록 PDF 글자 · AI)으로."""
    for key in ("used", "place", "agenda", "start", "end", "content", "attendees"):
        if not getattr(minutes, key) and getattr(ai, key):
            setattr(minutes, key, getattr(ai, key))
            minutes.sources[key] = ai.sources.get(key, source)
    for key, no in ai.numbers.items():          # 회의록 표에 번호가 없는 사람만 — AI 가 서명부에서 읽었을 수 있다
        if key not in minutes.numbers:
            minutes.numbers[key], minutes.number_from[key] = no, ai.number_from.get(key, "AI")


MINUTES_PDF_FILES = 6           # 회의록인지 글자로 볼 PDF 수(결제 건 폴더 하나에)
MINUTES_PDF_PAGES = 4           # 회의 내용이 다음 쪽으로 넘어가기도 한다


def _read_pages(read_text, path: str, pages: int) -> str:
    try:
        return read_text(path, pages=pages)
    except TypeError:                                    # 쪽 수를 받지 않는 읽기(시험)
        return read_text(path)


def _without_receipt_pages(read_text, path: str, pages: int) -> str:
    """PDF 글자 — 첫 쪽 뒤의 영수증만 있는 쪽은 뺀다(회의록 · 결과보고 PDF 뒤에 붙은 영수증 글이 회의 내용으로 이어지지 않게, 2026-12-14)."""
    return "\n".join(page for number, page in enumerate(_page_texts(read_text, path, pages))
                     if not (number and receipt_page(page) and not _minutes_page(page)))


def _minutes_page(text: str) -> bool:
    """회의록 칸(일시 · 장소 · 참석자 · 회의내용 …)이 든 쪽인지 — 영수증 쪽이어도 회의록 글이 함께 있으면 버리지 않는다."""
    flat = _squash(text)
    return sum(1 for w in ("회의일시", "회의장소", "참석자", "회의내용", "회의주제", "안건", "논의내용") if w in flat) >= 2


def pdf_minutes(pdfs: list[str], read_text=pdf_text) -> tuple[Minutes | None, list[str]]:
    """학생이 낸 회의록 PDF(한글에서 PDF 로 저장한 표 양식 — 글자가 있다)에서 회의일시 · 장소 · 주제 · 안건 · 내용 · 참석자(학번)를 앱이 읽는다
    (minutes_pdf — 담당자 2026-11-12 "아직 못읽는 것 같습니다" · 회의록 그림). 이름에 '회의록' 이 든 PDF 먼저, 그다음 글자가 회의록 같은 PDF.
    돌려주는 둘째 것은 기록 줄(값 없이 — 찾은 칸 이름 · 못 읽었으면 가린 글 모양)."""
    named = [p for p in pdfs if "회의록" in os.path.basename(p).replace(" ", "")]
    others = [p for p in pdfs if p not in named and not any(w in os.path.basename(p).lower() for w in RECEIPT_NAME_WORDS)
              and not any(w in os.path.basename(p) for w in ("공문", "서명부", "계획", "견적", "사진"))]
    log: list[str] = []
    for path in (named + others)[:MINUTES_PDF_FILES]:
        name = os.path.basename(path)
        # 회의록 뒤쪽에 붙은 영수증 쪽(글자가 있으면)은 회의 내용이 아니다 — 회의 내용 칸이 영수증 글로 이어졌다(2026-12-14). 회의록 칸도 있는 쪽은 그대로
        text = _without_receipt_pages(read_text, path, MINUTES_PDF_PAGES)
        if not text.strip():
            if path in named:
                log.append(f"회의록 PDF 에 글자가 없음(스캔한 그림) — AI 로 읽습니다: {name}")
            continue
        if not minutes_pdf.looks_like(text, name):
            continue
        parsed = minutes_pdf.parse(text)
        if parsed.score() < 2:
            log.append(f"회의록 PDF 의 칸을 글자로 못 나눔 — AI 로 읽습니다: {name} · 글 모양(이름 · 내용은 가림):")
            log += ["    " + line for line in minutes_pdf.shape(text)]
            continue
        out = Minutes(path=path, used=parsed.used, place=parsed.place, agenda=parsed.agenda, start=parsed.start, end=parsed.end,
                      content=list(parsed.content), attendees=[(org, who) for org, who, _no in parsed.people])
        for _org, who, no in parsed.people:
            if no:
                out.numbers[_squash(who)], out.number_from[_squash(who)] = no, name
        mark_sources(out, "pdf")
        # 회의록에 적힌 쓴 금액(회의비 · 사용 금액 …) — 공문의 계획 금액이 아니라 이것으로 결제 건을 고른다(담당자 2026-12-15)
        spent = minutes_pdf.spent_amount(text)
        out.amount = spent.amount
        log.append(f"회의록 PDF 글자로 읽음: {name} — " + " · ".join(parsed.found) + "".join(f" · {n}" for n in parsed.notes)
                   + (f" · 쓴 금액({spent.why})" if spent.amount else ""))
        return out, log
    return None, log


# ── 회의록이 따로 없는 회의비 — 특강 · 행사 계획(안) · 결과보고 · 서명부(담당자 2026-12-14) ────────────────
# "회의록이 따로 있지 않은 회의비가 있습니다. 그런 경우는 특강이나 행사에 회의비가 포함된 경우라서 특강이나 행사 계획안, 결과보고를 첨부할 겁니다.
# 그러면 해당 문서에 있는 정보로 회의록등록을 해주면 됩니다. 보통 참석자 정보는 결과보고에 서명부로 첨부합니다."
# 결과보고(실제로 한 것)가 먼저, 서명부, 계획(안)(계획한 것 — 결과보고에 없는 칸만) 차례로 빈 칸을 채운다. 못 읽은 칸은 AI(card_ai)가.
EVENT_DOC_WORDS = (("결과", 0), ("서명부", 1), ("참석자", 1), ("명단", 1), ("계획", 2), ("특강", 3), ("행사", 3), ("세미나", 3), ("워크숍", 3),
                   ("워크샵", 3), ("간담회", 3), ("설명회", 3), ("포럼", 3), ("교육", 3), ("강연", 3), ("캠프", 3), ("대회", 3))
EVENT_DOC_SUFFIXES = (".pdf", ".hwpx", ".docx")
EVENT_DOC_FILES = 6
EVENT_DOC_PAGES = 10            # 결과보고 뒤에 서명부 · 사진이 붙는다


def _doc_rank(path: str, text_head: str = "") -> int | None:
    """특강 · 행사 문서의 차례(작을수록 먼저) — 이름(없으면 글 첫머리)에 결과 · 서명부 · 계획 · 특강 … 이 든 것. 영수증 · 견적 · 사진은 아니다."""
    name = re.sub(r"\s+", "", os.path.basename(path))
    if any(w in name.lower() for w in RECEIPT_NAME_WORDS) or any(w in name for w in ("견적", "사진", "통장", "사업자")):
        return None
    for source in (name, re.sub(r"\s+", "", text_head[:300])):
        ranks = [rank for word, rank in EVENT_DOC_WORDS if word in source]
        if ranks:
            return min(ranks)
    return None


def _doc_text(path: str, read_text, pages: int = EVENT_DOC_PAGES) -> str:
    lower = path.lower()
    if lower.endswith(".pdf"):
        return _without_receipt_pages(read_text, path, pages)
    return "\n".join(t for t in minutes_texts(path) if t)


def event_docs(files: list[str], skip=(), read_text=pdf_text) -> list[tuple[str, str]]:
    """결제 건 폴더에서 특강 · 행사 문서(결과보고 · 서명부 · 계획(안) …)와 그 글 — 차례대로. skip 은 영수증 · 공문으로 이미 쓴 파일."""
    picked = []
    for path in files:
        if not path.lower().endswith(EVENT_DOC_SUFFIXES) or path in skip or _is_minutes(path):
            continue
        rank = _doc_rank(path)
        text = ""
        if rank is None and path.lower().endswith(".pdf"):
            # 이름에 아무 말이 없는 PDF 는 글 첫머리가 결과보고 · 서명부일 때만 — '… 회의비 지원 계획' 공문을 회의 일시 · 장소로 읽지 않게
            text = _doc_text(path, read_text)
            head = re.sub(r"\s+", "", minutes_pdf.normalize(text)[:400])
            title = re.sub(r"\s+", "", minutes_pdf.normalize(text)[:200])
            rank = 0 if minutes_pdf.doc_title(text) and "결과" in title else 1 if "서명부" in head else None
        if rank is not None:
            picked.append((rank, path, text))
    picked.sort(key=lambda r: (r[0], r[1]))
    return [(path, text or _doc_text(path, read_text)) for _rank, path, text in picked[:EVENT_DOC_FILES]]


def event_minutes(files: list[str], skip=(), read_text=pdf_text) -> tuple[Minutes | None, list[str], list[str]]:
    """특강 · 행사 문서로 회의록등록 칸을 채운 Minutes · 기록 줄(값 없이) · 쓴 파일. 한 칸도 못 읽으면 (None, 기록, 본 파일)."""
    out = Minutes()
    log: list[str] = []
    used: list[str] = []
    seen: list[str] = []
    for path, text in event_docs(files, skip, read_text):
        name = os.path.basename(path)
        seen.append(path)
        if not text.strip():
            log.append(f"특강 · 행사 문서에 글자가 없음(스캔한 그림) — AI 로 읽습니다: {name}")
            continue
        parsed = minutes_pdf.parse(text, kind="event")
        got = Minutes(path=path, used=parsed.used, place=parsed.place, agenda=parsed.agenda, start=parsed.start, end=parsed.end,
                      content=list(parsed.content), attendees=[(org, who) for org, who, _no in parsed.people])
        for _org, who, no in parsed.people:
            if no:
                got.numbers[_squash(who)], got.number_from[_squash(who)] = no, name
        mark_sources(got, "event")
        if not any(getattr(got, key) for key in ("used", "start", "place", "agenda", "content", "attendees")):
            log.append(f"특강 · 행사 문서의 칸을 글자로 못 나눔: {name} · 글 모양(이름 · 내용은 가림):")
            log += ["    " + line for line in minutes_pdf.shape(text)]
            continue
        before = {key: bool(getattr(out, key)) for key in ("used", "start", "place", "agenda", "content", "attendees")}
        _fill_minutes(out, got, "event")
        if not out.path:
            out.path = path
        if any(not before[key] and getattr(out, key) for key in before):
            used.append(path)
        log.append(f"특강 · 행사 문서 글자로 읽음: {name} — " + " · ".join(parsed.found) + "".join(f" · {n}" for n in parsed.notes))
    if not used:
        return None, log, seen
    return out, log, used


def report_spent(files: list[str], skip=(), read_text=pdf_text) -> tuple[int | None, str, list[str]]:
    """결과보고(이름이나 제목에 '결과')에 적힌 실제로 쓴 금액 — (금액, 출처 글, 기록 줄 — 값 없이). 담당자 2026-12-15 "계획안 금액은 무시하고
    회의록이나 결과보고에 있는 금액을 중심으로 찾아서 카드 내역을 선택". 계획(안) · 공문은 보지 않는다."""
    log: list[str] = []
    for path, text in event_docs(files, skip, read_text):
        name = os.path.basename(path)
        if "결과" not in re.sub(r"\s+", "", name) and "결과" not in re.sub(r"\s+", "", minutes_pdf.normalize(text)[:200]):
            continue
        if not text.strip():
            continue
        got = minutes_pdf.spent_amount(text)
        if got.amount:
            log.append(f"결과보고의 쓴 금액: {name} — {got.why}")
            return got.amount, f"결과보고({name})", log
        log.append(f"결과보고에서 쓴 금액을 못 읽음: {name} — {got.why}")
    return None, "", log


def _ai_spent(ai: dict | None) -> tuple[int | None, str]:
    """AI 가 회의록 · 결과보고에서 읽은 쓴 금액(card_ai 4판 — 계획 · 예산이 아닌 것)과 출처 글."""
    raw = (ai or {}).get("spent")
    if not isinstance(raw, dict) or not isinstance(raw.get("amount"), int) or raw["amount"] <= 0:
        return None, ""
    name = os.path.basename(str(raw.get("file") or ""))
    return raw["amount"], ("결과보고" if "결과" in name.replace(" ", "") else "회의록") + "(AI 로 읽음)"


# ── (97) 학회참가 — 증빙 [등록] 의 학회 정보 · 참여자(참여인력만) ─────────────────────────────
# 담당자 2026-12-14: "(97) 학회참가가 있습니다. 이 경우에는 증빙에서 등록을 클릭해서 등록된 행사(학회)가 있는지 검색을 해보고 있으면 해당 학회 선택
# 없으면 등록을 클릭해서 학회 정보 입력 후 등록해서 등록한 학회를 선택하고 참여자정보를 넣으면 됩니다. 참여자 정보는 참여인력만 넣을 수 있습니다.
# 참여인력 외 사람은 넣지 않아도 됩니다." — 그 [등록] 창들은 아직 실측 전이라 넣는 것은 사람이(노란 띠), 앱은 넣을 값을 폴더에서 정리한다.
CONFERENCE_TAIL_RE = re.compile(r"\s*(?:학회\s*)?(?:등록비|참가비|참가\s*등록|등록|참가|참석|발표|학회참가)\s*(?:\(\s*\d+\s*명\s*\))?\s*$")
SHORT_DAY_RE = re.compile(r"(?<![\d.])(\d{1,2})\s*[.월/]\s*(\d{1,2})\s*[.일]?(?![\d])")
CONFERENCE_TEXT_CHARS = 40000
CONFERENCE_SHEETS = 4             # 참여인력 이름을 찾아볼 엑셀(지원명단 · 지원내역 · 참가명단) 수
PEOPLE_DOC_WORDS = ("명단", "내역", "참가", "참석", "확인서", "지원", "신청서")
CONFERENCE_LABEL_RE = re.compile(r"(?:^|\n)[^\n]{0,6}?(?:학\s*술\s*대\s*회\s*명|학\s*회\s*명|대\s*회\s*명|행\s*사\s*명)\s*[:：]?\s*([^\n]{2,100})")
# 주관단체 — 학회 등록 창의 '주관단체명*'(실측 2026-12-15 rcomm_0145_02). 공문 · 참가확인서 · 안내문의 '주관 · 주최' 칸
ORGANIZER_LABEL_RE = re.compile(r"(?:^|\n)[^\n]{0,6}?(?:주\s*관\s*(?:단\s*체|기\s*관)?|주\s*최\s*(?:\s*[·/,및]\s*주\s*관)?(?:\s*기\s*관)?)(?![가-힣])"
                                r"\s*[:：)]?\s*([^\n]{2,60})")
SOCIETY_RE = re.compile(r"학회|협회|학술원|연구회|society|association|institute|ieee|acm|kiise|kips", re.I)


@dataclass
class Conference:
    name: str = ""
    name_from: str = ""
    start: dt.date | None = None
    end: dt.date | None = None
    period_from: str = ""
    place: str = ""
    place_from: str = ""
    org: str = ""                  # 주관단체 — 학회를 새로 등록할 때 '주관단체명*'
    org_from: str = ""
    docs: list[str] = field(default_factory=list)
    text: str = ""                 # 참여인력 이름을 찾을 글 — 파일 이름 + 문서 글(공문 · 참가확인서 · 영수증). 화면에 보이지 않는다

    @property
    def period(self) -> str:
        if not self.start:
            return ""
        if not self.end or self.end == self.start:
            return f"{self.start:%Y-%m-%d}"
        return f"{self.start:%Y-%m-%d} ~ {self.end:%Y-%m-%d}"


def date_range(text: str, year_hint: int | None = None) -> tuple[dt.date | None, dt.date | None]:
    """'2026. 10. 21.(수) ~ 10. 23.(금)' · '2026.10.21~2026.10.23' · '2026년 10월 21일 ~ 23일' → (시작, 끝). 하나면 (그날, 그날)."""
    text = minutes_pdf.normalize(text)
    found = DATE_RE.search(text)
    if not found:
        return None, None
    start = _date(*(int(x) for x in found.groups()))
    if start is None:
        return None, None
    rest = text[found.end():]
    tilde = re.match(r"\s*[.일]?\s*(?:\([^)]*\))?\s*(?:\d{1,2}\s*[:시]\s*\d{0,2}\s*분?)?\s*[~∼\-–]\s*", rest)
    end = start
    if tilde:
        tail = rest[tilde.end():]
        full = DATE_RE.match(tail)
        if full:
            end = _date(*(int(x) for x in full.groups())) or start
        else:
            short = SHORT_DAY_RE.match(tail)
            if short:
                end = _date(start.year, int(short.group(1)), int(short.group(2))) or start
            else:
                day = re.match(r"(\d{1,2})\s*일?(?![\d.:])", tail)
                if day:
                    end = _date(start.year, start.month, int(day.group(1))) or start
    if end < start or (end - start).days > 31:
        end = start
    return start, end


def conference_name(title: str) -> str:
    """결제 건 폴더의 건명에서 학회 이름 — 'ACK 2026 등록비' → 'ACK 2026'(꼬리의 등록비 · 참가비 · 참가 를 뗀다)."""
    name = re.sub(r"\s+", " ", title or "").strip()
    while True:
        cut = CONFERENCE_TAIL_RE.sub("", name).strip(" _-·")
        if cut == name or len(_squash(cut)) < 2:
            break
        name = cut
    return name


def organizer(text: str) -> str:
    """글의 '주관 : 한국정보처리학회' · '주최/주관: …' 칸 — 여럿이면 첫째(쉼표 · 가운뎃점 앞). 날짜 · 금액 같은 값이면 ''."""
    found = ORGANIZER_LABEL_RE.search(minutes_pdf.normalize(text or ""))
    if not found:
        return ""
    value = re.sub(r"^(?:\(\s*[사재주]\s*\)|사단법인|재단법인)\s*", "", found.group(1).strip())
    value = re.split(r"\s*(?:[,·/]|\s및\s|\s{2,})\s*", value)[0].strip(" :-()[]")
    if len(_squash(value)) < 2 or re.search(r"\d{4}|\d원|일시|장소|기간", value):
        return ""
    return value[:60]


def read_conference(item: "CardItem", read_text=pdf_text) -> Conference:
    """(97) 학회참가 결제 건 — 학회명(공문 · 참가확인서의 학회명 칸, 없으면 폴더 건명) · 기간 · 장소, 참여인력을 찾을 글."""
    out = Conference()
    texts = []
    docs = [p for p in item.files if p.lower().endswith(EVENT_DOC_SUFFIXES) and p not in item.receipts]
    # 공문 다음은 참여자가 적힌 문서 — 지원명단 · 지원내역 · 참가명단 · 참가확인서(담당자 2026-12-16 "지원명단,내역, 참가명단 등 파일에서 참여인력이 없다면
    # 청구종류를 기타로") — 읽을 문서 수(EVENT_DOC_FILES)에 걸려 빠지지 않게
    docs.sort(key=lambda p: (p != item.notice, not any(w in os.path.basename(p) for w in PEOPLE_DOC_WORDS), p))
    for path in docs[:EVENT_DOC_FILES]:
        text = _doc_text(path, read_text, pages=4)
        if not text.strip():
            continue
        texts.append(text)
        parsed = minutes_pdf.parse(text, kind="event")
        name = os.path.basename(path)
        # 학회명 · 대회명 · 행사명 칸이 먼저(공문의 '제목' 은 '… 참가 지원' 이라 학회 이름이 아니다)
        labelled = CONFERENCE_LABEL_RE.search(minutes_pdf.normalize(text))
        topic = labelled.group(1).strip() if labelled else parsed.topic
        if topic and not out.name and not re.search(r"참가|지원|출장|등록비|계획|결과|보고", topic.replace(" ", "")):
            out.name, out.name_from = topic[:100], name
        if parsed.when and not out.start:
            out.start, out.end = date_range(parsed.when)
            if out.start:
                out.period_from = name
        if parsed.place and not out.place:
            out.place, out.place_from = parsed.place[:100], name
        if not out.org:
            org = organizer(text)
            if org:
                out.org, out.org_from = org, name
        if (parsed.topic or parsed.when or parsed.place) and path not in out.docs:
            out.docs.append(path)
    if not out.name:
        out.name, out.name_from = conference_name(item.title), "폴더 건명"
    # 엑셀 명단(지원명단 · 지원내역 · 참가명단)도 — 참여인력 이름을 찾을 글로만(학회명 · 기간은 문서에서)
    sheets = [p for p in item.files if p.lower().endswith(EXCEL_SUFFIXES) and not os.path.basename(p).startswith("~$")]
    sheets.sort(key=lambda p: (not any(w in os.path.basename(p) for w in PEOPLE_DOC_WORDS), p))
    for path in sheets[:CONFERENCE_SHEETS]:
        text = _texts_for_numbers(path, read_text)
        if text.strip():
            texts.append(text)
    names = " ".join(os.path.basename(p) for p in item.files)
    out.text = (names + "\n" + "\n".join(texts))[:CONFERENCE_TEXT_CHARS]
    return out


def ai_found_text(ai: dict) -> str:
    """AI 가 찾은 것 한 줄 — 값(이름 · 금액)은 적지 않는다(기록 · 자세히 칸)."""
    receipts = ai.get("receipts") or []
    parts = [f"영수증 {len(receipts)}장" + (" · 금액 있음" if any(r.get("amount") for r in receipts)
                                           else " · 외화 영수증" if any(r.get("foreign") for r in receipts) else " · 금액 못 읽음")
             if receipts else "영수증 없음"]
    meeting = ai.get("meeting")
    parts.append(f"회의록(참석자 {len(meeting.get('attendees') or [])}명" + (" · 내용 있음" if meeting.get("content") else "") + ")"
                 if meeting else "회의록 없음")
    if isinstance(ai.get("spent"), dict) and ai["spent"].get("amount"):
        parts.append("회의록 · 결과보고의 쓴 금액 있음")
    return " · ".join(parts)


_ai_found = ai_found_text


def _cell_text(xml: str, tag: str) -> list[str]:
    return [html.unescape(t).strip() for t in re.findall(rf"<{tag}(?:\s[^>]*)?>(.*?)</{tag}>", xml, re.S)]


def minutes_table(path: str) -> tuple[list[tuple[str, str]], list[str]]:
    """회의록 표의 참석자 (소속, 이름) · 회의내용 문단(minutes_rows 에서 번호를 뺀 것)."""
    people, content = minutes_rows(path)
    return [(org, name) for org, name, _no in people], content


NUMBER_HEADS = idnums.LABELS


def minutes_rows(path: str) -> tuple[list[tuple[str, str, str]], list[str]]:
    """회의록 표의 참석자 (소속, 이름, 학번 · 사번) · 회의내용 문단. 소속 칸은 같은 소속끼리 세로로 합쳐져 있어(hwpx rowSpan · docx vMerge)
    글자 순서만으로는 소속과 이름을 못 가린다 — 칸 주소(열)로 읽고 합쳐진 소속은 아래 줄로 내려 준다. 못 읽으면 ([], []).
    번호는 '학번' · '사번' … 머리의 칸이 있으면 그 칸, 이름 칸에 '홍길동(202412345)' 처럼 함께 적혔으면 떼어 낸다(회의록 생성의 표는 소속 · 이름뿐 —
    담당자가 고쳐 적은 것)."""
    lower = path.lower()
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("Contents/section0.xml" if lower.endswith(".hwpx") else "word/document.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return [], []
    rows: list[list[tuple[int, int, list[str]]]] = []          # 줄마다 (열, 세로 합침 칸 수, 문단들)
    if lower.endswith(".hwpx"):
        cells: dict[int, list[tuple[int, int, list[str]]]] = {}
        for tc in re.findall(r"<hp:tc\b.*?</hp:tc>", xml, re.S):
            addr = re.search(r'<hp:cellAddr\s+colAddr="(\d+)"\s+rowAddr="(\d+)"', tc)
            span = re.search(r'<hp:cellSpan\s+colSpan="\d+"\s+rowSpan="(\d+)"', tc)
            if addr:
                paras = [" ".join(t for t in _cell_text(p, "hp:t") if t)
                         for p in re.findall(r"<hp:p\b.*?</hp:p>", tc, re.S)]
                cells.setdefault(int(addr.group(2)), []).append((int(addr.group(1)), int(span.group(1)) if span else 1, paras))
        rows = [sorted(cells[r]) for r in sorted(cells)]
    elif lower.endswith(".docx"):
        for tr in re.findall(r"<w:tr\b.*?</w:tr>", xml, re.S):
            row, col = [], 0
            for tc in re.findall(r"<w:tc\b.*?</w:tc>", tr, re.S):
                merge = re.search(r'<w:vMerge(?:\s+w:val="(\w+)")?\s*/>', tc)
                paras = [" ".join(t for t in _cell_text(p, "w:t") if t) for p in re.findall(r"<w:p\b.*?</w:p>", tc, re.S)]
                # 위 칸에 합쳐진 칸(continue)은 문단 None — 위 소속을 그대로 쓴다
                row.append((col, 1, None if merge and merge.group(1) != "restart" else paras))
                span = re.search(r'<w:gridSpan\s+w:val="(\d+)"', tc)
                col += int(span.group(1)) if span else 1
            rows.append(row)
    attendees: list[tuple[str, str, str]] = []
    content: list[str] = []
    org_col = name_col = no_col = None
    org, org_left = "", 0
    in_people = in_content = False
    for row in rows:
        texts = {col: " ".join(p for p in paras if p).strip() for col, _span, paras in row if paras is not None}
        joined = "".join(texts.values()).replace(" ", "")
        if in_content:
            # 회의록 생성이 내용 아래에 붙이는 '기타'(카드 영수증 그림, minutes/receipt.py) 줄부터는 회의 내용이 아니다
            if len(row) >= 2 and texts.get(0, "").replace(" ", "") == EXTRA_LABEL:
                break
            content += [p.strip() for _c, _s, paras in row for p in (paras or []) if p.strip()]
            continue
        if joined.startswith(CONTENT_LABEL):
            in_people, in_content = False, True
            continue
        if not in_people:
            heads = {col: t.replace(" ", "") for col, t in texts.items()}
            # 회의록 생성의 표는 왼쪽에 '참석자' 라벨 칸이 있고 그 오른쪽이 '소속 · 이름' — '이름' · '성명' 이 딱 맞는 칸이 먼저
            name_col = next((c for c, t in heads.items() if t in ("이름", "성명")), None)
            if name_col is None:
                name_col = next((c for c, t in heads.items() if _is_name_head(t)), None)
            org_col = next((c for c, t in heads.items() if t == "소속"), None)
            if org_col is None:
                org_col = next((c for c, t in heads.items() if _is_org_head(t)), None)
            no_col = next((c for c, t in heads.items() if len(t) <= 12 and any(w in t for w in NUMBER_HEADS)), None)
            # 회의록 생성의 표는 '소속 · 이름', 학생이 고쳐 쓴 표는 '성명' · '학과' · '학번' 처럼 머리가 다르기도 하다 — 이름 머리와
            # 소속이나 학번 머리가 같은 줄에 있을 때만 참석자 표로 본다(다른 표를 잘못 읽지 않게)
            if name_col is not None and (org_col is not None or no_col is not None):
                in_people = True
            continue
        spans = {col: span for col, span, _p in row}
        carried = any(col == org_col and paras is None for col, _s, paras in row)      # docx 의 합쳐진 칸
        org_no = ""
        if org_col is not None and org_col in texts:
            org, org_left = texts[org_col], spans.get(org_col, 1)
            if spans.get(org_col, 1) == 1 and re.search(r"[가-힣A-Za-z]", org):
                bare_org, org_no = idnums.split_name(org)                    # '컴퓨터공학과(202412345)' — 소속 칸에 번호를 함께 적은 꼴
                if org_no:
                    org = bare_org
        elif not carried and org_left <= 0:
            org = ""
        name, no = idnums.split_name(texts.get(name_col, ""))
        if no_col is not None and idnums.clean(texts.get(no_col, "")):
            no = idnums.clean(texts.get(no_col, ""))
        if not no:
            # 학번 · 사번이 머리글 없는 다른 열(비고 · ID · 번호 …)에 있을 수도 있다(담당자 2026-11-12) — 그 줄에서 번호로만 된 칸이 하나면 그것
            no = org_no or _row_number(texts, skip={name_col, org_col})
        if name:
            attendees.append((org, name, no))
        org_left -= 1
    return attendees, content


NAME_HEADS = ("이름", "성명", "참석자명", "참석자성명")     # '참석자' 만은 아니다 — 회의록 생성 표의 왼쪽 라벨 칸
ORG_HEADS = ("소속", "학과", "부서", "기관", "소속기관", "학과(부서)", "소속(학과)", "학과명", "전공")
CELL_NUMBER_RE = re.compile(r"\(?\s*(\d{6,13})\s*\)?")


def _is_name_head(text: str) -> bool:
    return text in NAME_HEADS or (len(text) <= 8 and text.startswith(("이름", "성명")))


def _is_org_head(text: str) -> bool:
    return text in ORG_HEADS or (len(text) <= 8 and text.startswith("소속"))


def _row_number(texts: dict, skip: set) -> str:
    """참석자 줄의 다른 칸에서 학번 · 사번 — 숫자만 든 칸(괄호 · 띄어쓰기는 봐 줌)이나 '학번 : …' 처럼 이름표가 붙은 번호.
    전화(010 …) · 날짜 · 금액(점 · 하이픈 · 쉼표가 든 것)은 아니다. 서로 다른 번호가 둘 이상이면 어느 것인지 몰라 쓰지 않는다(이름으로 찾는다)."""
    found: set[str] = set()
    for col, text in texts.items():
        if col in skip or not text:
            continue
        hit = CELL_NUMBER_RE.fullmatch(text.strip())
        if hit and not idnums._phone_like(hit.group(1)):
            found.add(hit.group(1))
        found.update(no for no in idnums.labeled(text) if not idnums._phone_like(no))
    return next(iter(found)) if len(found) == 1 else ""


def table_lines(path: str) -> list[str]:
    """.hwpx · .docx 의 표를 줄마다 한 줄로(칸 글자를 띄어 이음) — 서명부 · 참석자 명단 표에서 이름과 학번이 다른 열에 있어도 같은 줄로 읽게.
    표 밖 문단은 칸 글자 그대로(minutes_texts). 못 읽으면 []."""
    lower = path.lower()
    member, row_tag, cell_tag, text_tag = (("Contents/section0.xml", "hp:tr", "hp:tc", "hp:t") if lower.endswith(".hwpx") else
                                           ("word/document.xml", "w:tr", "w:tc", "w:t") if lower.endswith(".docx") else ("", "", "", ""))
    if not member:
        return []
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read(member).decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return []
    lines = []
    for tr in re.findall(rf"<{row_tag}\b.*?</{row_tag}>", xml, re.S):
        cells = [" ".join(t for t in _cell_text(tc, text_tag) if t) for tc in re.findall(rf"<{cell_tag}\b.*?</{cell_tag}>", tr, re.S)]
        line = " ".join(c for c in cells if c).strip()
        if line:
            lines.append(line)
    return lines or minutes_texts(path)


@dataclass
class Goods:
    path: str = ""
    sheet: str = ""
    rows: list[dict] = field(default_factory=list)      # 품명 · 규격 · 수량 · 단가 · 금액
    total: int | None = None
    notes: list[str] = field(default_factory=list)


GOODS_HEADERS = {"name": ("품명", "물품명", "품목"), "spec": ("규격",), "qty": ("수량",), "price": ("단가",),
                 "amount": ("금액", "총구입액", "합계금액", "구입금액")}


def read_goods(path: str) -> Goods:
    """물품 표(구매의뢰 엑셀 — 머리글에 '품명') → 줄들 · 합계. 시트가 여럿이면 줄이 있는 첫 시트(여럿이면 알림)."""
    out = Goods(path=path)
    try:
        import openpyxl
        book = openpyxl.load_workbook(path, data_only=True)
    except Exception:  # noqa: BLE001
        out.notes.append(f"{os.path.basename(path)} 을 열지 못함")
        return out
    found: list[tuple[str, list[dict], int | None]] = []
    for ws in book.worksheets:
        rows = [list(r) for r in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 300), values_only=True)]
        sheet_rows, total = _goods_rows(rows)
        if sheet_rows:
            found.append((ws.title, sheet_rows, total))
    if not found:
        out.notes.append(f"{os.path.basename(path)} 에서 '품명' 머리글 아래 물품 줄을 찾지 못함")
        return out
    if len(found) > 1:
        out.notes.append(f"물품 표 시트가 여럿({', '.join(f[0] for f in found)}) — '{found[0][0]}' 을 봄")
    out.sheet, out.rows, total = found[0]
    amounts = [r["amount"] for r in out.rows if isinstance(r.get("amount"), int)]
    out.total = total if total is not None else (sum(amounts) if amounts else None)
    return out


def _goods_rows(rows: list[list]) -> tuple[list[dict], int | None]:
    header_at, columns = -1, {}
    for r, row in enumerate(rows[:25]):
        labels = [normnm(c) for c in row]
        cols = {}
        for key, words in GOODS_HEADERS.items():
            for c, label in enumerate(labels):
                if label and any(label == w or (key != "amount" and label.startswith(w)) or (key == "amount" and w in label
                                                                                         and "공급" not in label and "부가" not in label)
                                 for w in words):
                    cols.setdefault(key, c)
        if "name" in cols:
            header_at, columns = r, cols
            break
    if header_at < 0:
        return [], None
    out, total = [], None
    for row in rows[header_at + 1:]:
        cells = [str(c).strip() if c is not None else "" for c in row]
        flat = "".join(normnm(c) for c in cells)
        if any(w in flat for w in ("합계", "총계", "총액")):
            amount = columns.get("amount")
            if amount is not None and amount < len(row):
                total = parse_amount(row[amount])
            break
        name = cells[columns["name"]] if columns["name"] < len(cells) else ""
        if not name:
            continue
        item = {"name": name}
        for key in ("spec", "qty", "price", "amount"):
            c = columns.get(key)
            value = row[c] if c is not None and c < len(row) else None
            item[key] = (str(value).strip() if value is not None else "") if key == "spec" else parse_amount(value)
        out.append(item)
    return out, total


# ── 결제 건 · 청구서 ──────────────────────────────────────────────────
@dataclass
class CardItem:
    folder: str
    name: str = ""                 # 폴더 이름
    code: str = ""                 # 비목 번호
    used: dt.date | None = None    # 사용일
    title: str = ""                # 건명 — (90) 줄의 적요가 된다
    amount: int | None = None
    amount_from: str = ""          # 폴더 이름 · 영수증 · 회의록 · 결과보고 · 물품 표(공문의 계획 금액은 쓰지 않는다 — plan_amount)
    plan_amount: int | None = None  # 공문 · 계획(안)에 적힌 금액 — 결제 건 고르기에 쓰지 않고 참고로만 보인다(담당자 2026-12-15)
    merchant: str = ""
    card_last: str = ""
    approval: str = ""
    req_div: str = ""              # 17 · 85 · 90
    req_div_from: str = ""
    minutes: str = ""              # 회의록 파일
    goods: Goods | None = None
    notice: str = ""               # 공문 PDF(회의비 · 물품 계획)
    notice_code: str = ""          # 공문에 적힌 비목 — 회의비 · 물품 줄 적요 앞 `NN_` 은 이것으로(담당자 2026-10-20: 건별로 공문을 보고 붙인다)
    meeting: Minutes | None = None   # 회의록에서 읽은 것 — ERP 회의록등록 창에 넣는다(card_erp)
    event_docs: list[str] = field(default_factory=list)   # 회의록이 따로 없어 회의록등록 칸을 채운 특강 · 행사 문서(결과보고 · 서명부 · 계획)
    conference: Conference | None = None                  # (97) 학회참가 — 증빙 [등록] 의 학회 정보
    meeting_region: str = ""       # 회의비 — 회의 장소의 시 · 군
    meeting_region_from: str = ""
    snack: bool = False            # 회의비가 다과비 — 회의록등록 창의 식비청구 '아니오' · 회의비(다과)(B) 에 금액(card_erp)
    snack_from: str = ""
    shop_address: str = ""         # 가맹점 주소(영수증 글자에서. 없으면 ERP 회의록등록 창의 #CARD_ADDR 로 — 넣을 때)
    ai_read: bool = False          # card_ai 가 이 폴더(지금 파일 그대로)를 읽은 결과를 썼다 — 다시 읽지 않는다
    files_seen: str = ""           # 읽을 때 파일 모양(이름 · 크기 · 고친 때) — 이어 넣기 전 다시 읽을 때 바뀌었는지(files_changed)
    ai_found: str = ""             # AI 가 찾은 것 한 줄(값 없이 — 기록 · 자세히 칸)
    read_log: list[str] = field(default_factory=list)    # 폴더를 읽으며 남길 기록 줄(값 없이 — 회의록 PDF 를 어떻게 읽었나)
    receipts: list[str] = field(default_factory=list)
    receipt_pages: list[str] = field(default_factory=list)   # 다른 서류의 쪽에서 영수증 글자를 읽은 자리('회의록.pdf 2쪽')
    picture_pages: list[str] = field(default_factory=list)   # 영수증일 수 있는 그림이 든 자리('회의록.pdf 2쪽') — 금액을 글자로 못 읽었을 때
    files: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)       # 확인할 것
    status: str = ""               # 'saved' — ERP 에 임시저장함(card_erp, 이어 넣을 때 건너뛴다)

    @property
    def req_div_name(self) -> str:
        return f"({self.req_div}) {REQ_DIV_NAMES.get(self.req_div, '')}" if self.req_div else ""

    @property
    def summary(self) -> str:
        """(90) 줄 적요 — `NN_<건명>`. (17) · (85) 는 ERP 가 증빙에서 채우고(14절 ④ · 15:32 실측) 앱은 앞에 `NN_` 만 붙인다(prefixed)."""
        return f"{self.code}_{self.title}" if self.code and self.title else self.title

    @property
    def line_code(self) -> str:
        """줄 적요 앞 비목 번호 — 공문에 비목이 있으면 그것(담당자 2026-10-20: 건별로 공문을 확인하고 공문에 있는 비목으로), 없으면 폴더의 비목."""
        return self.notice_code or self.code

    def prefixed(self, erp_text: str) -> str:
        """ERP 가 증빙에서 채운 줄 적요(`회의일자:…` · `물품명:…`) 앞에 `NN_`. 이미 `NN_` 으로 시작하면 그대로."""
        text = str(erp_text or "").strip()
        if not text or not self.line_code or re.match(r"^\d{2}_", text):
            return text
        return f"{self.line_code}_{text}"

    def blocking(self) -> list[str]:
        """넣기를 막을 것 — 비목 · 사용일을 모르면 ERP 에 넣을 수 없다. 금액은 막지 않는다 — 모르면 넣을 때 사람이 미청구 카드내역에서 맞는 줄을
        고르고 그 결제 금액으로 넣는다(card_erp._settle_choice). 공문(계획안) 금액을 쓰지 않게 한 뒤로(2026-12-15) 금액을 모르는 건이 늘었다."""
        out = []
        if not self.code:
            out.append("비목을 모름")
        if not self.used:
            out.append("사용일을 모름")
        return out


@dataclass
class CardSheet:
    code: str
    start: dt.date | None = None
    end: dt.date | None = None
    items: list[CardItem] = field(default_factory=list)
    req_cnt: str = ""              # 넣은 ERP 청구서의 결의번호(첫 [저장] 뒤) — 이어 넣을 때 같은 청구서인지 본다
    test_req_cnt: str = ""         # [시험] 으로 넣은 청구서의 결의번호 — 진짜 것과 섞지 않는다
    title: str = ""                # 청구서 폴더 이름 — 있으면 그대로 대표적요(담당자 2026-11-11)
    folder: str = ""               # 청구서 폴더(있을 때)

    @property
    def category(self) -> str:
        return CATEGORY_CODES.get(self.code, "")

    @property
    def main_summary(self) -> str:
        return self.title or main_summary(self.code, self.start, self.end)

    @property
    def total(self) -> int:
        return sum(i.amount or 0 for i in self.items)

    def counts(self) -> str:
        by = {code: sum(1 for i in self.items if i.req_div == code) for code in REQ_DIV_NAMES}
        return " · ".join(f"{REQ_DIV_NAMES[c]} {n}" for c, n in by.items() if n)


@dataclass
class CardJob:
    folder: str
    start: dt.date | None = None
    end: dt.date | None = None
    sheets: list[CardSheet] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)    # 결제 건으로 못 읽은 폴더 · 파일
    notes: list[str] = field(default_factory=list)

    @property
    def items(self) -> list[CardItem]:
        return [i for s in self.sheets for i in s.items]

    @property
    def total(self) -> int:
        return sum(s.total for s in self.sheets)

    def problems(self) -> list[str]:
        out = []
        if not self.start:
            out.append("결제 기간을 읽지 못함 — 청구서 폴더 이름 끝에 '(26.10.09.~26.11.08.)' 처럼, 또는 기간 폴더 '26-10(10.09. ~ 11.08.)' 안에")
        if not self.items:
            out.append("결제 건 폴더가 없음 — 청구서 폴더 안에 카드 사용 건마다 'YYMMDD_(NN)_건명' 폴더(NN = 청구종류 번호)")
        for item in self.items:
            missing = item.blocking()
            if missing:
                out.append(f"{item.name}: " + " · ".join(missing))
        return out + self.notes        # 청구서 폴더 이름(대표적요)의 비목 이름 오타 등 — 넣기를 막지는 않는다

    def summary_lines(self) -> list[str]:
        if not self.start:
            return ["기간: 읽지 못함"]
        out = [f"기간 {period_text(self.start, self.end)} · 청구서 {len(self.sheets)}개 · 결제 {len(self.items)}건 · {self.total:,}원"]
        for sheet in self.sheets:
            out.append(f"{sheet.main_summary or '(비목 모름)'} — 결제 {len(sheet.items)}건 · {sheet.total:,}원"
                       + (f" ({sheet.counts()})" if sheet.counts() else ""))
        return out


# 결제 건 폴더 안의 '기타' 폴더 — 증빙으로 쓰지 않을 파일을 모아 두는 곳(담당자 2026-11-11 "기타폴더에는 증빙으로 사용 안할 파일들을 모아둘겁니다.
# 기타 폴더 밖에 있는 파일들을 활용해주시고 첨부해주세요"). 읽지도 붙이지도 않는다 — 그 아래 폴더까지
SKIP_DIRS = ("기타",)


def _skip_dir(name: str) -> bool:
    return name.startswith(".") or re.sub(r"\s+", "", name) in SKIP_DIRS


# 한글(.hwpx) · 워드(.docx) 문서를 풀어 둔 폴더 — 증빙이 아니다. 전에는 카드 AI 읽기를 결제 건 폴더에서 돌려(작업 폴더) AI 가 문서를 풀면
# 그 파일이 증빙 폴더에 남을 수 있었다(2026-12-16 — 파일 서명이 바뀌어 다시 읽고, 첨부에 섞일 수도 있었다). 이제 AI 는 임시 폴더에서 돈다(card_ai.read)
UNPACKED_DIRS = ("Contents", "BinData", "META-INF", "Preview", "word", "_rels", "docProps", "customXml")
UNPACKED_FILES = ("mimetype", "version.xml", "settings.xml", "[Content_Types].xml")


def unpacked_document(path: str) -> bool:
    """풀린 .hwpx · .docx 폴더인지 — 'mimetype' 파일과 Contents · BinData 폴더가 함께 있거나 '[Content_Types].xml' 이 있으면."""
    try:
        names = set(os.listdir(path))
    except OSError:
        return False
    return ("mimetype" in names and bool({"Contents", "BinData"} & names)) or "[Content_Types].xml" in names


def unpacked_dirs(folder: str) -> list[str]:
    """결제 건 폴더 안에서 증빙으로 보지 않은 풀린 문서 폴더(폴더 안 상대 경로) — 미리 보기에 알린다."""
    out = []
    for root, dirs, _names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not _skip_dir(d))
        for d in list(dirs):
            if unpacked_document(os.path.join(root, d)):
                out.append(os.path.relpath(os.path.join(root, d), folder))
                dirs.remove(d)
    return out


def _files_under(folder: str) -> list[str]:
    out = []
    for root, dirs, names in os.walk(folder):
        spilled = unpacked_document(root)          # 결제 건 폴더 자체에 풀렸으면 그 안쪽 폴더 · 파일만 뺀다
        dirs[:] = sorted(d for d in dirs if not _skip_dir(d) and not unpacked_document(os.path.join(root, d))
                         and not (spilled and d in UNPACKED_DIRS))
        out += [os.path.join(root, n) for n in sorted(names) if not n.startswith(("~$", ".")) and n != "Thumbs.db"
                and not (spilled and n in UNPACKED_FILES)]
    return out


def _is_minutes(path: str) -> bool:
    name = os.path.basename(path)
    return name.lower().endswith(MINUTES_SUFFIXES) and ("회의록" in name or bool(MINUTES_NAME_RE.match(name)))


def _is_goods(path: str) -> bool:
    name = os.path.basename(path)
    return name.lower().endswith(EXCEL_SUFFIXES) and any(w in name.replace(" ", "") for w in GOODS_NAME_WORDS)


def _texts_for_numbers(path: str, read_text) -> str:
    """번호를 찾을 글 — PDF 는 글자, 엑셀은 줄마다 칸을 띄어 이은 것, .hwpx · .docx 는 칸 글자를 줄마다."""
    lower = path.lower()
    if lower.endswith(".pdf"):
        try:
            return read_text(path, pages=NUMBER_PAGES)     # 붙임 명단은 공문 뒤쪽에 있기도 하다
        except TypeError:                                    # 쪽 수를 받지 않는 읽기(시험)
            return read_text(path)
    if lower.endswith((".hwpx", ".docx")):
        return "\n".join(table_lines(path))          # 표는 줄마다 — 이름과 학번이 다른 열이어도 같은 줄
    if lower.endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
            book = openpyxl.load_workbook(path, read_only=True, data_only=True)
        except Exception:  # noqa: BLE001 — 못 읽는 엑셀은 건너뛴다
            return ""
        try:
            lines: list[str] = []
            for sheet in book.worksheets:
                for n, row in enumerate(sheet.iter_rows(values_only=True)):
                    if n > 400:
                        break
                    # 학번이 숫자 칸이면 202412345.0 이 아니라 정수로
                    lines.append(" ".join(str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)
                                          for v in row if v is not None and str(v).strip()))
            return "\n".join(lines)
        except Exception:  # noqa: BLE001 — 읽다 깨진 엑셀은 번호 없이
            return ""
        finally:
            book.close()
    return ""


NUMBER_FILES = 12                 # 결제 건 폴더에서 번호를 찾아볼 파일 수(영수증 · 공문 · 서명부 · 회의록 …)
CLAIM_NUMBER_FILES = 8            # 청구서 폴더 바로 아래에서(신청 엑셀 · 참여 학생 명단 · 공문) — 증빙으로 붙이지는 않는다
NUMBER_PAGES = 8                  # 번호를 찾을 PDF 쪽 수 — 공문의 붙임 명단까지
NUMBER_SUFFIXES = (".pdf", ".hwpx", ".docx", ".xlsx", ".xlsm")


def claim_number_files(folder: str) -> list[str]:
    """청구서 폴더 바로 아래 파일 가운데 번호를 찾아볼 것(담당자 2026-11-11 그림 — 학생 회의비는 회의록 · 영수증에 학번이 없고
    청구서 폴더의 신청 엑셀 · 명단에 팀원의 학번이 있다). 이 파일들은 증빙으로 붙이지 않는다(19절 — 청구서 폴더 바로 아래 파일은 보지 않음)."""
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return []
    return [os.path.join(folder, n) for n in names
            if n.lower().endswith(NUMBER_SUFFIXES) and not n.startswith(("~$", ".")) and os.path.isfile(os.path.join(folder, n))][:CLAIM_NUMBER_FILES]


def attendee_numbers(minutes: Minutes, files: list[str], read_text=pdf_text, extra: list[str] = (), cache: dict | None = None,
                     own: list[str] = ()) -> None:
    """회의록 참석자 가운데 번호가 없는 사람 — 결제 건 폴더의 다른 서류(서명부 · 학생이 낸 회의록 PDF · 참석자 명단 엑셀 …)와
    청구서 폴더의 신청 엑셀 · 명단(extra)에서 그 이름과 같은 줄에 적힌 학번 · 사번(idnums.numbers_for_names — 한 사람에 번호가 둘이면 쓰지 않는다).
    회의록 생성의 .hwpx 자체는 minutes_rows 가 봤다. cache 는 청구서 폴더 파일의 글(결제 건마다 다시 읽지 않게)."""
    names = [name for _org, name in minutes.attendees if _squash(name) not in minutes.numbers]
    if not names:
        return
    # 회의록 파일 자체도 본다 — 학생이 낸 회의록 PDF 는 AI 가 참석자를 읽지만, 그 글자의 '구분 | 이름 | 학과 | 학번 | 연락처' 줄에서
    # 학번을 앱이 직접 읽는 것이 더 확실하다(담당자 2026-11-12 회의록 그림). .hwpx 회의록은 minutes_rows 가 이미 읽어 번호가 있는 사람은 names 에서 빠졌다
    mine = os.path.normcase(os.path.normpath(minutes.path)) if minutes.path else ""
    # own — 회의록 대신 명단을 읽은 문서들(회의록 없는 회의비의 결과보고 · 서명부) — 그 문서의 번호도 '회의록 명단' 의 번호로 본다
    mine_all = {mine} | {os.path.normcase(os.path.normpath(p)) for p in own}
    mine_all.discard("")
    own = [p for p in files if os.path.normcase(os.path.normpath(p)) in mine_all]
    paths = [p for p in own + [p for p in files if p not in own] if p.lower().endswith(NUMBER_SUFFIXES)][:NUMBER_FILES]
    paths += [p for p in extra if p not in paths]
    cache = {} if cache is None else cache
    texts = {}
    for path in paths:
        if path not in cache:
            cache[path] = _texts_for_numbers(path, read_text)
        texts[path] = cache[path]
    found = idnums.numbers_for_names([t for t in texts.values() if t], names)
    for key, no in found.items():
        if key in minutes.numbers or no in minutes.numbers.values():
            continue                           # 다른 출처가 그 번호를 다른 사람에게 붙였다 — 이름으로 찾게 둔다
        source = next((p for p, t in texts.items() if (key, no) in {(_squash(n), x) for n, x in idnums.pairs_in_text(t, names)}), "")
        minutes.numbers[key], minutes.number_from[key] = no, os.path.basename(source) if source else "증빙"
        if not (source and os.path.normcase(os.path.normpath(source)) in mine_all):
            minutes.side_numbers.add(key)          # 회의록 파일 밖의 서류에서 — 등록에는 쓰지 않는다(classify)


def read_item(folder: str, period: tuple[dt.date, dt.date] | None, code_hint: str = "", read_text=pdf_text, ai_lookup=None,
              number_files: list[str] = (), number_cache: dict | None = None) -> CardItem:
    """결제 건 폴더 하나 — 이름 · 영수증 · 회의록 · 물품 표 · 공문을 읽고 금액 출처 · 청구구분을 정한다.
    ai_lookup(폴더, 파일들) 이 주는 AI 결과(card_ai — 영수증 그림 · 회의록 PDF)는 글자로 읽은 것이 비운 자리만 채운다."""
    name = os.path.basename(os.path.normpath(folder))
    parsed = parse_item_name(name, period)
    item = CardItem(folder=folder, name=name, code=parsed.code or code_hint, used=parsed.used, title=parsed.title)
    if parsed.head and not parsed.code and not code_hint:
        item.notes.append(f"'{parsed.head}' 을 비목으로 읽지 못함")
    if parsed.div_note:
        item.notes.append(parsed.div_note)
    if parsed.used and period and not (period[0] <= parsed.used <= period[1]):
        item.notes.append(f"사용일 {parsed.used:%m-%d} 이 결제 기간 밖")
    item.files = _files_under(folder)
    item.files_seen = files_mark(folder, item.files)
    spilled = unpacked_dirs(folder)
    if spilled:
        item.notes.append("증빙으로 보지 않은 폴더: " + ", ".join(spilled) + " — 한글 · 워드 문서를 풀어 둔 폴더입니다(전의 AI 읽기가 남겼을 수 있음). "
                          "필요 없으면 지워도 됩니다")
    pdfs = [p for p in item.files if p.lower().endswith(".pdf")]
    ai = ai_lookup(folder, item.files) if ai_lookup else None
    if ai is not None:
        # 화면은 읽는 중 · 못 읽음도 이 꼴로 넘긴다({"reading": True} · {"failed": 까닭}) — 다시 맡기지 않게 ai_read 는 켠다
        item.ai_read = True
        if ai.get("reading"):
            item.notes.append(AI_READING_NOTE)
        elif ai.get("failed"):
            item.notes.append("AI 로 읽지 못함: " + str(ai["failed"]))
        else:
            item.ai_found = _ai_found(ai)
    ai_receipts = _ai_receipts(ai, folder)
    ai_meeting = _ai_minutes(ai, folder)

    # 회의록 PDF — 학생이 낸 회의록은 이름에 '회의록' 이 없기도 해 글자로 알아본다. 영수증 · 공문으로 보지 않게 먼저
    from_pdf, item.read_log = pdf_minutes(pdfs, read_text)
    # 영수증 — 이름이 영수증 같은 PDF 먼저, 없으면 글자가 영수증 같은 PDF(회의록 · 공문 · 서명부 빼고)
    named = [p for p in pdfs if any(w in os.path.basename(p).lower() for w in RECEIPT_NAME_WORDS)
             and not (from_pdf and p == from_pdf.path)]
    others = [p for p in pdfs if p not in named and not any(w in os.path.basename(p) for w in NOT_RECEIPT_WORDS)
              and not (from_pdf and p == from_pdf.path)]
    receipts: list[Receipt] = []
    for path in (named + others)[:8]:
        text = read_text(path)
        if text.strip() and (path in named or looks_like_receipt(text)):
            got = read_receipt(text, path)
            if got.amount or got.card_last or got.approval:
                receipts.append(got)
                item.receipts.append(path)
    if not any(r.amount for r in receipts):
        # 영수증 파일이 따로 없으면 다른 서류(학생이 낸 회의록 PDF · 공문 · 결과보고)의 쪽마다 — 영수증이 그 뒤쪽에 붙어 있기도 하다
        # (2026-12-14 실제: 회의록 PDF 2쪽의 영수증을 못 보고 공문의 계획 금액을 썼다). 회의록 · 행사 문서로 읽는 것은 그대로 둔다(item.receipts 에 넣지 않음)
        for path in [p for p in pdfs if p not in item.receipts][:RECEIPT_PAGE_FILES]:
            for number, page in enumerate(_page_texts(read_text, path), 1):
                if not receipt_page(page):
                    continue
                got = read_receipt(page, path)
                if got.amount or got.approval:
                    got.page = number
                    receipts.append(got)
                    item.receipt_pages.append(f"{os.path.basename(path)} {number}쪽")
            if any(r.amount for r in receipts):
                break
    scanned = [os.path.basename(p) for p in named if p not in item.receipts]
    pictures = [os.path.basename(p) for p in item.files if p.lower().endswith((".jpg", ".jpeg", ".png", ".heic"))
                and any(w in os.path.basename(p).lower() for w in RECEIPT_NAME_WORDS)]
    if not any(r.amount for r in receipts) and not any(r.amount for r in ai_receipts):
        # 글자로 금액을 못 읽었으면 그림이 든 쪽을 찾아 둔다 — 그 쪽이 영수증일 수 있다(AI 에 알려 주고 · 못 읽으면 사람에게 어디를 볼지)
        for path in [p for p in pdfs if p not in item.receipts][:RECEIPT_PAGE_FILES]:
            pages = pdf_pictures(path)
            if pages:
                item.picture_pages.append(f"{os.path.basename(path)} " + ", ".join(str(n) for n in pages[:6])
                                          + ("…" if len(pages) > 6 else "") + "쪽")
    if (scanned or pictures) and not any(r.amount for r in ai_receipts):
        item.notes.append("글자를 못 읽는 영수증: " + ", ".join(scanned + pictures)
                          + (" — AI 로도 금액을 못 읽음" if item.ai_found else ""))
    if ai_receipts and not any(r.amount for r in receipts) and (not receipts or any(r.amount for r in ai_receipts)):
        # 가맹점 · 주소 · 카드 뒷자리 · 승인번호 · 날짜도 AI 가 읽은 영수증에서. 글자로 읽은 영수증이 금액 없이(승인번호만) 있어도 AI 가 금액을
        # 읽었으면 AI 것 — 전에는 글자 쪽이 하나라도 있으면 AI 가 읽은 금액을 버리고 공문의 계획 금액으로 갔다(2026-12-15 점검)
        receipts = ai_receipts

    minutes_files = [p for p in item.files if _is_minutes(p)]
    minutes = next((m for m in (read_minutes(p) for p in minutes_files if p.lower().endswith((".hwpx", ".docx")))
                    if m.amount or m.merchant), None)
    if from_pdf is not None:
        if minutes is None:
            minutes = from_pdf
        else:
            _fill_minutes(minutes, from_pdf, "pdf")   # 회의록 생성의 .hwpx 가 먼저 — 빈 칸만
            if minutes.amount is None and from_pdf.amount:
                minutes.amount = from_pdf.amount
        if from_pdf.path not in minutes_files:
            minutes_files.append(from_pdf.path)
    # 회의록 그림(이름에 '회의록' 이 든 사진 · 스캔)이 있으면 그것이 회의록 — AI 가 읽는다
    minutes_named = any("회의록" in os.path.basename(p).replace(" ", "") for p in item.files)
    no_minutes = parsed.req_div == "17" and not minutes_files and minutes is None and not minutes_named
    if no_minutes:
        # 회의록이 따로 없는 회의비 — 특강 · 행사 계획(안) · 결과보고 · 서명부로(담당자 2026-12-14). 영수증 · 공문으로 쓴 파일은 빼고
        from_event, event_log, item.event_docs = event_minutes(item.files, skip=item.receipts, read_text=read_text)
        item.read_log += event_log
        if from_event is not None:
            minutes = from_event
            if not any("결과" in os.path.basename(p) or "서명부" in os.path.basename(p) for p in item.event_docs):
                item.notes.append("결과보고 없이 계획(안)에서 회의 일시 · 장소를 읽음 — 실제와 같은지 확인")
    if ai_meeting is not None:
        if minutes is None:
            minutes = ai_meeting
        else:
            _fill_minutes(minutes, ai_meeting)  # 회의록 생성의 .hwpx 가 먼저 — 빈 칸만
        if ai_meeting.path and ai_meeting.path not in minutes_files:
            minutes_files.append(ai_meeting.path)
    fill_end(minutes)                           # 회의록 · AI 어디에도 끝 시각이 없을 때만 — 그래서 AI 를 다시 부르지도 않는다
    if minutes is not None and no_minutes:
        minutes.stand_in = True                 # 회의록 없는 회의비 — 결과보고 · 서명부(또는 AI 가 그것들)로 읽은 명단
    if minutes is not None and minutes.attendees:
        # 서명부 · 회의록 PDF · 참석자 명단 엑셀 · 청구서 폴더의 신청 엑셀의 '이름 학번' — 회의록 명단에 적힌 번호만 등록에 쓴다(side_numbers)
        attendee_numbers(minutes, item.files, read_text, extra=number_files, cache=number_cache,
                         own=item.event_docs if minutes.stand_in else ())
    if minutes_files:
        item.minutes = minutes.path if minutes and minutes.path else minutes_files[0]
        item.meeting = minutes
    elif minutes is not None:
        item.meeting = minutes                  # AI 가 회의록 파일 이름은 못 댔지만 회의 내용은 읽음
    goods_files = [p for p in item.files if _is_goods(p)]
    if goods_files:
        item.goods = read_goods(goods_files[0])
        item.notes += item.goods.notes
        if not item.goods.rows:
            item.goods = None
    notice = None
    want_notice = not item.code or not (parsed.amount or receipts or minutes or item.goods) or bool(minutes_files) or parsed.req_div == "17"
    if want_notice:
        candidates = [p for p in pdfs if p not in item.receipts and not _is_minutes(p) and not (from_pdf and p == from_pdf.path)]
        notice = notice_mod.find(candidates, read_texts=lambda ps: [read_text(p) for p in ps]) if candidates else None
        if notice is not None and not notice.path:
            notice = None
    if notice is not None:
        item.notice = notice.path
        item.notice_code = notice.code or ""
        if notice.code and item.code and notice.code != item.code:
            item.notes.append(f"공문의 비목({notice.code})과 폴더의 비목({item.code})이 다름")
    if not item.code and notice is not None and notice.code:
        item.code = notice.code
        item.notes.append(f"비목은 공문에서: {notice.category}")

    # 금액 — 폴더 이름(사람이 적은 것) → 영수증 → 회의록 → 결과보고 → (AI 가 읽은 회의록 · 결과보고) → 물품 표.
    # 공문 · 계획(안)의 금액은 쓰지 않는다 — 지원 한도라 결제 금액이 아니다(담당자 2026-12-15 "계획안 금액은 무시하고 회의록이나 결과보고에 있는
    # 금액을 중심으로 찾아서 카드 내역을 선택해주세요" — 소학회 회의비 공문의 180,000원으로 그날 결제 240,000원 · 122,000원 중 하나를 못 골랐다)
    report, report_from, report_log = report_spent(item.files, skip=item.receipts, read_text=read_text)
    item.read_log += report_log
    ai_spent, ai_spent_from = _ai_spent(ai)
    receipt_amounts = sorted({r.amount for r in receipts if r.amount})
    from_ai = bool(receipts) and receipts is ai_receipts
    if len(receipt_amounts) > 1:
        item.notes.append(("AI 가 읽은 " if from_ai else "") + "영수증 금액이 여럿: " + ", ".join(f"{a:,}" for a in receipt_amounts))
    sources = [("폴더 이름", parsed.amount),
               ("영수증(AI 로 읽음)" if from_ai else f"영수증({item.receipt_pages[0]})" if item.receipt_pages else "영수증",
                receipt_amounts[0] if len(receipt_amounts) == 1 else None),
               ("회의록", minutes.amount if minutes else None), (report_from, report), (ai_spent_from, ai_spent),
               ("물품 표", item.goods.total if item.goods else None)]
    known = [(where, value) for where, value in sources if value]
    if known:
        item.amount_from, item.amount = known[0]
        if item.amount_from == "폴더 이름" or item.amount_from.startswith(("회의록", "결과보고")):
            # 사람이 적은 금액 · 회의록의 금액이 있으면 그림 영수증을 못 읽은 것은 알릴 일이 아니다 — 확인할 것이 그것에 묻혔다(2026-11-11).
            # 물품 표 합계는 구매 계획이라 결제 금액과 다를 수 있어 그대로 알린다
            item.notes = [n for n in item.notes if not n.startswith("글자를 못 읽는 영수증")]
        differ = {value for _w, value in known}
        if len(differ) > 1:
            item.notes.append("금액이 서로 다름: " + " · ".join(f"{w} {v:,}" for w, v in known))
    if notice is not None and notice.amount:
        item.plan_amount = notice.amount        # 참고로만 — 결제 건 고르기에 쓰지 않는다
    foreign = next((r.foreign for r in receipts if r.foreign), "")
    if item.amount_from == "물품 표" and item.picture_pages:
        item.notes.append("금액을 물품 표 합계에서 읽음(구매 계획일 수 있음) — 영수증 금액과 같은지 확인" + _picture_hint(item, ai))
    elif item.amount is None and foreign:
        item.notes.append(f"영수증 금액이 외화({foreign})라 원화 금액을 모름 — 넣을 때 미청구 카드내역에서 사용일 · 가맹점이 맞는 줄을 "
                          "앱이 고르고(못 고르면 직접) 그 결제 금액으로 넣습니다")
    elif item.amount is None:
        item.notes.append("금액을 모름 — 영수증 · 회의록 · 결과보고에서 쓴 금액을 못 읽음"
                          + (f"(공문의 계획 금액 {item.plan_amount:,}원은 쓰지 않음)" if item.plan_amount else "")
                          + ". 넣을 때 미청구 카드내역에서 맞는 줄을 직접 고르시면 그 결제 금액으로 넣습니다" + _picture_hint(item, ai))
    if ai is not None and ai.get("stale") and (item.amount is None or item.amount_from in PLAN_SOURCES):
        item.ai_read = False                    # 그 전 판은 회의록 · 공문 PDF 의 뒤쪽 그림까지 보라고 하지 않았다 — 한 번 다시 읽는다(card_ai.lookup)

    item.merchant = next((r.merchant for r in receipts if r.merchant), "") or (minutes.merchant if minutes else "")
    item.shop_address = next((r.address for r in receipts if r.address), "")
    item.card_last = next((r.card_last for r in receipts if r.card_last), "")
    item.approval = next((r.approval for r in receipts if r.approval), "")
    other_day = next((r.used for r in receipts if r.used), None) or (minutes.used if minutes else None)
    where = ("영수증(AI)" if from_ai else "영수증") if receipts else "회의록"
    if item.used is None and other_day:
        item.used = other_day
        item.notes.append(f"사용일은 {where}에서: {other_day:%m-%d}")
    elif item.used and other_day and other_day != item.used:
        item.notes.append(f"사용일이 다름: 폴더 {item.used:%m-%d} · {where} {other_day:%m-%d}")

    # 청구구분 — 이름 표시 → 회의록 → 물품 표 → 기타
    if parsed.req_div:
        item.req_div, item.req_div_from = parsed.req_div, f"폴더 이름 '{parsed.div_word}'" if parsed.div_word else "폴더 이름"
        if minutes_files and parsed.req_div != "17":
            item.notes.append(f"회의록이 있는데 청구종류는 {item.req_div_name} — 맞는지 확인")
    elif minutes_files:
        item.req_div, item.req_div_from = "17", "회의록"
        if item.goods:
            item.notes.append("회의록과 물품 표가 함께 있음 — 회의비로 봄(아니면 폴더 이름에 [소모품])")
    elif item.goods:
        item.req_div, item.req_div_from = "85", "물품 표"
    else:
        item.req_div, item.req_div_from = "90", "회의록 · 물품 표 없음"
    if item.req_div == "17" and not item.minutes and item.meeting is None:
        item.notes.append("회의비인데 회의록이 없음" + (" — 특강 · 행사 결과보고 · 계획(안) · 서명부가 있으면 결제 건 폴더에 넣어 주세요"
                                                       if not item.event_docs else ""))
    if item.req_div == "97":
        item.conference = read_conference(item, read_text)
    from_ai = ai_keys(item.meeting)
    if item.req_div == "17" and from_ai:
        # AI 가 실제로 채운 칸만 — .hwpx 가 다 채운 건에까지 같은 글을 달면 정작 볼 것이 묻혔다(담당자 2026-11-11 "가독성이 너무 좋지 않습니다")
        item.notes.append("AI 가 회의록에서 읽은 칸: " + " · ".join(MEETING_LABELS[k] for k in from_ai) + " — 회의록등록 창에서 맞는지 확인")
    if item.req_div == "17":
        # 영수증이 없으면 ERP 의 카드매출전표로 갈음하는데, 회의 장소(공문 · 회의록)와 가맹점 주소의 도 · 시가 같아야 한다(담당자 2026-10-20)
        item.meeting_region, item.meeting_region_from = meeting_region(minutes.place if minutes else "",
                                                                        read_text(item.notice) if item.notice else "")
        conflict = region_conflict(item.meeting_region, item.shop_address)
        if conflict:
            item.notes.append(conflict)
        item.snack, item.snack_from = snack_of(item.name, minutes, item.merchant, ai.get("snack") if ai else None)
        if item.snack and item.snack_from.startswith(("가맹점", "AI")):
            item.notes.append(f"다과비로 봄({item.snack_from}) — 식비면 폴더 이름에 '식비' 를 넣으세요")
    if item.req_div == "85" and not item.goods:
        item.notes.append("소모성물품인데 물품 표(품명 · 수량 · 단가 · 금액 엑셀)가 없음")
    if not item.title:
        item.notes.append("건명이 없음 — 폴더 이름에 사용일 뒤로 적어 주세요")
    # 미리 보기에서 사람이 고친 값이 폴더 · 영수증 · 회의록 · AI 보다 먼저(card_edits, 담당자 2026-12-14)
    from . import card_edits
    card_edits.apply(item)
    return item


def _picture_hint(item: CardItem, ai: dict | None) -> str:
    """금액을 계획(공문 · 물품 표)에서 읽었거나 모를 때 — 영수증일 수 있는 그림이 어디 있는지, AI 가 어떻게 됐는지."""
    if not item.picture_pages:
        return ""
    where = " · 영수증일 수 있는 그림: " + ", ".join(item.picture_pages)
    if ai is not None and ai.get("reading"):
        return where + " — AI 가 읽는 중"
    if ai is not None and ai.get("failed"):
        return where + " — AI 로 읽지 못함, 그 쪽의 영수증을 보고 [이 결제 건 고치기] 로 금액을 고치세요"
    if ai is not None and not ai.get("stale"):
        return where + " — AI 도 그 그림에서 금액을 못 읽음, 그 쪽을 보고 [이 결제 건 고치기] 로 금액을 고치세요"
    return where + " — AI 로 읽습니다(Claude Code 가 없으면 그 쪽을 보고 [이 결제 건 고치기] 로 고치세요)"


def snack_of(folder_name: str, minutes: Minutes | None, merchant: str, ai_snack: bool | None = None) -> tuple[bool, str]:
    """회의비가 다과비인지와 그 근거 — 폴더 이름(사람이 적은 것) → AI 가 영수증 품목으로 본 것 → 회의록(사용처 · 안건 · 내용)
    → 가맹점 이름(카페 · 빵집 꼴, 약함)."""
    name = re.sub(r"\s+", "", folder_name or "")
    if any(w in name for w in SNACK_WORDS):
        return True, "폴더 이름"
    if any(w in name for w in MEAL_WORDS):
        return False, "폴더 이름"
    if ai_snack is not None:
        return ai_snack, "AI 가 영수증 품목으로 판단"
    if minutes is not None:
        text = re.sub(r"\s+", "", " ".join([minutes.merchant, minutes.agenda] + list(minutes.content)))
        if any(w in text for w in SNACK_WORDS) and not any(w in text for w in MEAL_WORDS):
            return True, "회의록"
    shop = re.sub(r"\s+", "", merchant or "").lower()
    if shop and any(w in shop for w in SNACK_SHOP_WORDS):
        return True, f"가맹점 '{merchant.strip()}'"
    return False, ""


def load_job(folder: str, read_text=pdf_text, ai_lookup=None) -> CardJob:
    """카드 폴더 → 비목마다 청구서 · 결제 건.

    - **청구서 폴더**(담당자 2026-11-11): 이름이 대표적요 그대로인 '03_[비목명] 카드 결제 건(26.10.09.~26.11.08.)' · '03_SK프로젝트 카드 결제 건(26.11.09.-12.08.)'
      (비목은 앞 번호 — 대괄호는 없어도 된다, 2026-12-16) — 그 폴더 하나가 청구서 하나,
      안의 'YYMMDD_(NN)_건명' 폴더가 결제 건(NN = 청구종류 번호, 'MMDD_…' 도). 청구서 폴더 바로 아래 파일은 보지 않는다. 결제 기간 폴더를 고르면 그 안의 청구서 폴더마다 청구서 하나.
    - 옛 모양: 결제 기간 폴더 안의 '<비목명> MMDD <건명>' 결제 건 폴더 · 비목 이름만 있는 폴더 — 비목마다 청구서 하나로 모은다.
    """
    folder = os.path.normpath(folder)
    job = CardJob(folder=folder)
    name = os.path.basename(folder)
    parent = parse_period(os.path.basename(os.path.dirname(folder)))
    own = claim_name(name, folder)
    if own is not None:
        period = claim_period(name, parent)
        if period:
            job.start, job.end = period
        job.sheets = [_claim_sheet(folder, own, period, job, read_text, ai_lookup=ai_lookup)]
        return job
    period = parse_period(name)
    if period:
        job.start, job.end = period
    items: list[CardItem] = []
    claims: list[CardSheet] = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        job.notes.append("폴더를 열지 못함")
        return job
    for name in names:
        path = os.path.join(folder, name)
        if name.startswith((".", "~$")):
            continue
        if not os.path.isdir(path):
            job.skipped.append(f"{name} (기간 폴더 바로 아래 파일 — 결제 건 폴더에 넣어야 붙습니다)")
            continue
        sub_claim = claim_name(name, path)
        if sub_claim is not None:
            claims.append(_claim_sheet(path, sub_claim, claim_period(name, period), job, read_text, prefix=name + "\\", ai_lookup=ai_lookup))
        elif parse_item_name(name, period).mmdd:
            items.append(read_item(path, period, read_text=read_text, ai_lookup=ai_lookup))
        elif is_category_folder(name):
            code = _category_of(name)
            subs = sorted(n for n in os.listdir(path) if os.path.isdir(os.path.join(path, n)) and not n.startswith("."))
            for sub in subs:
                if parse_item_name(sub, period).mmdd:
                    items.append(read_item(os.path.join(path, sub), period, code_hint=code, read_text=read_text, ai_lookup=ai_lookup))
                else:
                    job.skipped.append(f"{name}\\{sub} (이름에 사용일 MMDD 가 없음)")
        else:
            job.skipped.append(f"{name} (이름에 사용일 MMDD 가 없음)")
    by_code: dict[str, CardSheet] = {}
    for item in sorted(items, key=lambda i: (i.used or dt.date.max, i.name)):
        sheet = by_code.setdefault(item.code, CardSheet(item.code, job.start, job.end))
        sheet.items.append(item)
    job.sheets = sorted(by_code.values(), key=lambda s: s.code or "99") + claims
    if claims and not job.start:
        firsts = [s for s in claims if s.start]
        if firsts:
            job.start, job.end = min(s.start for s in firsts), max(s.end for s in firsts)
    return job


def _claim_sheet(folder: str, claim: ClaimName, period, job: CardJob, read_text, prefix: str = "", ai_lookup=None) -> CardSheet:
    """청구서 폴더 하나 → 청구서 하나. 안의 'YYMMDD_(NN)_건명' 폴더가 결제 건(카드 사용 건마다 하나)이고, 비목은 청구서 폴더의 것."""
    title = os.path.basename(os.path.normpath(folder)).strip()
    sheet = CardSheet(claim.code, *(period or (None, None)), title=title, folder=folder)
    if claim.note:
        job.notes.append((prefix and f"{title}: ") + claim.note)
    items: list[CardItem] = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        job.notes.append(f"{title}: 폴더를 열지 못함")
        return sheet
    number_files = claim_number_files(folder)      # 신청 엑셀 · 명단 — 학번 · 사번만 찾아본다(증빙 아님)
    number_cache: dict = {}
    for name in names:
        path = os.path.join(folder, name)
        if name.startswith((".", "~$")) or name == "Thumbs.db":
            continue
        if not os.path.isdir(path) or _skip_dir(name):
            continue        # 청구서 폴더 바로 아래 파일(공문 · 신청 엑셀 …) · '기타' 폴더는 보지 않는다 — 증빙은 카드 사용 건 폴더마다(담당자 2026-11-11)
        if not parse_item_name(name, period).mmdd:
            job.skipped.append(f"{prefix}{name} (이름이 '사용일_(청구종류 번호)_건명' 꼴이 아님 — 예 '261012_(17)_회의')")
            continue
        item = read_item(path, period, code_hint=claim.code, read_text=read_text, ai_lookup=ai_lookup,
                         number_files=number_files, number_cache=number_cache)
        if item.code != claim.code:
            if item.code:
                item.notes.append(f"결제 건 이름의 비목({item.code})이 청구서 폴더의 비목({claim.code})과 다름 — 청구서 폴더의 비목으로 넣음")
            item.code = claim.code
            item.notes = [n for n in item.notes if "비목으로 읽지 못함" not in n]
        items.append(item)
    sheet.items = sorted(items, key=lambda i: (i.used or dt.date.max, i.name))
    return sheet


def files_mark(folder: str, files: list[str]) -> str:
    """파일 모양 — 이름 · 크기 · 고친 때(card_ai.signature 와 같은 것을 글로)."""
    parts = []
    for path in sorted(files):
        try:
            stat = os.stat(path)
            parts.append(f"{os.path.relpath(path, folder)}|{stat.st_size}|{int(stat.st_mtime)}")
        except OSError:
            parts.append(f"{os.path.relpath(path, folder)}|?")
    return "\n".join(parts)


def files_changed(old: CardItem, new: CardItem) -> list[str]:
    """두 번 읽은 사이 바뀐 파일 이름(더한 것 · 뺀 것 · 고친 것)."""
    before = {line.rsplit("|", 2)[0]: line for line in old.files_seen.splitlines() if line}
    after = {line.rsplit("|", 2)[0]: line for line in new.files_seen.splitlines() if line}
    return sorted(name for name in set(before) | set(after) if before.get(name) != after.get(name))


def reread_item(sheet: CardSheet, index: int, read_text=pdf_text, ai_lookup=None) -> CardItem:
    """청구서의 결제 건 하나만 폴더에서 다시 읽어 바꿔 넣는다 — 멈춘 카드청구를 이어 넣을 때 멈춘 결제 건의 바뀐 파일을 쓰게(담당자 2026-12-14
    "이어서 시작할 때는 멈춘 폴더의 파일만 다시 읽고 변경된 파일을 사용하기"). 다른 결제 건 · 저장 표시는 그대로. 새 결제 건(저장 표시 없음)."""
    old = sheet.items[index]
    period = (sheet.start, sheet.end) if sheet.start and sheet.end else None
    folder = getattr(sheet, "folder", "")
    item = read_item(old.folder, period, code_hint=sheet.code or old.code, read_text=read_text, ai_lookup=ai_lookup,
                     number_files=claim_number_files(folder) if folder else ())
    if folder and sheet.code and item.code != sheet.code:
        item.code = sheet.code                      # 청구서 폴더의 비목(_claim_sheet 와 같게)
        item.notes = [n for n in item.notes if "비목으로 읽지 못함" not in n]
    sheet.items[index] = item
    return item


def looks_like_card_folder(folder: str) -> bool:
    """'자동' 판정 — 이름이 결제 기간이고 안에 결제 건 폴더(사용일 MMDD)가 하나라도 있으면 카드청구 폴더."""
    period = parse_period(os.path.basename(os.path.normpath(folder)))
    if not period:
        return False
    try:
        names = os.listdir(folder)
    except OSError:
        return False
    for name in names:
        path = os.path.join(folder, name)
        if not os.path.isdir(path):
            continue
        if parse_item_name(name, period).mmdd:
            return True
        if is_category_folder(name):
            try:
                if any(parse_item_name(sub, period).mmdd for sub in os.listdir(path)):
                    return True
            except OSError:
                continue
    return False


# ── ERP 미청구 카드내역에서 결제 건 고르기 ─────────────────────────────
@dataclass
class Payment:
    """ERP 카드청구 화면의 미청구 카드내역 한 줄(실측 14절 — k_USED_DATE · k_SHOP_NAME · k_APPRNO · k_USED_COST · k_BAL_AMT · k_CARD_NO)."""
    index: int
    used: dt.date | None = None
    amount: int | None = None      # 사용금액
    balance: int | None = None     # 남은 금액(아직 청구 안 한 것)
    shop: str = ""
    card_last: str = ""
    approval: str = ""
    user: str = ""

    def label(self) -> str:
        day = f"{self.used:%m-%d}" if self.used else "?"
        money = f"{self.amount:,}" if self.amount is not None else "?"
        return f"{day} {self.shop or '?'} {money}원" + (f" (카드 …{self.card_last})" if self.card_last else "")


def _grid_date(text: str) -> dt.date | None:
    digits = re.sub(r"\D", "", str(text or ""))
    return _date(int(digits[:4]), int(digits[4:6]), int(digits[6:8])) if len(digits) >= 8 else None


def payment_from_cells(index: int, cells: dict) -> Payment:
    """그리드 줄의 열 값(k_* → 글자) → Payment. 금액은 title 의 콤마 없는 원본 값일 수도, 콤마 든 글자일 수도 있다."""
    card = re.sub(r"[\s\-]", "", str(cells.get("k_CARD_NO", "") or ""))
    return Payment(index=index, used=_grid_date(cells.get("k_USED_DATE", "")),
                   amount=parse_amount(cells.get("k_USED_COST")), balance=parse_amount(cells.get("k_BAL_AMT")),
                   shop=str(cells.get("k_SHOP_NAME", "") or "").strip(),
                   card_last=card[-4:] if re.search(r"\d{4}$", card) else "",
                   approval=re.sub(r"\D", "", str(cells.get("k_APPRNO", "") or "")),
                   user=str(cells.get("k_USER_NM", "") or "").strip())


def _shop_key(text: str) -> str:
    text = re.sub(r"\(주\)|㈜|주식회사|\(유\)|유한회사", "", str(text or ""))
    return normnm(text).lower()


# 영문 상호의 낱말 중 가맹점을 가리지 못하는 말 — 'ANTHROPIC* CLAUDE TEAM' 과 'Anthropic, PBC' 는 'anthropic' 으로 같다(2026-12-15 실제)
SHOP_WORDS_GENERIC = {"corp", "corporation", "company", "korea", "store", "shop", "team", "online", "service", "services", "group",
                      "limited", "global", "international", "payment", "payments", "the", "and", "inc", "llc", "ltd", "pbc"}


def _shop_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", str(text or "").lower()) if w not in SHOP_WORDS_GENERIC}


def shop_match(ours: str, theirs: str) -> bool:
    """가맹점이 같은지 — 한쪽이 다른 쪽을 품거나(띄어쓰기 · (주) 무시), 영문 상호는 가맹점을 가리는 낱말(4자 이상)이 같으면."""
    a, b = _shop_key(ours), _shop_key(theirs)
    if len(a) >= 2 and len(b) >= 2 and (a in b or b in a):
        return True
    return bool(_shop_words(ours) & _shop_words(theirs))


def _approval_key(value) -> str:
    """승인번호 견주기 — 숫자만, 앞자리 0 무시(목록은 숫자로 읽혀 앞 0 이 빠질 수 있다)."""
    return re.sub(r"\D", "", str(value or "")).lstrip("0")


def _paid(payment: Payment) -> int | None:
    """목록 줄의 아직 청구하지 않은 금액 — 남은 금액이 없으면 사용금액."""
    return payment.balance if payment.balance is not None else payment.amount


NEAR_DAYS = 3                    # 그날 결제가 없을 때 같은 금액 줄을 찾아보는 사용일 앞뒤 날 수
# 행사 전체의 쓴 금액일 수 있는 출처 — 그날 결제는 그보다 적을 수 있다(pick)
DOC_TOTAL_SOURCES = ("결과보고", "회의록")


def pick(item: CardItem, payments: list[Payment], taken=(), guess: bool = True) -> tuple[int | None, str]:
    """결제 건 폴더 하나에 맞는 목록 줄 — 하나로 확실할 때만 그 index, 아니면 (None, 까닭).
    승인번호가 같은 줄 → 아니면 사용일이 같고 남은 금액(또는 사용금액)이 같은 줄 → 여럿이면 카드 뒷자리 · 가맹점으로 좁힌다.
    금액을 모르면 고르지 않는다(그날 결제가 하나뿐이어도 다른 카드 · 다른 건일 수 있다) — 가맹점까지 맞을 때만.
    guess 면 그날 그 금액이 없을 때 짐작으로도 고른다(가맹점이 맞는 줄 하나 — 이유 끝에 '다름(확인)'). 공문 · 계획(안)의 금액으로는 고르지 않는다
    (read_item 이 금액으로 쓰지 않는다 — 담당자 2026-12-15 "계획안 금액은 무시하고 회의록이나 결과보고에 있는 금액을 중심으로").
    assign 은 먼저 짐작 없이 고르고 남은 폴더만 짐작한다 — 금액이 맞는 다른 폴더의 줄을 짐작이 가로채지 않게."""
    pool = [p for p in payments if p.index not in taken and (p.balance is None or p.balance > 0)]
    mine = _approval_key(item.approval)
    if mine:
        same = [p for p in pool if _approval_key(p.approval) == mine]
        if len(same) == 1:
            # 승인번호가 맞으면 그 줄 — 금액이 달라도(영수증의 할인 전 합계를 읽은 것일 수 있다) 고르고 다르다고 알린다(2026-11-16 검수)
            if item.amount is None or item.amount in (same[0].balance, same[0].amount):
                return same[0].index, f"승인번호 {item.approval} 가 같음"
            return same[0].index, (f"승인번호 {item.approval} 가 같음 — 금액은 폴더 {item.amount:,}원 · 목록 "
                                   f"{(same[0].balance or same[0].amount or 0):,}원으로 다름(확인)")
    if not item.used:
        return None, "사용일을 몰라 고르지 않음"
    day = [p for p in pool if p.used == item.used]

    def fits(p: Payment) -> bool:
        """짐작해도 될 줄 — 영수증의 카드 뒷자리 · 승인번호와 다른 줄은 아니다."""
        return ((not item.card_last or not p.card_last or p.card_last == item.card_last)
                and (not mine or not _approval_key(p.approval) or _approval_key(p.approval) == mine))

    def near_same() -> list[Payment]:
        """사용일 앞뒤 며칠(NEAR_DAYS) 안의 같은 금액 줄 — 폴더 이름의 날짜가 행사한 날이고 결제는 다음 날인 때가 있다."""
        if item.amount is None:
            return []
        return [p for p in pool if p.used and p.used != item.used and abs((p.used - item.used).days) <= NEAR_DAYS
                and item.amount in (p.balance, p.amount) and fits(p)]

    def other_days() -> str:
        """그날 말고 같은 금액이 있는 줄 — 사람이 어디를 볼지(목록 전체에서)."""
        if item.amount is None:
            return ""
        same = [p for p in pool if p.used != item.used and item.amount in (p.balance, p.amount)]
        return (" · 같은 금액은 다른 날에: " + ", ".join(p.label() for p in same[:4])) if same else ""

    if not day:
        near = near_same()
        if guess and len(near) == 1:
            return near[0].index, (f"{near[0].used:%m-%d} 의 같은 금액 줄 하나 — 사용일이 폴더({item.used:%m-%d})와 다름(확인)")
        return None, f"{item.used:%m-%d} 에 쓴 미청구 결제 건이 목록에 없음" + other_days()
    cands = day
    if item.amount is not None:
        cands = [p for p in day if item.amount in (p.balance, p.amount)]
        if not cands:
            loose = [p for p in day if fits(p)]
            # 그날 그 금액이 없어도 가맹점이 맞는 줄이 하나면 그 줄 — 읽은 금액(공문 · 회의록 · AI)이 틀린 때가 있다(2026-12-14 실제:
            # 폴더 셋이 모두 30,000원으로 읽혀 그날의 150,000원 결제 건을 못 고르고 사람에게 물었다). 금액은 확인할 것으로 남긴다
            shops = [p for p in loose if item.merchant and shop_match(item.merchant, p.shop)]
            if guess and len(shops) == 1:
                found = shops[0]
                return found.index, (f"사용일 · 가맹점이 맞는 줄 하나 — 금액은 폴더 {item.amount:,}원"
                                     + (f"({item.amount_from})" if item.amount_from else "")
                                     + f" · 목록 {(_paid(found) or 0):,}원으로 다름(확인)")
            # 사용일 앞뒤 며칠 안에 같은 금액 줄이 하나면 그 줄 — 폴더 이름의 날짜는 행사한 날이라 결제한 날과 다를 수 있다
            # (2026-12-15 실제: 특강 결과보고 폴더 11-20 의 회의비가 그날 목록에 없었다)
            near = near_same()
            if guess and len(near) == 1:
                found = near[0]
                return found.index, (f"{found.used:%m-%d} 의 같은 금액 줄 하나 — 사용일이 폴더({item.used:%m-%d})와 다름(확인)")
            # 금액이 결과보고 · 회의록에 적힌 행사 전체의 쓴 금액이면 그날 결제가 그보다 적을 수 있다 — 그날 그 금액 안에 드는 줄이 하나면 그 줄
            # (2026-12-15 실제: 특강 결과보고의 456,000원으로 그날 결제 노천민물장어 150,000원 하나를 못 골랐다). 영수증 · 사람이 적은 금액은
            # 결제 금액 그대로라 이렇게 짐작하지 않는다
            if guess and item.amount_from.startswith(DOC_TOTAL_SOURCES):
                under = [p for p in loose if (_paid(p) or 0) and (_paid(p) or 0) <= item.amount]
                if len(under) == 1:
                    found = under[0]
                    return found.index, (f"그날 {item.amount_from}의 금액 {item.amount:,}원 안에 드는 줄 하나 — "
                                         f"목록 {(_paid(found) or 0):,}원으로 다름(확인)")
            why = (f"{item.used:%m-%d} 에 {item.amount:,}원" + (f"({item.amount_from}에서 읽음)" if item.amount_from else "")
                   + "인 결제 건이 없음")
            return None, why + " — 그날: " + ", ".join(p.label() for p in day[:5]) + other_days()
    if len(cands) > 1 and item.card_last:
        narrowed = [p for p in cands if p.card_last == item.card_last]
        cands = narrowed or cands
    shop_hit = False
    if item.merchant and (len(cands) > 1 or item.amount is None):
        narrowed = [p for p in cands if shop_match(item.merchant, p.shop)]
        if narrowed:
            cands, shop_hit = narrowed, True
    if len(cands) > 1:
        return None, f"맞는 결제 건이 {len(cands)}개 — " + ", ".join(p.label() for p in cands[:5])
    found = cands[0]
    if item.amount is None and not shop_hit:
        return None, f"금액을 몰라 고르지 않음 — 그날 후보: {found.label()}"
    if item.card_last and found.card_last and found.card_last != item.card_last:
        return None, f"카드 뒷자리가 다름(영수증 …{item.card_last} · 목록 …{found.card_last})"
    if mine and _approval_key(found.approval) and _approval_key(found.approval) != mine:
        # 영수증 승인번호와 다른 결제 건 — 그날 같은 금액이 그 줄 하나여도 다른 결제다(원래 결제가 이미 청구됐거나 날짜가 틀림, 2026-11-16 검수)
        return None, f"승인번호가 다름(영수증 {item.approval} · 목록 {found.approval}) — 그날 후보: {found.label()}"
    why = ["사용일"] + (["금액"] if item.amount is not None else []) + (["가맹점"] if shop_hit else [])
    return found.index, " · ".join(why) + " 이 맞는 줄 하나"


def assign(items: list[CardItem], payments: list[Payment]) -> list[tuple[int | None, str]]:
    """청구서의 결제 건들을 목록 줄에 짝짓는다. 두 폴더가 같은 줄을 고르면 둘 다 사람에게.
    한 번 짝지은 뒤 남은 폴더는 이미 짝지은 줄을 빼고 다시 본다(같은 날 같은 금액 둘 중 하나가 승인번호로 정해진 경우).
    짐작(가맹점 — pick 의 guess)은 금액 · 승인번호로 맞는 줄이 다 정해진 뒤에만 한다 — 짐작이 금액이 맞는 다른 폴더의 줄을
    가로채면 두 폴더가 같은 줄을 가리켜 둘 다 사람에게 갔다. 짐작끼리는 같은 남은 줄을 두고 한꺼번에 골라 둘이 같은 줄이면 둘 다 사람에게."""
    result = [pick(item, payments, guess=False) for item in items]
    for guess in (False, True):
        for _ in range(3):
            chosen: dict[int, list[int]] = {}
            for i, (index, _why) in enumerate(result):
                if index is not None:
                    chosen.setdefault(index, []).append(i)
            for index, who in chosen.items():
                if len(who) > 1:
                    for i in who:
                        result[i] = (None, "다른 결제 건 폴더와 같은 줄을 가리킴 — " + ", ".join(items[j].name for j in who))
            taken = {index for index, _w in result if index is not None}
            open_ = [i for i, (index, why) in enumerate(result) if index is None and not why.startswith("다른 결제 건 폴더")]
            tries = {i: pick(items[i], payments, taken, guess=guess) for i in open_}
            changed = False
            for i, again in tries.items():
                if again[0] is not None:
                    result[i] = again
                    changed = True
                elif guess:
                    result[i] = again           # 짐작까지 해 본 까닭
            if not changed:
                break
    return result
