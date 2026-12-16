"""이 건은 넘기고 다음 건부터 — 담당자 2026-12-16 "일반청구 기능에서 여러건의 청구를 입력하다 그냥 다음 건 먼저 입력할 수 있게 넘기는 기능 추가해주세요".

노란 띠의 [이 건 넘기기] 는 묻는 글에 SKIP_CHOICE 가 들어 있을 때만 보인다(offer · offering). 누르면 브라우저 스레드의 ask 가 SkipItem 을 일으키고,
건마다 도는 고리(카드청구 결제 건 — card_erp._run · 명단 청구 사람 — scholarship.run)가 받아 그 건을 '넘김' 으로 두고 다음 건으로 간다.
넘긴 건은 ERP 에 아무것도 저장하지 않았고 기록하지 않는다 — 다시 누르면 남은 건과 함께 넣는다.

작성 화면에 그 건의 첨부 · 증빙이 이미 들어갔으면 넘기지 않는다(넘기면 다음 건의 [저장] 에 함께 저장된다): 그때는 띠에 단추를 보이지 않고(safe),
띠가 떠 있는 동안 사람이 넣은 뒤 누른 것이면 그 고리가 넘기지 않고 멈춘다. 이 모듈은 Qt · 브라우저를 들여오지 않는다."""
from __future__ import annotations

from collections.abc import Callable

SKIP_CHOICE = "[이 건 넘기기]"
SKIP_NOTE = f" 이 건은 나중에 넣으려면 {SKIP_CHOICE} — 다음 건부터 넣고, 다시 누르면 넘긴 건을 넣습니다."
SKIPPED_NOTE = "넘김 — 다음 건부터 넣었습니다. 다시 누르면 이 건을 넣습니다"


class SkipItem(BaseException):
    """[이 건 넘기기] — BaseException 이다: 건마다의 단계에는 창이 닫힘 · 그리는 중을 넘기려는 `except Exception` 이 많아 그 안에서 삼켜지면
    넘기지 못하고 다음 단계로 간다. 받는 곳은 건마다 도는 고리뿐(그 밖에서 생기지 않게 SKIP_CHOICE 가 든 물음에서만 일으킨다 — ui/worker)."""


def offer(message: str) -> str:
    return message if SKIP_CHOICE in message else message + SKIP_NOTE


def offering(ask: Callable[[str], bool], safe: Callable[[], bool]) -> Callable[[str], bool]:
    """ask 를 감싼다 — 물을 때 safe() 가 참이면(그 건의 첨부 · 증빙이 작성 화면에 아직 없음) 띠에 [이 건 넘기기] 를 보인다."""
    def wrapped(message: str) -> bool:
        try:
            ok = bool(safe())
        except Exception:  # noqa: BLE001 — 화면을 못 읽으면 넘기지 않는다
            ok = False
        return ask(offer(message) if ok else message)
    return wrapped
