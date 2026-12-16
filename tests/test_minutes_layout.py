"""회의록 표를 '글자처럼 취급' 하지 않게(minutes/layout.py) — 담당자 2026-12-16 "회의록 생성할 때 표는 글자처럼 취급하지말아주세요.
글자취급하면 표가 길어질때 잘립니다".

hwpx.py 는 그대로 두고 만든 .hwpx 를 뒤에서 고치므로, 표의 <hp:pos> 하나만 바뀌고 나머지(격자 · mimetype 첫 항목 무압축 · 다른 파일)는
그대로인지 본다. 회의 내용은 코드로 만든 가짜. 한글에서 쪽이 넘어가는지 보는 것은 담당자가 한다.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.dom import minidom

from claim_downloader.minutes import hwpx, layout, process, receipt

from test_minutes import FakeBackend, _grid, sample
from test_minutes_receipt import JPEG

TBL_POS = re.compile(r"<hp:tbl\b[^>]*>\s*<hp:sz\b[^>]*/>\s*(<hp:pos\b[^>]*/>)")


def _section(path: Path) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read("Contents/section0.xml").decode("utf-8")


def _long_sample() -> dict:
    # 쪽을 넘길 만큼 긴 회의 내용 — 글자처럼 취급하면 이 표가 쪽 아래에서 잘렸다
    return sample(names=40, content=["안건 %d 에 대해 논의하였음. 세부 내용을 확인하고 다음 회의까지 정리하기로 하였음." % i
                                     for i in range(1, 61)])


def test_hwpx_builder_makes_inline_table_that_layout_floats(tmp_path):
    out = tmp_path / "회의록.hwpx"
    hwpx.build_hwpx(_long_sample(), str(out))
    before = _section(out)
    assert 'treatAsChar="1"' in TBL_POS.search(before).group(1)     # hwpx.py(그대로 두는 파일)가 만든 모양
    with zipfile.ZipFile(out) as z:
        parts_before = {name: z.read(name) for name in z.namelist()}

    assert layout.float_tables(out) == 1

    after = _section(out)
    pos = TBL_POS.search(after).group(1)
    # 담당자 그림대로: 글자처럼 취급 끔 · 자리차지 · 단 왼쪽 0 · 문단 위 0 · 쪽 영역 안으로 제한 · 겹침 허용 안 함
    assert 'treatAsChar="0"' in pos
    for attr in ('flowWithText="1"', 'allowOverlap="0"', 'holdAnchorAndSO="0"', 'vertRelTo="PARA"', 'horzRelTo="COLUMN"',
                 'vertAlign="TOP"', 'horzAlign="LEFT"', 'vertOffset="0"', 'horzOffset="0"'):
        assert attr in pos
    assert re.search(r'<hp:tbl\b[^>]*textWrap="TOP_AND_BOTTOM"[^>]*pageBreak="CELL"', after)
    # 바뀐 것은 그 글자 하나뿐 — 나머지 XML · 다른 파일은 그대로
    assert after == before.replace(TBL_POS.search(before).group(1), pos, 1)
    minidom.parseString(after.encode("utf-8"))
    with zipfile.ZipFile(out) as z:
        infos = z.infolist()
        assert infos[0].filename == "mimetype" and infos[0].compress_type == zipfile.ZIP_STORED
        for name, data in parts_before.items():
            if name != "Contents/section0.xml":
                assert z.read(name) == data
    rows, cols = _grid(out)
    assert cols == 3 and rows > 5


def test_float_tables_twice_changes_nothing_more(tmp_path):
    out = tmp_path / "회의록.hwpx"
    hwpx.build_hwpx(sample(), str(out))
    layout.float_tables(out)
    stamp = out.read_bytes()
    assert layout.float_tables(out) == 0
    assert out.read_bytes() == stamp                       # 이미 고친 파일은 다시 쓰지 않는다


def test_pictures_inside_cells_stay_inline():
    section = ('<hs:sec><hp:p><hp:run><hp:tbl id="1"><hp:sz width="1"/><hp:pos treatAsChar="1" vertRelTo="PARA"/>'
               '<hp:tr><hp:tc><hp:subList><hp:p><hp:run><hp:pic><hp:sz width="2"/><hp:pos treatAsChar="1"/></hp:pic>'
               '</hp:run></hp:p></hp:subList></hp:tc></hp:tr></hp:tbl></hp:run></hp:p>'
               '<hp:p><hp:run><hp:tbl id="2"><hp:sz width="3"/><hp:pos treatAsChar="0"/><hp:tr/></hp:tbl></hp:run></hp:p></hs:sec>')
    text, done = layout.unanchor(section)
    assert done == 1
    assert '<hp:tbl id="1"><hp:sz width="1"/><hp:pos treatAsChar="0" vertRelTo="PARA"/>' in text
    assert '<hp:pic><hp:sz width="2"/><hp:pos treatAsChar="1"/></hp:pic>' in text      # 칸 안 그림은 그대로
    assert '<hp:tbl id="2"><hp:sz width="3"/><hp:pos treatAsChar="0"/>' in text


def test_write_minutes_floats_the_table_and_keeps_receipt_pictures_inline(tmp_path, monkeypatch):
    monkeypatch.setattr(receipt, "_qt_ready", lambda: False)
    folder = tmp_path / "261012_(17)_운영회의"
    folder.mkdir()
    (folder / "1012 영수증.jpg").write_bytes(JPEG)

    out, _note, receipts = process.write_minutes(_long_sample(), folder)

    assert out.endswith(".hwpx") and receipts == 1
    section = _section(Path(out))
    assert 'treatAsChar="0"' in TBL_POS.search(section).group(1)
    pic_pos = re.search(r"<hp:pic\b.*?(<hp:pos\b[^>]*/>)", section, re.S).group(1)
    assert 'treatAsChar="1"' in pic_pos                                      # 영수증 그림은 칸 안에서 한 줄에
    _grid(Path(out))                                                          # 격자에 겹침 · 빈칸 없음


def test_layout_failure_keeps_the_minutes(tmp_path, monkeypatch):
    def broken(_path):
        raise OSError("디스크 오류")
    monkeypatch.setattr(process, "float_tables", broken)
    folder = tmp_path / "회의"
    folder.mkdir()
    result = process.process_meeting(folder, FakeBackend())
    assert result.ok and result.info.endswith(".hwpx") and Path(result.info).exists()
    assert 'treatAsChar="1"' in TBL_POS.search(_section(Path(result.info))).group(1)   # 고치지 못하면 전처럼 둔다
