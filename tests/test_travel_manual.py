"""출장증빙 직접 만들기(서식만) — 담당자 2026-12-18 "출장증빙 만드는거 그냥 서식만 사용하고 싶고 증빙이랑 금액 글자는 내 맘대로 입력하고 싶은데
수동으로 출장증빙을 만들수 있는 루트도". 짜임 · 저장은 travel/manual.py, 화면은 ui/travel_manual.py(출장증빙 화면 머리의 [직접 만들기 (서식만)])."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from claim_downloader.travel import manual, model
from claim_downloader.travel.model import Evidence, Trip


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


# ── 짜임 ────────────────────────────────────────────────────────────────
def test_forms_make_sheets_with_the_format_only():
    for f in manual.FORMS:
        sheet = manual.new_sheet(f.key)
        assert sheet.head[0] == f.title and len(sheet.head) == 1 + len(f.head_hints)
        assert len(sheet.groups) == 1 and len(sheet.groups[0].bar) == len(f.bar_hints)
    # 예시(안내 글)는 칸에 넣지 않는다 — 쪽에는 사람이 적은 글자만 찍힌다
    pages = manual.to_pages(manual.Draft(sheets=[manual.new_sheet(manual.PUBLIC)]))
    assert pages[0].head == ["* 교통비 증빙 (대중교통)"] and pages[0].blocks[0].title == []
    assert not any("예:" in c for p in pages for c in p.head + [t for b in p.blocks for t in b.title])


def test_to_pages_takes_the_text_as_typed():
    draft = manual.Draft(sheets=[manual.Sheet(manual.BLANK, ["* 교통비 증빙", "", "실비 합계 12,345원 "], ["  ", "상한 넘어 상한금액"],
                                              [manual.Group(["", "", "일자 합계 3원"], [manual.Item("/x/a.png", " 열차 · 가 → 나 ", 1, 2)]),
                                               manual.Group(["  "], [])]),
                                 manual.Sheet(manual.OTHER, ["* 기타 증빙"], [], [])])
    first, second = manual.to_pages(draft)
    # 빈 칩은 그리지 않는다(제목 칸은 비어도 자리를 지킨다) · 메모의 빈 줄은 뺀다 · 앱이 셈하거나 고치지 않는다
    assert first.head == ["* 교통비 증빙", "실비 합계 12,345원"] and first.notes == ["상한 넘어 상한금액"]
    assert first.blocks[0].title == ["", "일자 합계 3원"] and first.blocks[0].captions == ["열차 · 가 → 나"]
    assert first.blocks[0].parts == [1] and first.blocks[0].pieces == [2]
    assert first.blocks[1].title == [] and first.blocks[1].images == []
    # 누를 자리 — 쪽 · 묶음 · 증빙
    assert first.head_ref == ("manual", 0) and first.blocks[0].title_ref == ("manual", 0, 0)
    assert first.blocks[0].refs == [("manual", 0, 0, 0)]
    # 묶음이 없는 쪽도 머리 줄만이라도 그린다(빈 묶음 하나)
    assert len(second.blocks) == 1 and second.blocks[0].images == []


def test_from_pages_brings_the_auto_pages_as_text(tmp_path):
    a, b = tmp_path / "a.png", tmp_path / "b.png"
    trip = Trip("홍길동", date(2026, 11, 10), date(2026, 11, 11), destination="삼척",
                stay=[Evidence(a, date(2026, 11, 10)), Evidence(b, date(2026, 11, 11))],
                public=[Evidence(a, date(2026, 11, 10), 8000, "열차", origin="춘천", goal="서울", part=0, pieces=2)])
    pages = model.pages(trip)
    sheets = manual.from_pages(pages)
    assert [s.form for s in sheets] == [manual.STAY, manual.PUBLIC]
    back = manual.to_pages(manual.Draft(sheets=sheets))
    assert [p.head for p in back] == [[p.head[0], *[c for c in p.head[1:] if c]] for p in pages]
    assert back[1].blocks[0].captions == ["열차 · 춘천 → 서울 · 8,000원"] and back[1].blocks[0].parts == [0]
    assert back[0].blocks[0].images == [a, b]


def test_draft_is_kept_and_a_broken_file_is_set_aside(isolated_home):
    draft = manual.Draft("홍길동", date(2026, 11, 12), date(2026, 11, 13), "/폴더",
                         [manual.Sheet(manual.TOLL, ["* 교통비 증빙 (자차-하이패스)", "8,200원"], ["메모"],
                                       [manual.Group(["2026년 11월 12일", "하이패스 8,200원"], [manual.Item("/폴더/a.png", "칸", 0, 2)])])])
    manual.save(draft)
    assert manual.load() == draft
    manual.draft_path().write_text("{깨짐", encoding="utf-8")
    assert manual.load() == manual.Draft()
    assert manual.draft_path().with_name(manual.DRAFT_NAME + ".읽지못함").read_text(encoding="utf-8") == "{깨짐"
    # 모르는 모양의 줄은 버리고 읽는다
    manual.draft_path().write_text(json.dumps({"name": "가", "sheets": [{"head": ["제목"], "groups": [{"items": [{"caption": "파일 없음"}, 3]}]}, 5]}),
                                   encoding="utf-8")
    loaded = manual.load()
    assert loaded.name == "가" and loaded.sheets[0].head == ["제목"] and loaded.sheets[0].groups[0].items == []


def test_typed_text_goes_into_the_pdf(qapp, tmp_path):
    from pypdf import PdfReader

    from claim_downloader.travel import render
    draft = manual.Draft(sheets=[manual.new_sheet(manual.PUBLIC), manual.new_sheet(manual.LODGING)])
    pub = draft.sheets[0]
    pub.head[1] = "실비 합계 12,345원"
    pub.groups[0].bar = ["2026년 10월 20일", "", "일자 합계 12,345원"]
    pub.groups[0].items.append(manual.Item(str(_image(tmp_path / "r.png")), "열차 · 가 → 나 · 12,345원"))
    out = tmp_path / "o.pdf"
    assert render.render(manual.to_pages(draft), out) == 2           # 증빙 없는 숙박 쪽도 머리 줄만 그린다
    text = " ".join(page.extract_text() for page in PdfReader(str(out)).pages)
    for typed in ("실비 합계 12,345원", "일자 합계 12,345원", "열차 · 가 → 나 · 12,345원", "숙박비 증빙"):
        assert typed in text
    images, hits = render.preview(manual.to_pages(draft))
    assert len(images) == 2 and {h.ref for h in hits} == {("manual", 0), ("manual", 0, 0), ("manual", 0, 0, 0), ("manual", 1)}


# ── 화면 ────────────────────────────────────────────────────────────────
def test_manual_route_on_the_travel_page(qapp, tmp_path, isolated_home, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from claim_downloader import settings
    from claim_downloader.ui.pages import travel as travel_page
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    folder = tmp_path / "출장"
    folder.mkdir()
    a, b = _image(folder / "영수증 가.png"), _image(folder / "영수증 나.png")
    (folder / "메모.txt").write_text("증빙 아님", encoding="utf-8")
    page = travel_page.TravelPage()
    page.show()
    assert not page.manual_mode() and page.mode_auto.isChecked()
    page.mode_manual.click()
    assert page.manual_mode() and settings.load().travel_mode == "manual" and page.state_pill.text() == "직접 만들기"
    m = page.manual
    assert not m.make_button.isEnabled() and "쪽이 없습니다" in m.check_label.text()
    m.add_sheet(manual.STAY)
    assert m._selected == ("manual", 0, 0)
    # 증빙이 아닌 파일은 넣지 않는다 · 저장 폴더가 비었으면 증빙이 든 폴더로
    assert m.add_files([a, b, folder / "메모.txt"]) == 2
    assert m.draft.folder == str(folder) and m.folder_edit.text() == str(folder)
    assert [Path(it.path).name for it in m.draft.sheets[0].groups[0].items] == ["영수증 가.png", "영수증 나.png"]
    # 묶음 줄 · 칸 위 글을 적으면 미리 보기 · 목록에 그대로
    m.select(("manual", 0, 0))
    m._editor_widgets[0].setText("삼척 출장 증빙")
    m._editor_widgets[0].textEdited.emit("삼척 출장 증빙")
    m._editor_widgets[1].textEdited.emit("2026년 10월 20일 ~ 10월 21일")
    m.select(("manual", 0, 0, 1))
    m._editor_widgets[0].textEdited.emit("10월 21일")
    assert m.draft.sheets[0].groups[0].bar[:2] == ["삼척 출장 증빙", "2026년 10월 20일 ~ 10월 21일"]
    assert m.draft.sheets[0].groups[0].items[1].caption == "10월 21일"
    assert m._item_of(("manual", 0, 0, 1)).text(0) == "영수증 나.png — 10월 21일"
    m.refresh_preview()
    assert len(m._views) == 1 and m._hits
    # 옮기기 · 복사 · 빼기(폴더의 파일은 그대로)
    m.move(-1)
    assert m._selected == ("manual", 0, 0, 0) and m.draft.sheets[0].groups[0].items[0].caption == "10월 21일"
    m.copy()
    assert len(m.draft.sheets[0].groups[0].items) == 3
    m.remove()
    assert len(m.draft.sheets[0].groups[0].items) == 2 and b.exists()
    m.add_sheet(manual.PUBLIC)
    m.select(("manual", 1))
    m.move(-1)
    assert [s.form for s in m.draft.sheets] == [manual.PUBLIC, manual.STAY]
    m.remove()
    assert [s.form for s in m.draft.sheets] == [manual.STAY]
    # 출장자 · 기간 → 파일 이름. 내보내면 그 이름으로, 다시 내보내면 덮어쓰지 않고 _2
    m.name_edit.setText("홍길동")
    m.name_edit.textEdited.emit("홍길동")
    m.start_edit.setDate(date(2026, 10, 20))
    m.end_edit.setDate(date(2026, 10, 21))
    assert m.file_label.text() == "만들 파일: 홍길동 출장증빙_26.10.20-21.pdf" and m.make_button.isEnabled()
    first = m.export(confirm=False)
    second = m.export(confirm=False)
    assert first.name == "홍길동 출장증빙_26.10.20-21.pdf" and second.name == "홍길동 출장증빙_26.10.20-21_2.pdf"
    assert first.exists() and second.exists()
    log = settings.log_path().read_text(encoding="utf-8")
    assert "출장증빙 직접 만들기: 서식 쪽 1개 · 증빙 2개" in log and "홍길동" not in log
    # 넣은 것은 저절로 남는다 — 앱을 다시 켜도(F5) 이어서, 길도 직접 만들기로
    manual.save(m.draft)
    again = travel_page.TravelPage()
    assert again.manual_mode() and again.manual.draft.name == "홍길동" and len(again.manual.draft.sheets) == 1
    # 끝에 시작일보다 앞선 날을 넣으면 시작일로
    m.end_edit.setDate(date(2026, 10, 1))
    assert m.draft.end == date(2026, 10, 20)
    # [새로 시작] — 쪽 · 글자 · 출장자를 비우고 저장 폴더는 남긴다
    m.start_over()
    assert m.draft.sheets == [] and m.draft.name == "" and m.draft.folder == str(folder) and manual.load().sheets == []
    page.mode_auto.click()
    assert not page.manual_mode() and settings.load().travel_mode == ""


def test_drop_files_onto_a_group_and_missing_file_is_flagged(qapp, tmp_path, isolated_home):
    from claim_downloader.ui.travel_manual import ManualPanel
    a = _image(tmp_path / "a.png")
    m = ManualPanel()
    m.add_sheet(manual.TOLL)
    m.add_group()
    m.add_files([a], ("manual", 0, 0))            # 놓은 묶음에(고른 것은 둘째 묶음)
    assert len(m.draft.sheets[0].groups[0].items) == 1 and not m.draft.sheets[0].groups[1].items
    a.unlink()
    m._rebuild_tree()
    assert m._item_of(("manual", 0, 0, 0)).text(0).startswith("⚠ ") and "폴더에 없는 증빙 파일 1개" in m.check_label.text()
    # 아무 쪽도 없을 때 넣으면 빈 쪽을 만들어 넣는다
    m.start_over()
    b = _image(tmp_path / "b.png")
    m.add_files([b])
    assert [s.form for s in m.draft.sheets] == [manual.BLANK] and len(m.draft.sheets[0].groups[0].items) == 1


def test_auto_pages_can_be_taken_to_the_manual_route(qapp, tmp_path, isolated_home):
    from claim_downloader.ui.pages import travel as travel_page
    folder = tmp_path / "출장비 지급(26.11.10. 삼척)"
    folder.mkdir()
    for name in ("홍길동_체류증빙 1110.png", "홍길동_대중교통 증빙 KTX 1110 8,400원.png"):
        _image(folder / name)
    page = travel_page.TravelPage()
    page.show()
    page.load_folder(str(folder))
    assert page.manual_sources() == []                 # ③ 전에는 가져갈 것이 없다
    page._go("files")
    sources = page.manual_sources()
    assert [label for label, _trip in sources] == ["홍길동"] and page.to_manual_button.isEnabled()
    assert page.to_manual(0, replace=True)
    m = page.manual
    assert page.manual_mode() and m.draft.name == "홍길동" and m.draft.folder == str(folder)
    assert m.draft.start == sources[0][1].start and m.draft.end == sources[0][1].end
    heads = [s.head[0] for s in m.draft.sheets]
    assert heads == [p.head[0] for p in model.pages(sources[0][1])]
    public = next(s for s in m.draft.sheets if s.form == manual.PUBLIC)
    assert public.groups[0].items[0].caption.endswith("8,400원")
    # 가져온 뒤에는 마음대로 — 금액 글자를 바꿔도 자동 길의 표는 그대로
    public.head[1] = "실비 합계 9,000원"
    assert manual.to_pages(m.draft)[[s.form for s in m.draft.sheets].index(manual.PUBLIC)].head[1] == "실비 합계 9,000원"
    assert "8,400" in model.pages(page.trips()[0])[1].head[1]
    # 뒤에 붙이기
    before = len(m.draft.sheets)
    assert m.import_trip(sources[0][1], str(folder), replace=False)
    assert len(m.draft.sheets) == 2 * before and m.draft.name == "홍길동"
