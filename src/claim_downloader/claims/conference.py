"""(97) 학회참가 증빙 — 카드청구에서 학술행사참가 창을 앱이 작성한다.

담당자 2026-12-14 "증빙에서 등록을 클릭해서 등록된 행사(학회)가 있는지 검색을 해보고 있으면 해당 학회 선택 없으면 등록을 클릭해서 학회 정보 입력 후
등록해서 등록한 학회를 선택하고 참여자정보를 넣으면 됩니다. 참여자 정보는 참여인력만 넣을 수 있습니다" · 2026-12-15 "브라우저 열려있으니깐 필요한 구조
알아서 파악해주세요" · "학회참가에 대해서 이전에 등록하는 방법은 알려드렸습니다".

실측(2026-12-15 18:26 — 담당자가 (97) 결제 건의 증빙 창을 여는 동안 앱이 저절로 남긴 화면 구조 4장. 사람 이름 · 값은 적지 않는다):

- 카드청구 작성 화면에서 (97) 을 고르면 증빙 [등록](`#btn_addEvid`) → **학술행사참가** `rcomm_0145_01.act`(별도 창 · 숨은 `#RTN_FUNC`=`ctl.fn_evidCallback` ·
  `#REQ_DIV_CD`=97 · `#INNOVATION_RAW_YN`). 행사명 `#CONF_NAME`(읽기전용) + 돋보기 `#btnConfSearch` · 주관단체명 `#CONF_ORG_NAME` · 개최기간 `#CONF_ST_DT` ~
  `#CONF_ED_DT` · 개최지명 `#CONF_LOC`(모두 읽기전용 — 고른 행사에서 온다) · 숨은 `#CONF_SEQ_NO`(고른 행사의 코드, 필수) ·
  참여기간* `#CONF_ENT_ST_DT` / `#CONF_ENT_ED_DT`(YYYY-MM-DD, 기본 오늘) + 시 `#CONF_ENT_ST_HOUR`('00시' …) · 분 `#CONF_ENT_ST_MIN`('00분' · '10분' … '50분') ·
  끝도 같은 꼴(`#CONF_ENT_ED_HOUR` · `#CONF_ENT_ED_MIN`) · 논문명 `#CONF_THESIS_NM` · 발표주제명 `#CONF_PTTHM_NM`(선택, 첨부 칸 둘) · 국내/국외 라디오
  `#DAF_CD1`(기본) / `#DAF_CD2` · 참여자 표 `#partInfo`(학번(직번) · 국가연구자번호(KRI) · 성명 `#EMP_NM` · 소속, 줄마다 체크 `supOrgChk`) + [행 추가]
  `#btnRowAdd`(97 이면 혁신법 과제(`INNOVATION_RAW_YN`=Y)는 popPartHmInfo, 아니면 다른 사람 찾기 창 — 그 창은 아직 못 봤다) · [행 삭제] `#btnRowDel` ·
  [저장] `#btn_save`(fn_save → validate → 저장 → opener 의 fn_evidCallback) · 닫기.
- 돋보기 → **학술행사조회 및 등록,수정** `rcomm_0145_02.act`(별도 창 1000×750, `#RTN_FUNC`=`uf_rcomm_0145_02Params`): 개최기간 `#START_DATE` ~ `#END_DATE`
  (기본 한 달 전 ~ 오늘, 6개월을 넘으면 '개최기간은 6개월을 초과할 수 없습니다') · `#SEARCH_NM`(학술행사명/주관단체명) · [검색] `#btn_search`(글자 없음) ·
  결과 JGM 그리드(줄마다 체크 — `grid.checkMgr`) · [확인] `#btn_cfrm`(체크한 첫 줄을 opener 에 넣고 창을 닫음, 없으면 '행사를 선택하여 주시기 바랍니다') ·
  [등록] `#btn_reg`(체크를 풀고 아래 등록 칸 `#obj_info` 을 펼침 — 저장 아님) · [수정] `#btn_mod` · [삭제] `#btn_del`(누르지 않는다).
  등록 칸: 학술행사명* `#CONF_NAME` · 주관단체명* `#CONF_ORG_NAME` · 개최기간* `#CONF_ST_DT` ~ `#CONF_ED_DT` · 개최국* `#NATION_CD`/`#NATION_NM`(기본 KR 한국) +
  `#btnNation` · 개최지* `#CONF_LOC` · **부실학회여부확인완료(*) `#INSF_SCTY_CHK_YN`** · [초기화] `#btn_listInit` · [저장] `#btn_save`.

실측 둘(2026-12-16 09:50 ~ 09:51 — 담당자가 학회를 직접 등록하는 동안 앱이 저절로 남긴 화면 구조 8장): 담당자는 [등록] 칸에 학술행사명 · 주관단체명 ·
개최기간 · 개최지를 넣고(개최국은 기본값 그대로) **부실학회여부확인완료는 체크하지 않은 채**(그 체크 칸은 등록 칸을 펼쳐도 숨어 있었다) 등록 칸의 [저장] →
ERP 확인 창 '저장하시겠습니까?' · '저장되었습니다.' → 목록에 그 학회 한 줄(부실학회확인 N) → 그 줄을 체크하고 [확인]. 참여자 [행 추가] 는 혁신법 과제가 아니면
**참여인력선택** `rcomm_0029_01.act`(#EMP_NM · #btn_search · JGM 체크(여럿, #CHK_GB=3) · [확인] #btnItem · 숨은 #RTN_FUNC=uf_rcomm_0010_01Params ·
#START_DATE/#END_DATE = 오늘 — 그날 참여 중인 사람만 보이는 것으로 보임) — 열 k_EMP_NO · k_EMP_NM · k_BLNG_DEPT_NM · k_PART_TRM_DT.

앱이 하는 것: 증빙 [등록] → 돋보기 → 개최기간(학회 기간 앞뒤 한 달, 모르면 사용일 둘레) · 학술행사명으로 [검색] → 학회명(띄어쓰기 · 대소문자 무시, 영문 낱말)과
개최기간이 맞는 줄이 **하나로 확실할 때만** 체크 → [확인]. 없으면 **담당자가 한 대로 앱이 등록한다**(담당자 2026-12-16 "학회참가는 내가 했던대로 만들거나
검색해서 선택하면 됩니다"): [등록] 칸을 펼쳐 학술행사명 · 주관단체명 · 개최기간 · 개최지를 채우고 그 칸의 [저장](확인 창은 [확인]) → 다시 찾아 고른다.
부실학회여부확인완료는 담당자처럼 체크하지 않는다(체크는 학회를 확인했다는 표시라 앱이 대신하지 않는다 — 신청 전 확인에 남김). 칸이 비어 있으면(학회명 ·
주관단체 · 기간 · 장소를 폴더에서 못 읽음) 저장하지 않고 사람이 넣어 [저장] 한다. 그다음 참여기간(고른 행사의 개최기간 · 09:00 ~ 18:00) · 국외 학회면 '국외' ·
참여자 — 결제 건 폴더에 이름이 나오는 참여인력만(card_erp.conference_people) [행 추가] 창에서 하나로 확실한 줄 · [확인] → 학술행사참가 [저장].
확실하지 않은 단계는 그 창을 열어 둔 채 노란 띠로 사람에게(한 번 작성하면 화면 구조가 저절로 남는다).

누르는 것(tests/test_safety.py): 증빙 [등록] · 돋보기 · [검색] · 고른 줄의 체크 · [확인](학술행사조회 #btn_cfrm · 사람 찾기 창 #btnItem 이나 글자 '확인') ·
[등록](등록 칸을 펼침) · 등록 칸의 [저장](칸을 다 채웠을 때만) · 참여자 [행 추가] · 국외 라디오 · 학술행사참가 [저장]. 값을 넣는 칸은 개최기간 · 검색 칸 ·
등록 칸 넷 · 참여기간 · 사람 찾기 창의 검색 칸. [수정] · [삭제] · [초기화] · 부실학회 체크 · 개최국 돋보기 · 행 삭제 · 첨부는 없다. 이 모듈은 브라우저 도구를
들여오지 않는다 — card_erp 가 넘겨준 창만 쓴다.
"""
from __future__ import annotations

import datetime as dt
import re
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass, field

from . import attendees, card, participants as part_mod
from .attach import CLICK_TEXT_JS
from .form import SET_SELECT_JS, SET_TEXT_JS, read_state
from .payee import CLICK_ID_JS, close_stale, find_popup, open_popup, wait_closed, wait_until

Ask = Callable[[str], bool]
MAX_ASKS = 3

EVIDENCE_ID = "btn_addEvid"          # 카드청구 작성 화면 증빙 [등록] → 학술행사참가
CONF_SEARCH_ID = "btnConfSearch"     # 학술행사참가 행사명 돋보기 → 학술행사조회
SEARCH_ID = "btn_search"             # 학술행사조회 [검색]
REGISTER_ID = "btn_reg"              # 학술행사조회 [등록] — 등록 칸을 펼칠 뿐(저장은 등록 칸의 [저장])
CONFIRM_ID = "btn_cfrm"              # 학술행사조회 [확인]
PART_ADD_ID = "btnRowAdd"            # 학술행사참가 참여자 [행 추가]
PART_CONFIRM_ID = "btnItem"          # 참여인력선택 [확인](실측 2026-11-11 — 같은 창이면)
FOREIGN_ID = "DAF_CD2"               # 학술행사참가 '국외'
SAVE_ID = "btn_save"                 # 학술행사참가 [저장] — 학술행사조회 창의 같은 id 는 등록 칸의 [저장](REGISTER_SAVE_ID)
REGISTER_SAVE_ID = SAVE_ID           # 학술행사조회 등록 칸의 [저장] — 칸 넷을 다 채웠을 때만(담당자 2026-12-16 "내가 했던대로 만들거나")
ALLOWED_IDS = frozenset({EVIDENCE_ID, CONF_SEARCH_ID, SEARCH_ID, REGISTER_ID, CONFIRM_ID, PART_ADD_ID, PART_CONFIRM_ID, FOREIGN_ID, SAVE_ID})
FORBIDDEN_IDS = ("btn_mod", "btn_del", "btn_listInit", "btnRowDel", "INSF_SCTY_CHK_YN", "btnNation", "btnEmpNm", "appendFile", "appendFile1",
                 "delFile", "delFile1")
CONFIRM_TEXT = "확인"                # 사람 찾기 창의 [확인] 이 id 없는 링크일 때(인적정보조회 — 실측 2026-11-11)
ENTRY_FIELDS = ("CONF_SEQ_NO", "CONF_NAME", "CONF_ORG_NAME", "CONF_ST_DT", "CONF_ED_DT", "CONF_LOC")
REGISTER_FIELDS = ("CONF_NAME", "CONF_ORG_NAME", "CONF_ST_DT", "CONF_ED_DT", "CONF_LOC")
START_TIME, END_TIME = ("09시", "00분"), ("18시", "00분")
WINDOW_DAYS = 31                     # 학회 기간 앞뒤로 볼 날 — 등록된 개최기간이 조금 달라도 찾게(6개월 한도 안)
UNKNOWN_BEFORE, UNKNOWN_AFTER = 45, 120   # 학회 기간을 모를 때 사용일(결제일) 둘레 — 등록비는 대개 학회 전에 낸다
MAX_MONTHS = 5                       # 개최기간 한도(getMonthInterval > 5 이면 ERP 가 막는다)

ENTRY_PROBE_JS = """() => !!(document.querySelector('#CONF_NAME') && document.querySelector('#btnConfSearch')
  && document.querySelector('#CONF_ENT_ST_DT') && document.querySelector('#btn_save'))"""
SEARCH_PROBE_JS = """() => !!(document.querySelector('#SEARCH_NM') && document.querySelector('#btn_cfrm')
  && document.querySelector('#btn_reg') && document.querySelector('#START_DATE'))"""
# 참여자 [행 추가] 로 뜬 사람 찾기 창 — 숨은 #RTN_FUNC 가 있고 학술행사 · 회의록 · 카드청구 화면이 아닌 창(혁신법 과제가 아니면 참여인력선택 rcomm_0029_01)
PERSON_PROBE_JS = """() => !!(document.querySelector('#RTN_FUNC') && !document.querySelector('#CONF_ENT_ST_DT')
  && !document.querySelector('#btn_cfrm') && !document.querySelector('#CFRC_PLCE') && !document.querySelector('#PROC_TYP_CD'))"""
# 학회참가의 참여인력선택(rcomm_0029_01, 실측 2026-12-16) — 성명 검색 칸 · [확인] #btnItem · 고르기 방식 #CHK_GB
PART29_PROBE_JS = """() => !!(document.querySelector('#EMP_NM') && document.querySelector('#btnItem') && document.querySelector('#CHK_GB')
  && document.querySelector('#RTN_FUNC'))"""
# 참여자 표의 이름들 — 본뜸 줄(숨김)은 값이 비어 있다
PART_NAMES_JS = """() => Array.from(document.querySelectorAll('#partInfo input[name=EMP_NM], input[name=EMP_NM]'))
  .map(e => (e.value || '').trim()).filter(x => x)"""
# 검색 칸 다음의 결과 줄 수 · 글자(목록이 바뀌었는지 보려고)
SIGNATURE_JS = """() => Array.from(document.querySelectorAll('.jgrid-row')).map(r => (r.innerText || '').trim()).join('\\n')"""

FOREIGN_WORDS = ("미국", "일본", "중국", "대만", "홍콩", "싱가포르", "베트남", "태국", "말레이시아", "인도네시아", "필리핀", "인도", "호주", "캐나다",
                 "영국", "프랑스", "독일", "이탈리아", "스페인", "네덜란드", "스위스", "오스트리아", "체코", "그리스", "포르투갈", "덴마크", "스웨덴",
                 "노르웨이", "핀란드", "벨기에", "튀르키예", "터키", "아랍에미리트", "두바이", "뉴질랜드", "멕시코", "브라질", "하와이", "괌",
                 "usa", "japan", "china", "taiwan", "singapore", "vietnam", "thailand", "australia", "canada", "france", "germany", "italy",
                 "spain", "netherlands", "united kingdom", "u.k.", "hawaii")
GENERIC_WORDS = {"the", "and", "for", "of", "on", "in", "international", "conference", "symposium", "workshop", "annual", "meeting",
                 "korea", "korean", "society", "summer", "winter", "fall", "spring", "joint"}


@dataclass
class Result:
    ok: bool = False
    why: str = ""
    by_person: bool = False          # 사람이 작성한 단계가 있었다
    fallback: bool = False           # 창을 못 열어 앱이 시작도 못 함 — 부르는 쪽이 전처럼 사람에게
    review: list[str] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)


# ── 고르는 규칙(브라우저 없이) ──────────────────────────────────────────────
def _key(text) -> str:
    return re.sub(r"[^0-9a-z가-힣]", "", str(text or "").lower())


def tokens(name: str) -> list[str]:
    """학회명의 가리는 낱말 — 영문 · 숫자 섞인 낱말(AICompS · KSC2026 …)과 한글 낱말. 연도 · 흔한 말은 뺀다."""
    out = []
    for word in re.findall(r"[A-Za-z][A-Za-z0-9\-&]*|[가-힣]{2,}", name or ""):
        low = word.lower().strip("-&")
        if len(low) < 2 or low in GENERIC_WORDS or re.fullmatch(r"\d+", low):
            continue
        if low not in out:
            out.append(low)
    return out


def queries(conf: card.Conference) -> list[str]:
    """[검색] 할 말 — 학회명의 첫 가리는 낱말(검색은 이름 일부로 된다 — 담당자가 'aicompo' 로 찾음) → 연도를 뗀 이름 → 빈 칸(개최기간 안 모두)."""
    out: list[str] = []
    words = tokens(conf.name)
    latin = [w for w in re.findall(r"[A-Za-z][A-Za-z0-9\-&]{1,}", conf.name or "") if w.lower() not in GENERIC_WORDS]
    if latin:
        out.append(latin[0])
    elif words:
        out.append(words[0])
    bare = re.sub(r"\s+", " ", re.sub(r"(?<!\d)(?:19|20)\d{2}(?!\d)", " ", conf.name or "")).strip()
    if bare and bare not in out and len(_key(bare)) >= 2:
        out.append(bare[:40])
    out.append("")
    return out


def search_window(conf: card.Conference, used: dt.date | None, today: dt.date | None = None) -> tuple[dt.date, dt.date]:
    """학술행사조회의 개최기간 — 학회 기간 앞뒤 한 달, 모르면 사용일(결제일) 45일 전 ~ 120일 뒤. 5개월을 넘지 않게(ERP 6개월 한도)."""
    today = today or dt.date.today()
    if conf.start:
        start, end = conf.start - dt.timedelta(days=WINDOW_DAYS), (conf.end or conf.start) + dt.timedelta(days=WINDOW_DAYS)
    else:
        base = used or today
        start, end = base - dt.timedelta(days=UNKNOWN_BEFORE), base + dt.timedelta(days=UNKNOWN_AFTER)
    limit = dt.date(start.year + (start.month + MAX_MONTHS - 1) // 12, (start.month + MAX_MONTHS - 1) % 12 + 1, 1) - dt.timedelta(days=1)
    return start, min(end, limit)


def _dates(text: str) -> list[dt.date]:
    out = []
    for y, m, d in re.findall(r"(?<!\d)((?:19|20)\d{2})[-./]?\s*(\d{1,2})[-./]?\s*(\d{1,2})(?!\d)", str(text or "")):
        try:
            out.append(dt.date(int(y), int(m), int(d)))
        except ValueError:
            continue
    return out


def _name_cell(cells: dict) -> str:
    for key in sorted(cells):
        if re.search(r"CONF_?NA?ME?|CONF_NM|EVENT_NM", key) and "ORG" not in key:
            return str(cells[key])
    return ""


def match_events(rows: list[dict], conf: card.Conference) -> tuple[int | None, str]:
    """학술행사조회 결과(ROWS_JS 의 줄 — text · cells)에서 이 학회의 줄 — (줄, 근거). 확실하지 않으면 (None, 까닭).
    이름: 행사명 칸(없으면 줄 글자)이 학회명을 품거나 학회명이 그 칸을 품음(띄어쓰기 · 대소문자 · 부호 무시), 아니면 학회명의 가리는 낱말이 모두 들어 있음.
    기간: 줄에 날짜가 있고 학회 기간을 알면 겹쳐야 한다(앞뒤 하루 봐줌) — 지난해 같은 이름의 학회를 고르지 않게."""
    want = _key(conf.name)
    words = tokens(conf.name)
    if len(want) < 2:
        return None, "학회명을 몰라 고르지 않음"
    hits: list[tuple[int, bool]] = []
    for i, row in enumerate(rows):
        cells = row.get("cells") or {}
        name = _name_cell(cells)
        text = " ".join([str(row.get("text", ""))] + [str(v) for v in cells.values()])
        got = _key(name or text)
        exact = bool(name) and _key(name) == want
        named = exact or (len(got) >= 2 and (want in got or (name and len(_key(name)) >= 3 and _key(name) in want)))
        if not named and words:
            low = _key(text)
            named = all(_key(w) in low for w in words)
        if not named:
            continue
        days = _dates(" ".join(str(v) for v in cells.values()) or text)
        if conf.start and days:
            lo, hi = min(days), max(days)
            end = conf.end or conf.start
            if hi < conf.start - dt.timedelta(days=1) or lo > end + dt.timedelta(days=1):
                continue
        hits.append((i, exact))
    if not hits:
        return None, "학회명 · 개최기간이 맞는 행사가 없음"
    exact = [i for i, e in hits if e]
    if len(hits) == 1:
        return hits[0][0], "학회명 · 개최기간으로"
    if len(exact) == 1:
        return exact[0], f"이름이 같은 행사 하나(비슷한 행사 {len(hits)}줄 중)"
    return None, f"학회명 · 개최기간이 맞는 행사가 {len(hits)}줄 — 사람이 고름"


def foreign(place: str) -> bool:
    low = str(place or "").lower()
    return any(w in low for w in FOREIGN_WORDS)


def register_values(conf: card.Conference, shop: str = "") -> tuple[dict, list[str], list[str]]:
    """학회 등록 칸에 넣을 값 — (id → 값, 비어 있는 칸 이름, 신청 전 확인할 말). 주관단체명은 공문 · 참가확인서의 '주관 · 주최' 칸, 없으면 결제 건의
    가맹점이 학회 · 협회 이름이면 그것(등록비는 대개 그 학회에 낸다 — 실측 화면의 영수증증빙 가맹점)."""
    values: dict[str, str] = {}
    review: list[str] = []
    if conf.name:
        values["CONF_NAME"] = conf.name
    org = conf.org
    if not org and shop and card.SOCIETY_RE.search(shop):
        org = shop.strip()
        review.append(f"학회 등록의 주관단체명은 결제 가맹점('{org}')으로 넣었습니다 — 다르면 고치세요")
    if org:
        values["CONF_ORG_NAME"] = org
    if conf.start:
        values["CONF_ST_DT"] = f"{conf.start:%Y-%m-%d}"
        values["CONF_ED_DT"] = f"{(conf.end or conf.start):%Y-%m-%d}"
    if conf.place:
        values["CONF_LOC"] = conf.place
    labels = {"CONF_NAME": "학술행사명", "CONF_ORG_NAME": "주관단체명", "CONF_ST_DT": "개최기간", "CONF_LOC": "개최지"}
    missing = [label for key, label in labels.items() if key not in values]
    return values, missing, review


# ── 창 다루기 ──────────────────────────────────────────────────────────────
@contextmanager
def _listen(where, messages: list[str], log: Callable[[str], None], what: str):
    """앱이 창을 다루는 동안의 ERP 알림 · 확인 창 — 글을 모으고 [확인]. 사람을 기다리기 전에는 떼어(with 밖) 사람에게 창이 보이게 한다."""
    def on_dialog(dialog) -> None:
        text = dialog.message.strip()
        messages.append(text)
        log(f"ERP 알림({what}): {text[:200]}")
        try:
            dialog.accept()
        except Exception:  # noqa: BLE001
            pass
    try:
        where.on("dialog", on_dialog)
    except Exception:  # noqa: BLE001 — 닫힌 창
        yield
        return
    try:
        yield
    finally:
        try:
            where.remove_listener("dialog", on_dialog)
        except Exception:  # noqa: BLE001
            pass


def _click(where, element_id: str) -> dict:
    assert element_id in ALLOWED_IDS
    try:
        return where.evaluate(CLICK_ID_JS, element_id)
    except Exception as error:  # noqa: BLE001
        return {"ok": False, "why": str(error).splitlines()[0][:80] if str(error) else "오류"}


def _set(where, kind: str, element_id: str, value: str) -> bool:
    try:
        done = where.evaluate(SET_SELECT_JS if kind == "select" else SET_TEXT_JS, [element_id, value])
    except Exception:  # noqa: BLE001
        return False
    return bool(done.get("ok"))


def _values(where, ids) -> dict:
    try:
        state = read_state(where, list(ids))
    except Exception:  # noqa: BLE001 — 닫힌 창
        return {k: "" for k in ids}
    return {k: str((state.get(k) or {}).get("value", "") if isinstance(state.get(k), dict) else "").strip() for k in ids}


def _names(where) -> list[str]:
    try:
        return list(where.evaluate(PART_NAMES_JS) or [])
    except Exception:  # noqa: BLE001
        return []


def _signature(where) -> str:
    try:
        return str(where.evaluate(SIGNATURE_JS))
    except Exception:  # noqa: BLE001
        return "?"


def _ask_until(check: Callable[[], tuple[bool, str]], ask: Ask, message_for: Callable[[str], str], wait) -> tuple[bool, str]:
    ok, why = check()
    asks = 0
    while not ok and asks < MAX_ASKS:
        asks += 1
        if not ask(message_for(why)):
            return False, why + " — 멈춤"
        wait(0.5)
        ok, why = check()
    return ok, why


def _close_leftovers(page, log: Callable[[str], None]) -> None:
    """앞에서 열린 채 남은 학술행사 창들 — 다른 결제 건의 학회 · 참여자가 들어 있을 수 있어 닫고 새로 연다(창 닫기 — ERP 단추가 아니다)."""
    for probe, what in ((SEARCH_PROBE_JS, "학술행사조회 창"), (ENTRY_PROBE_JS, "학술행사참가 창")):
        popup = find_popup(page.context, probe)
        if popup is not None:
            close_stale(popup, log, what)


def _search(popup, query: str, log: Callable[[str], None], wait) -> tuple[list[dict], dict]:
    """[검색] — (줄들 {'key', 'text', 'cells'}, 줄 열쇠 → 스크롤 위치). 결과가 길면 가상 스크롤을 끝까지 내려 모두 읽는다."""
    before = _signature(popup)
    _set(popup, "text", "SEARCH_NM", query)
    clicked = _click(popup, SEARCH_ID)
    if not clicked.get("ok"):
        log("  학술행사조회 [검색] 을 누르지 못함: " + str(clicked.get("why", "")))
        return [], {}
    wait_until(lambda: _signature(popup) not in (before, "?"), wait, tries=12, step=0.5)
    wait(0.3)
    try:
        rows, tops = attendees._scan_all(popup, wait)
        shown, _where = attendees.listing(popup)
    except Exception:  # noqa: BLE001 — 그리는 중
        return [], {}
    texts = {attendees._row_key(r): str(r.get("text", "")) for r in shown}
    cols = sorted({k for r in rows for k in (r.get("cells") or {})})
    log(f"  학술행사조회 [검색] '{query or '(빈 칸)'}' → {len(rows)}줄" + (f" · 열 {', '.join(cols[:10])}" if cols else ""))
    out = [{"key": r["key"], "cells": r.get("cells") or {},
            "text": texts.get(r["key"]) or " ".join(str(v) for v in (r.get("cells") or {}).values())} for r in rows]
    return out, tops


def _pick_and_confirm(popup, rows: list[dict], tops: dict, index: int, wait) -> tuple[bool, str]:
    ok, note = attendees._check(popup, rows[index]["key"], tops, wait, mouse=True)
    if not ok:
        return False, "줄을 체크하지 못함: " + note
    clicked = _click(popup, CONFIRM_ID)
    if not clicked.get("ok"):
        return False, "[확인] 을 누르지 못함: " + str(clicked.get("why", ""))
    if not wait_closed(popup, wait, seconds=10):
        return False, "[확인] 을 눌렀지만 학술행사조회 창이 닫히지 않음"
    return True, ""


def _chosen(entry) -> bool:
    s = _values(entry, ("CONF_SEQ_NO", "CONF_NAME"))
    return bool(s["CONF_SEQ_NO"] or s["CONF_NAME"])


def _choose(entry, item: card.CardItem, conf: card.Conference, shop: str, result: Result, log, ask: Ask, wait,
            messages: list[str]) -> tuple[bool, str]:
    """학회를 찾아 고른다 — 있으면 앱이, 없으면 등록 칸을 채워 [저장](칸을 다 채웠을 때 — 아니면 사람이) 한 뒤 다시 찾는다."""
    popup, why = open_popup(entry, entry, CONF_SEARCH_ID, SEARCH_PROBE_JS, log)   # 학술행사조회는 학술행사참가 창이 연다
    if popup is None or not wait_until(lambda: popup.evaluate(SEARCH_PROBE_JS) is True, wait, tries=40):
        return _ask_until(lambda: (_chosen(entry), "학회를 고르지 않음"), ask,
                          lambda w: f"{item.name}: 학술행사조회 창을 열지 못했습니다({why or '창 모양이 다름'}). 학술행사참가 창의 행사명 돋보기로 "
                                    f"'{conf.name}' 을(를) 찾아 고른 뒤 [계속].", wait)
    start, end = search_window(conf, item.used)

    def find() -> tuple[bool, str]:
        with _listen(popup, messages, log, "학술행사조회 창"):
            _set(popup, "text", "START_DATE", f"{start:%Y-%m-%d}")
            _set(popup, "text", "END_DATE", f"{end:%Y-%m-%d}")
            note = ""
            for query in queries(conf):
                rows, tops = _search(popup, query, log, wait)
                index, note = match_events(rows, conf)
                if index is not None:
                    ok, why2 = _pick_and_confirm(popup, rows, tops, index, wait)
                    if ok:
                        result.lines.append(f"학회: 학술행사조회에서 골랐습니다({note})")
                        return True, note
                    return False, why2
            return False, note

    ok, note = find()
    if ok:
        return True, note
    if popup.is_closed():
        return _chosen(entry), "학술행사조회 창이 닫힘"
    values, missing, review = register_values(conf, shop)
    with _listen(popup, messages, log, "학술행사조회 창"):
        opened = _click(popup, REGISTER_ID)
        filled = []
        if opened.get("ok"):
            wait(0.4)
            filled = [k for k, v in values.items() if _set(popup, "text", k, v)]
    log(f"  학술행사조회에 맞는 행사가 없어 [등록] 칸을 채움 — {len(filled)}칸" + (f" · 빈 칸 {', '.join(missing)}" if missing else ""))
    result.review.extend(review)
    shown = " · ".join(f"{label} '{values[k]}'" for k, label in (("CONF_NAME", "학술행사명"), ("CONF_ORG_NAME", "주관단체명"),
                                                                ("CONF_LOC", "개최지")) if k in values)
    period = f"개최기간 {values['CONF_ST_DT']} ~ {values['CONF_ED_DT']}" if "CONF_ST_DT" in values else ""
    what = " · ".join(x for x in (shown, period) if x)
    if opened.get("ok") and not missing and len(filled) == len(values):
        # 담당자가 한 대로 — 칸을 채우고 등록 칸의 [저장](담당자 2026-12-16 "내가 했던대로 만들거나 검색해서 선택하면 됩니다").
        # 부실학회여부확인완료는 담당자도 체크하지 않았다(실측 — 저장된 줄의 부실학회확인 N). 앱도 체크하지 않고 신청 전 확인에 남긴다
        heard = len(messages)
        with _listen(popup, messages, log, "학술행사조회 창"):
            saved = _click(popup, REGISTER_SAVE_ID)
            if saved.get("ok"):
                log("  학술행사조회 등록 칸의 [저장] 누름 — 앱이 학회를 등록합니다")
                # '저장하시겠습니까?' 뒤의 알림 — '저장되었습니다.' 이거나 ERP 의 검사 알림(필수값 · 부실학회 …)이 오면 더 기다리지 않는다
                wait_until(lambda: any("저장하시겠" not in m for m in messages[heard:]) or popup.is_closed(), wait, tries=20, step=0.5)
                wait(0.6)
        said = " / ".join(messages[heard:][-3:])
        if saved.get("ok") and any("저장되었" in m or "저장 되었" in m for m in messages[heard:]):
            result.lines.append(f"학회: 학술행사조회에 없어 앱이 등록했습니다({what})")
            result.review.append(f"학술행사 '{conf.name}'({what})을(를) 앱이 학술행사조회에 새로 등록했습니다 — '부실학회여부확인완료' 는 체크하지 "
                                 "않았습니다(담당자가 등록할 때처럼). 학회 정보 · 부실학회 여부를 확인하세요")
            if not popup.is_closed():
                ok, note = find()
                if ok:
                    return True, note
            return _ask_until(lambda: (_chosen(entry), "학회를 고르지 않음"), ask,
                              lambda w: f"{item.name}: 앱이 학회를 등록했지만({what}) 목록에서 찾지 못했습니다({note}). 학술행사조회 창에서 그 학회를 체크하고 "
                                        "[확인] 을 누른 뒤 [계속].", wait)
        log("  학회 등록이 끝나지 않음 — " + (said or ("ERP 알림 없음" if saved.get("ok") else "[저장] 을 누르지 못함: " + str(saved.get("why", "")))))
        result.by_person = True
        asked = ask(f"{item.name}: 학술행사조회에 이 학회가 없어 앱이 [등록] 칸을 채우고({what}) [저장] 했지만 등록되지 않았습니다"
                    f"(ERP: {said or '알림 없음'}). 등록 칸을 확인해 고치고 [저장] 한 다음 [계속] — 앱이 등록된 학회를 찾아 고릅니다. "
                    "이미 다른 이름으로 등록돼 있으면 그 줄을 체크하고 [확인] 을 눌러도 됩니다.")
    else:
        result.by_person = True
        gap = f" 비어 있는 칸({', '.join(missing)})을 공문 · 참가확인서를 보고 넣고," if missing else " 칸을 확인하고,"
        asked = ask(f"{item.name}: 학술행사조회에 이 학회가 없어 앱이 [등록] 칸을 채웠습니다({what or '채운 칸 없음'}).{gap} "
                    "그 칸의 [저장] 을 누른 다음 [계속] — 앱이 등록된 학회를 찾아 고릅니다. "
                    "이미 다른 이름으로 등록돼 있으면 그 줄을 체크하고 [확인] 을 눌러도 됩니다.")
    if not asked:
        return False, "학회 등록을 기다리다 멈춤"
    if _chosen(entry):                                  # 사람이 직접 골라 [확인] 했다
        return True, "사람이 고름"
    if not popup.is_closed():
        ok, note = find()
        if ok:
            return True, note
    return _ask_until(lambda: (_chosen(entry), "학회를 고르지 않음"), ask,
                      lambda w: f"{item.name}: 등록한 학회를 앱이 찾지 못했습니다({note}). 학술행사조회 창에서 그 학회를 체크하고 [확인] 을 누른 뒤 [계속].",
                      wait)


def _period(entry, conf: card.Conference) -> tuple[dt.date | None, dt.date | None]:
    s = _values(entry, ("CONF_ST_DT", "CONF_ED_DT"))
    start, end = (_dates(s["CONF_ST_DT"]) or [None])[0], (_dates(s["CONF_ED_DT"]) or [None])[0]
    return (start or conf.start), (end or conf.end or start or conf.start)


def _participation(entry, conf: card.Conference, result: Result, log) -> None:
    start, end = _period(entry, conf)
    if not start:
        result.review.append("학회 기간을 몰라 참여기간을 넣지 못함 — 학술행사참가의 참여기간을 고치세요")
        return
    ok = all((_set(entry, "text", "CONF_ENT_ST_DT", f"{start:%Y-%m-%d}"), _set(entry, "text", "CONF_ENT_ED_DT", f"{end:%Y-%m-%d}"),
              _set(entry, "select", "CONF_ENT_ST_HOUR", START_TIME[0]), _set(entry, "select", "CONF_ENT_ST_MIN", START_TIME[1]),
              _set(entry, "select", "CONF_ENT_ED_HOUR", END_TIME[0]), _set(entry, "select", "CONF_ENT_ED_MIN", END_TIME[1])))
    log(f"  참여기간 {start:%Y-%m-%d} 09:00 ~ {end:%Y-%m-%d} 18:00" + ("" if ok else " — 일부 칸을 넣지 못함"))
    result.review.append(f"학회 참여기간을 학회 개최기간 {start:%m-%d} ~ {end:%m-%d} · 09:00 ~ 18:00 으로 넣었습니다 — 실제로 참여한 날 · 시각이 다르면 고치세요")
    if not ok:
        result.review.append("참여기간 칸 일부를 넣지 못함 — 학술행사참가 창에서 확인하세요")


def _person_rows(popup, wait) -> tuple[str, list[dict]]:
    """뜬 사람 찾기 창의 종류와 줄 — 'part'(참여인력선택 — 회의록등록의 rcomm_0071_02 · 학회참가의 rcomm_0029_01, 실측) ·
    'multi'(인적정보조회, 실측) · 'list'(사번 · 성명 열이 있는 목록) · ''(모름)."""
    kind = ""

    def ready() -> bool:
        nonlocal kind
        if popup.evaluate(attendees.PART_PROBE_JS) is True or popup.evaluate(PART29_PROBE_JS) is True:
            kind = "part"
        elif popup.evaluate(attendees.MULTI_PROBE_JS) is True:
            kind = "multi"
        else:
            rows, _ = attendees.listing(popup)
            if any(attendees.COL_NAME in (r.get("cells") or {}) for r in rows):
                kind = "list"
        return bool(kind)

    wait_until(ready, wait, tries=30, step=0.3)
    if kind in ("part", "list"):
        rows, _ = attendees._scan_all(popup, wait)
        return kind, rows
    return kind, []


def _add_people(entry, people: list[part_mod.Member], log, wait, result: Result) -> tuple[list[str], dict[str, str]]:
    """참여자 [행 추가] 창에서 사람마다 하나로 확실한 줄을 체크하고 [확인] — (넣은 이름, 못 넣은 이름 → 까닭). 창 모양을 모르면 열어 둔 채 사람에게."""
    added: list[str] = []
    left: dict[str, str] = {}
    popup, why = open_popup(entry, entry, PART_ADD_ID, PERSON_PROBE_JS, log)
    if popup is None:
        return added, {p.name: "참여자 [행 추가] 창을 열지 못함: " + why for p in people}
    kind, rows = _person_rows(popup, wait)
    try:
        path = str(popup.url).split("?", 1)[0].rsplit("/", 1)[-1]
    except Exception:  # noqa: BLE001
        path = "?"
    cols = sorted({k for r in rows for k in (r.get("cells") or {})})
    log(f"  참여자 [행 추가] → {path} · {({'part': '참여인력선택', 'multi': '인적정보조회', 'list': '사람 목록'}).get(kind, '모르는 창')} · {len(rows)}줄"
        + (f" · 열 {', '.join(cols[:12])}" if cols else ""))
    if kind not in ("part", "list"):
        # 모르는 창(혁신법 과제의 popPartHmInfo · 인적정보조회 …) — 열어 둔 채 사람에게(그동안 화면 구조가 저절로 남는다)
        return added, {p.name: "참여자 [행 추가] 창의 모양을 앱이 아직 모름" for p in people}
    cells = [r["cells"] for r in rows]
    checked: list[str] = []
    for person in people:
        attendee = part_mod.Attendee(name=person.name, kind="part", emp_no=person.emp_no, no_from=part_mod.ROSTER if person.emp_no else "")
        index, note = attendees.choose_part_by_no(cells, attendee) if person.emp_no else (None, "")
        if index is None:
            index, note = attendees.choose_part(cells, attendee)
        if index is None:
            left[person.name] = note
            continue
        ok, why2 = attendees._check(popup, rows[index]["key"], {}, wait)
        if not ok:
            ok, why2 = attendees._check(popup, rows[index]["key"], {}, wait, mouse=True)
        if ok:
            checked.append(str(cells[index].get(attendees.COL_NAME, person.name)).strip())
        else:
            left[person.name] = "줄을 체크하지 못함: " + why2
    if not checked:
        attendees._close(popup)
        return added, left
    try:
        has_item = bool(popup.evaluate("() => !!document.querySelector('#btnItem')"))
    except Exception:  # noqa: BLE001
        has_item = False
    clicked = _click(popup, PART_CONFIRM_ID) if has_item else popup.evaluate(CLICK_TEXT_JS, CONFIRM_TEXT)
    if not clicked.get("ok") or not wait_closed(popup, wait, seconds=10):
        attendees._close(popup)
        return added, {**left, **{n: "참여자 [확인] 뒤 창이 닫히지 않음" for n in checked}}
    want = {re.sub(r"\s+", "", n) for n in checked}
    wait_until(lambda: want <= {re.sub(r"\s+", "", n) for n in _names(entry)}, wait, tries=12)
    now = {re.sub(r"\s+", "", n) for n in _names(entry)}
    for name in checked:
        (added.append(name) if re.sub(r"\s+", "", name) in now else left.__setitem__(name, "[확인] 뒤 참여자 표에 이름이 보이지 않음"))
    return added, left


def fill(page, frame, item: card.CardItem, people: list[part_mod.Member], log: Callable[[str], None], ask: Ask, wait,
         messages: list[str], shop: str = "") -> Result:
    """(97) 학회참가 증빙을 작성한다 — 학회 고르기(없으면 앱이 등록 칸을 채워 [저장]) → 참여기간 → 참여자(참여인력만) → [저장]."""
    result = Result()
    conf = item.conference or card.Conference()
    _close_leftovers(page, log)
    entry, why = open_popup(page, frame, EVIDENCE_ID, ENTRY_PROBE_JS, log)
    if entry is None or not wait_until(lambda: entry.evaluate(ENTRY_PROBE_JS) is True, wait, tries=40):
        result.fallback = True
        result.why = "학술행사참가 창을 열지 못함: " + (why or "창 모양이 다름")
        return result
    log("학술행사참가 창을 열었습니다 — 학회를 찾습니다")
    ok, note = _choose(entry, item, conf, shop, result, log, ask, wait, messages)
    if not ok:
        result.why = "학회: " + note
        return result
    chosen = _values(entry, ENTRY_FIELDS)
    log(f"  학회 고름 — 개최기간 {chosen['CONF_ST_DT'] or '?'} ~ {chosen['CONF_ED_DT'] or '?'}")
    same = match_events([{"text": chosen["CONF_NAME"], "cells": {}}], card.Conference(name=conf.name))[0] == 0
    if conf.name and chosen["CONF_NAME"] and not same:
        result.review.append(f"고른 학회 '{chosen['CONF_NAME']}' 가 폴더의 학회명 '{conf.name}' 과 다르게 보입니다 — 맞는 학회인지 확인하세요")
    with _listen(entry, messages, log, "학술행사참가 창"):
        _participation(entry, conf, result, log)
        if foreign(conf.place):
            done = _click(entry, FOREIGN_ID)
            result.review.append("학회 장소가 국외로 보여 '국외' 를 골랐습니다 — 확인하세요" if done.get("ok") else "국외 학회로 보이는데 '국외' 를 고르지 못함 — 확인하세요")
        present = {re.sub(r"\s+", "", n) for n in _names(entry)}
        pending = [p for p in people if re.sub(r"\s+", "", p.name) not in present]
        added, left = _add_people(entry, pending, log, wait, result) if pending else ([], {})
    if added:
        result.lines.append("학회 참여자(참여인력) 자동 선택: " + ", ".join(added))
        log(f"  ✓ 참여자 {len(added)}명 넣음")
    if left:
        result.by_person = True
        why_left = " · ".join(f"{n} — {w}" for n, w in left.items())
        log(f"  참여자 {len(left)}명은 앱이 넣지 못함")
        if not ask(f"{item.name}: 학회 참여자 가운데 앱이 넣지 못한 사람이 있습니다({why_left}). 참여인력이면 학술행사참가 창의 [행 추가] 로 넣고 "
                   "[계속](넣지 않을 사람이면 그대로 [계속]). 참여자는 참여인력만 넣습니다."):
            result.why = "학회 참여자를 기다리다 멈춤"
            return result
        result.review.append("학회 참여자 가운데 앱이 넣지 못한 사람: " + why_left)
    ok, why = _ask_until(lambda: (bool(_names(entry)) or entry.is_closed(), "참여자가 없음"), ask,
                         lambda w: f"{item.name}: 학회 {w} — 학술행사참가 창의 [행 추가] 로 참여한 참여인력을 넣고 [계속]"
                                   + ("" if people else "(결제 건 폴더에서 참여인력 이름을 찾지 못함)") + ".", wait)
    if not ok:
        result.why = "학회 참여자: " + why
        return result
    if entry.is_closed():                                   # 사람이 저장까지 했다
        result.by_person = True
        result.ok = True
        return result
    heard = len(messages)
    with _listen(entry, messages, log, "학술행사참가 창"):
        clicked = _click(entry, SAVE_ID)
        if clicked.get("ok"):
            log("학술행사참가 [저장] 누름")
            wait_until(lambda: entry.is_closed(), wait, tries=40, step=0.5)
    if not entry.is_closed():
        shown = " / ".join(messages[heard:][-3:]) or ("알림 없음" if clicked.get("ok") else "[저장] 을 누르지 못함")
        result.by_person = True
        ok, why = _ask_until(lambda: (entry.is_closed(), "학술행사참가 창이 아직 열려 있음"), ask,
                             lambda w: f"{item.name}: 학술행사참가 창이 닫히지 않았습니다(ERP: {shown}). 창에서 고치고 [저장] 한 뒤 [계속].", wait)
        if not ok:
            result.why = "학술행사참가 저장: " + why
            return result
    result.ok = True
    return result
