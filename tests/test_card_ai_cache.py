"""카드 AI 읽기 — 읽어 둔 결과를 다시 쓰고, 결제 건 폴더에는 아무것도 남기지 않는다(claims/card_ai.py).

담당자 2026-12-16: "또 회의록에 첨부된 영수증 금액을 읽지 못하네요" · "같은 문제 반복되지 않도록 해주세요" — 청구서 폴더 이름을 번호만 앞에
두는 꼴로 바꾼 뒤 앱을 다시 켜자, 읽어 둔 결과를 결제 건 폴더의 전체 경로로만 찾아 14건 중 13건을 처음부터 다시 읽었고 그동안 금액이 비어 보였다.
그리고 AI 를 결제 건 폴더에서 돌려(작업 폴더) 회의록(.hwpx) 속 영수증 그림을 풀면 그 파일이 증빙 폴더에 남을 수 있었다.
진짜 claude 는 부르지 않는다 — subprocess.run 을 바꿔 끼운다. 실명 · 실제 가맹점은 없다.
"""
from __future__ import annotations

import json
import os
import re
import zipfile
from pathlib import Path

from claim_downloader.claims import card, card_ai

CLAIM = "03_소학회 카드 결제 건(26.11.09.-12.08.)"
ITEM = "261112_(17)_가나다 소학회 회의"
MINUTES = "2026-11-12 목 소학회 정기 회의.hwpx"
DATA = {"receipts": [{"file": "영수증.jpg", "amount": 122000, "date": "2026-11-12", "merchant": "가나다식당", "address": "강원 춘천시",
                      "approvalNo": "1234", "cardLast4": "", "items": "", "time": ""}],
        "meeting": None, "snack": False, "notes": ""}


def touch(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def item_folder(root: Path, claim: str = CLAIM) -> Path:
    folder = root / "26-11(11.09. ~ 12.08.)" / claim / ITEM
    touch(folder / "영수증.jpg", b"j" * 2000)
    touch(folder / "회의록.pdf", b"%PDF-1.4 x")
    return folder


def test_a_renamed_claim_folder_keeps_the_reading(tmp_path):
    """청구서 폴더 이름을 바꿔 결제 건 폴더의 경로가 달라져도 — 결제 건 폴더 이름과 파일이 같으면 읽어 둔 것을 쓴다(다시 읽지 않는다)."""
    folder = item_folder(tmp_path, "03_[교육연구프로그램개발운영비] 소학회 카드 결제 건")
    card_ai.remember(str(folder), card._files_under(str(folder)), DATA)
    moved = folder.parent.parent / CLAIM / ITEM
    moved.parent.mkdir(parents=True)
    os.rename(folder, moved)
    files = card._files_under(str(moved))
    assert card_ai.lookup(str(moved), files) == DATA and card_ai.miss_reason(str(moved), files) == ""
    job = card.load_job(str(moved.parent), read_text=lambda p: "", ai_lookup=card_ai.lookup)
    item = job.items[0]
    assert item.amount == 122000 and item.amount_from == "영수증(AI 로 읽음)" and item.ai_read and card_ai.pending(job) == []


def test_an_old_entry_without_a_file_list_is_found_after_a_rename(tmp_path):
    """파일 목록을 남기기 전(2026-12-16 전)의 결과도 — 파일 서명은 폴더 안 상대 경로라 경로가 달라도 같다."""
    folder = item_folder(tmp_path, "03_옛 이름")
    files = card._files_under(str(folder))
    path = card_ai.cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"v": 1, "items": {card_ai.folder_key(str(folder)): {
        "sig": card_ai.signature(str(folder), files), "at": "2026-12-16 14:30", "data": DATA, "pv": 4}}}, ensure_ascii=False), encoding="utf-8")
    moved = tmp_path / "다른 곳" / CLAIM / ITEM
    moved.parent.mkdir(parents=True)
    os.rename(folder, moved)
    assert card_ai.lookup(str(moved), card._files_under(str(moved))) == DATA


def test_new_files_that_the_ai_does_not_read_keep_the_reading_but_new_evidence_does_not(tmp_path):
    folder = item_folder(tmp_path)
    card_ai.remember(str(folder), card._files_under(str(folder)), DATA)
    touch(folder / "참석자 명단.xlsx")                                   # 엑셀 · 메모는 AI 가 읽지 않는다 — 그대로 쓴다
    files = card._files_under(str(folder))
    assert card_ai.lookup(str(folder), files) == DATA
    touch(folder / "영수증2.png", b"p" * 3000)                            # 새 증빙 — 다시 읽는다
    files = card._files_under(str(folder))
    assert card_ai.lookup(str(folder), files) is None
    assert card_ai.miss_reason(str(folder), files) == "읽은 뒤 바뀜: 새 증빙 1개(.png 1)"
    assert card_ai.miss_reason(str(tmp_path / "없는 폴더"), []) == "읽은 적 없음"


def make_hwpx(path: Path, picture: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/hwp+zip")
        z.writestr("Contents/section0.xml", '<hs:sec xmlns:hp="x"><hp:p><hp:run><hp:t>회의 내용</hp:t></hp:run></hp:p>'
                                            '<hp:p><hp:run><hp:t>카드 사용 영수증 (1/1)</hp:t></hp:run></hp:p></hs:sec>')
        z.writestr("BinData/image1.jpg", picture)
        z.writestr("BinData/image2.png", b"logo")                        # 작은 그림(로고 · 도장)은 넘기지 않는다
    return path


def test_read_runs_in_a_temp_folder_and_hands_over_the_pictures_inside_the_minutes(tmp_path, monkeypatch):
    """회의록(.hwpx)에 붙은 영수증 그림은 앱이 임시 폴더에 꺼내 AI 에 알려 주고, AI 는 임시 폴더에서 돈다 — 결제 건 폴더에는 아무것도 생기지 않는다."""
    folder = tmp_path / CLAIM / ITEM
    make_hwpx(folder / MINUTES, b"\xff\xd8" + b"r" * 20000)
    files = card._files_under(str(folder))
    before = sorted(os.listdir(folder))
    seen = {}

    def fake_run(args, **kwargs):
        prompt = args[args.index("-p") + 1]
        work = kwargs["cwd"]
        seen.update(prompt=prompt, cwd=work, add=args[args.index("--add-dir") + 1])
        picture = re.search(r"안에 붙은 그림: (\S+그림1\.jpg)", prompt).group(1)
        text = re.search(r"본문 글: (\S+본문\.txt)", prompt).group(1)
        seen.update(picture_there=os.path.isfile(picture), text=open(text, encoding="utf-8").read())
        with open(os.path.join(work, "AI가 만든 임시.png"), "wb") as f:   # AI 가 임시 파일을 만들어도 작업 폴더(임시)에 생긴다
            f.write(b"t")
        path = re.search(r"정확히 '([^']+card\.json)'", prompt).group(1)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"receipts": [{"file": picture.replace("/", "\\"), "amount": "98,000원", "date": "2026-11-12"}],
                       "meeting": {"file": str(folder / MINUTES), "place": "공학관 세미나실", "content": ["회의 내용을 정리하였음."]}},
                      f, ensure_ascii=False)
        return type("R", (), {"returncode": 0, "stdout": "{}", "stderr": ""})()

    monkeypatch.setattr(card_ai, "find_claude", lambda: "claude")
    monkeypatch.setattr(card_ai.subprocess, "run", fake_run)
    data = card_ai.read(str(folder), files, model="")
    assert seen["cwd"] != str(folder) and seen["add"] == str(folder) and seen["picture_there"]
    assert "회의 내용" in seen["text"] and "카드 사용 영수증 (1/1)" in seen["text"]
    assert "그림2" not in seen["prompt"] and "원본 문서를 풀지 말고" in seen["prompt"]
    assert "안에는 어떤 파일도 만들거나" in seen["prompt"]
    # 꺼낸 그림 · 문서의 절대 경로는 결제 건 폴더 안의 원래 문서로
    assert data["receipts"][0]["file"] == MINUTES and data["receipts"][0]["amount"] == 98000
    assert data["meeting"]["file"] == MINUTES
    assert sorted(os.listdir(folder)) == before and not os.path.exists(seen["cwd"])   # 결제 건 폴더 그대로 · 임시 폴더는 지움


def test_unpacked_document_folders_are_not_evidence(tmp_path):
    """전의 AI 읽기가 결제 건 폴더에 풀어 둔 한글 · 워드 문서 — 증빙 목록 · 첨부 · 파일 서명에서 빼고 미리 보기에 알린다."""
    folder = item_folder(tmp_path)
    touch(folder / "풀린회의록" / "mimetype", b"application/hwp+zip")
    touch(folder / "풀린회의록" / "Contents" / "section0.xml", b"<x/>")
    touch(folder / "풀린회의록" / "BinData" / "image1.jpg", b"j" * 9000)
    touch(folder / "docx_tmp" / "[Content_Types].xml", b"<x/>")
    touch(folder / "docx_tmp" / "word" / "media" / "image1.png", b"p" * 9000)
    names = sorted(os.path.relpath(p, folder) for p in card._files_under(str(folder)))
    assert names == ["영수증.jpg", "회의록.pdf"]
    assert sorted(card.unpacked_dirs(str(folder))) == ["docx_tmp", "풀린회의록"]
    item = card.read_item(str(folder), None, read_text=lambda p: "")
    assert any(n.startswith("증빙으로 보지 않은 폴더: ") for n in item.notes)
    # 결제 건 폴더 자체에 풀렸으면 그 안쪽 폴더 · 파일만 뺀다
    spilled = item_folder(tmp_path / "b")
    touch(spilled / "mimetype", b"application/hwp+zip")
    touch(spilled / "Contents" / "section0.xml", b"<x/>")
    touch(spilled / "BinData" / "image1.jpg", b"j" * 9000)
    assert sorted(os.path.relpath(p, spilled) for p in card._files_under(str(spilled))) == ["영수증.jpg", "회의록.pdf"]


def test_travel_ai_runs_in_a_temp_folder_and_skips_unpacked_documents(tmp_path, monkeypatch):
    from claim_downloader.travel import ai_read, model
    trip = tmp_path / "출장비 지급(26.11.12. 춘천)"
    receipt = touch(trip / "홍길동_체류 증빙.jpg", b"j" * 2000)
    touch(trip / "풀린문서" / "mimetype", b"application/hwp+zip")
    touch(trip / "풀린문서" / "BinData" / "홍길동_체류 증빙2.jpg", b"j" * 9000)
    scan = model.scan_folder(trip, ["홍길동"])
    found = [p.name for kind in scan.files.values() for p in kind]
    assert found == ["홍길동_체류 증빙.jpg"]
    seen = {}

    def fake_run(args, **kwargs):
        seen.update(cwd=kwargs["cwd"], add=args[args.index("--add-dir") + 1], prompt=args[args.index("-p") + 1])
        path = re.search(r"정확히 '([^']+travel\.json)'", seen["prompt"]).group(1)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"files": []}, f)
        return type("R", (), {"returncode": 0, "stdout": "{}", "stderr": ""})()

    monkeypatch.setattr(ai_read, "find_claude", lambda: "claude")
    monkeypatch.setattr(ai_read.subprocess, "run", fake_run)
    ai_read.read([(str(receipt), "stay")], model_name="")
    assert seen["cwd"] != str(trip) and seen["add"] == str(trip) and "안에만 만드세요" in seen["prompt"]
