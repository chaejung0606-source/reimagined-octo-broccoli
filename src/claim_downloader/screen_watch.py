"""미실측 화면을 앱이 저절로 남기기 — 사람이 그 창을 한 번 작성하는 동안 창마다 · 바뀔 때마다 화면 구조를 읽어 둔다(읽기만, diagnose.py).

담당자 2026-12-14: "(97) 학회참가 … 증빙에서 등록을 클릭해서 등록된 행사(학회)가 있는지 검색 … 없으면 등록 … 참여자정보를 넣으면 됩니다" →
"화면저장코드가 없으면은 브라우저 로그인해줄테니깐 알아서 탐색해주세요". Claude 는 클라우드에서 ERP 에 닿지 못하고 담당자 브라우저를 움직일 수도 없다.
그래서 앱이 탐색한다: 카드청구가 미실측 증빙 창((97) 학회참가 · (85) 소모성물품 · 그 밖의 번호)을 노란 띠로 사람에게 넘기는 동안,
브라우저 스레드가 1초마다 ERP 팝업 창들의 모양(주소 · 보이는 칸 수 · 목록 줄 수 · 제목)을 보고, 새 모양이 1초 그대로면 그 창들의 화면 구조를
`_화면구조_자동.txt` 와 늘 쓰던 모음(`_화면구조_모음.txt`)에 남긴다. [계속] 뒤에는 카드청구 작성 화면 프레임도 한 번(붙은 증빙 모양).
[로그 보내기] 가 남은 것을 가린 기록 뒤에 붙여 보내고 비운다(log_send) — 담당자는 화면 구조 저장 업무에 가지 않아도 된다.

이 모듈은 파일 · 차례만 다룬다(Qt · Playwright 없음). 읽는 것은 session.screen_watch_tick.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from . import settings

AUTO_NAME = "_화면구조_자동.txt"
MAX_CAPTURES = 15               # 한 번 넘기는 동안 — 검색 · 결과 · 등록 창 · 참여자 칸이면 넉넉하다
FILE_LIMIT = 1_500_000          # 보내지 않고 쌓이면 여기서 멈춘다(로그 보내기 조각이 끝없이 늘지 않게)
HEAD = "── 앱이 저절로 남긴 화면 구조(미실측 창 — 읽기만 함) ──"

# 프레임 모양 — 주소 · 제목 · 보이는 입력칸 · 단추 · 목록 줄 수. 값은 보지 않는다(같은 창에 글자를 치는 것만으로 다시 남기지 않게)
SIGNATURE_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  const count = sel => Array.from(document.querySelectorAll(sel)).filter(vis).length;
  const heads = Array.from(document.querySelectorAll('h1,h2,h3,.title,.pop_tit,th')).filter(vis).slice(0, 12)
    .map(e => (e.innerText || e.textContent || '').replace(/\\s+/g, '').slice(0, 12)).join(',');
  return [location.pathname, document.title, count('input,select,textarea'), count('button,a,input[type=button]'),
          count('.jgrid-row'), count('tr'), heads].join('|') || '-';
}"""


@dataclass
class Watch:
    label: str
    started: float = field(default_factory=time.time)
    captured: set = field(default_factory=set)
    last: object = None
    count: int = 0
    note_full: bool = False

    def ready(self, signature) -> bool:
        """새 모양이 한 번 더 그대로 보였나(불러오는 중에 남기지 않게) — 그렇다면 남길 차례."""
        steady = signature == self.last
        self.last = signature
        return bool(signature) and steady and signature not in self.captured and self.count < MAX_CAPTURES

    def done(self, signature) -> None:
        self.captured.add(signature)
        self.count += 1


def auto_path():
    return settings.data_dir() / AUTO_NAME


def save(report: str) -> bool:
    """남긴 화면 하나를 덧붙인다. 보내지 않은 것이 너무 쌓였으면 남기지 않는다(False)."""
    path = auto_path()
    try:
        size = path.stat().st_size if path.exists() else 0
    except OSError:
        size = 0
    if size > FILE_LIMIT:
        return False
    with open(path, "a", encoding="utf-8") as f:
        f.write(report.rstrip("\n") + "\n\n")
    return True


def pending_text() -> str:
    try:
        return auto_path().read_text(encoding="utf-8")
    except OSError:
        return ""


def count() -> int:
    return pending_text().count("COSS 업무데스크 화면 구조")


def clear() -> None:
    """보낸 뒤 비운다 — 모음(_화면구조_모음.txt)에는 그대로 남아 있다."""
    try:
        auto_path().unlink()
    except OSError:
        pass
