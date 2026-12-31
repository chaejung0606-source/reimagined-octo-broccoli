# HANDOFF — 새 계정에서 이어가기

2026-12-31 에 쓴 인계 문서다. 이 문서는 **길잡이**이고, 사실의 원본은 [`CLAUDE.md`](CLAUDE.md)(3,100줄 · ERP 화면 실측과 담당자 결정이 날짜와 함께 있다)다.
둘이 다르면 CLAUDE.md 를 믿는다. 새 세션은 CLAUDE.md 를 먼저 읽는다.

| | |
|---|---|
| 저장소 | https://github.com/chaejung0606-source/reimagined-octo-broccoli |
| 배포 브랜치(사실상 기본) | `claude/expense-document-review-criteria-yzji9p` — 끝 커밋 `1141f0e`(2026-12-22) |
| 이 문서가 있는 브랜치 | `claude/admiring-hamilton-52f868` — 배포 브랜치 끝 + 커밋 둘(`AGENTS.md` · 이 문서) |
| 배포 여부 | **이 문서는 배포하지 않았다**(담당자 지시). 배포 브랜치에는 없다 |

## 1. 목적

강원대 산학협력단 ERP 를 쓰는 사업단 지출 담당자의 반복 업무를 줄이는 윈도우 데스크톱 앱 'COSS 업무데스크'(PySide6 + Playwright).
처음에는 승인된 청구서 PDF 를 받아 이름을 붙이고 비목 폴더에 나누는 도구였고, 지금은 홈의 업무 카드 여섯이다.

| 업무 카드 | 하는 일 | CLAUDE.md |
|---|---|---|
| 증빙 다운로드 | 청구서 PDF · 구매요청(계약) 서류 · 물품 사진을 과제 폴더별로 받기, 다운로드 현황(구글 시트) | 6 ~ 8 · 22 · 23 · 25절 |
| 회의록 생성 | 회의 폴더 → Claude Code CLI → `.hwpx` 회의록, 외부참석자 지정 | 13절 |
| 일반청구 | 장학금 · 혁신인재지원금 · 카드청구를 ERP 작성 화면에 넣고 임시저장, 첨부만 다시 올리기 | 14 · 16 · 19 · 26절 |
| 주차등록 | 주차 사이트 할인 적용 · 할인 링크 · 공무확인증 관리대장(구글 시트 연동) | 20절 |
| 화면 구조 저장 | 새 화면을 자동화하기 전 실측(읽기만) · 증빙 창 자동 탐색 | 4절 · 19절 |
| 출장증빙자료 만들기 | 출장 폴더 → 출장자별 `<이름> 출장증빙.pdf`(ERP 와 무관) | 28절 |

## 2. 결정사항 — 되돌리지 않는다

담당자가 정했거나 사고를 겪고 정한 것이다. 까닭과 날짜는 괄호의 절에 있다.

- **배포 = 배포 브랜치에 푸시.** 설치된 앱은 그 브랜치에서만 `git pull` 한다(`updater.BRANCH`, `setup.ps1` 의 `$Branch`). 푸시한 커밋은 곧 담당자 PC 의 코드다.
  푸시는 담당자 확인 뒤에. PR 은 쓰지 않고 직접 커밋해 왔다. 브랜치 이름은 옛 앱 시절 그대로지만 바꾸지 않는다(3절).
- **ERP 로그인은 사람이 한다.** 아이디 · 비밀번호 · 쿠키 · 브라우저 프로필을 어디에도 저장하지 않는다. 담당자가 채팅으로 주려 해도 받지 않는다(9절).
  예외는 주차 사이트 하나(담당자 허락, 비밀번호는 윈도우 DPAPI).
- **돈이 나가는 입력은 임시저장까지만.** 앱이 누르는 것은 ERP 의 [저장] 까지이고 **[신청] 은 사람이** 누른다. [삭제] · '새 청구서' · '일괄예금주조회' 등은 누르지 않는다.
  ERP 에서 앱이 눌러도 되는 단추는 허락받은 것만이고 `tests/test_safety.py` 가 허용 목록으로 지킨다. 그 테스트를 고쳐야 한다면 9절부터 다시 읽는다.
- **새 화면은 실측부터.** 담당자가 '화면 구조 저장' 으로 남긴 파일을 받아 CLAUDE.md 에 구조 절을 쓴 뒤에 설계 · 구현한다. 추측으로 바꾸지 않는다(4절).
- **확실할 때만 앱이 고르고, 애매하면 사람에게 묻는다**(노란 띠). 후보가 0개이거나 여럿이면 누르지 않는다(15 · 16 · 19 · 20절).
- **중복 판단은 문서번호로만.** 금액 + 내용으로 하면 오탐한다. 보관 스캔이 실패하면 받지 않는다(7절 4 · 6번, 17절).
- **`업로드/` 폴더는 읽기만.** 기존 파일은 덮어쓰지 않고 `_2` 를 붙인다(2 · 8절).
- **개인정보를 저장소에 올리지 않는다.** `*.pdf` `*.hwp(x)` `*.xls(x)` 와 사용자 폴더 기록 파일은 `.gitignore` · `NEVER_PACK` · CI 가 막는다. 풀지 않는다.
  CLAUDE.md 에도 실명 · 계좌 · 학번 값은 적지 않고 요소 id 와 모양만 적는다(10절).
- **윈도우 실행 파일 규칙.** `.bat` `.vbs` 는 CP949 + CRLF, `chcp` 금지, 줄표 금지. `setup.ps1` 은 UTF-8 BOM. 의존성을 바꾸면 준비 표시 판(지금 `setup-claim-v3`)을 `.bat` 과 `.vbs` 두 곳에서 올린다(3 · 11절).
- **글은 전부 한국어.** 커밋 메시지는 무엇을 왜 바꿨는지 한 줄(12절).
- **글자 하나 바꾸지 않는 코드가 있다.** `minutes/hwpx.py` 전체 · `rules.RULES_DEFAULT` · `errors` 의 몇 함수 · `claude_cli.build_prompt` 의 프롬프트 본문(13절).
- **걷어낸 것을 되살리지 않는다.** 옛 '지출 서류 검토' 앱(`bdcc2c3` 이전) · 일반청구의 자동 · 일반(AI 읽기) · 세금계산서 · 개인 지급 종류(`d247d00` 까지, 2026-10-28 담당자 지시) ·
  K-Cloud 카드(다른 저장소에서 하기로 — `docs/handover-kit/`, 27절).
- **회의록 외부참석자는 담당자가 고른다.** 앱이 명단에서 차례로 넣지 않는다(오지 않은 사람이 회의비 증빙에 남는다, 13절).
- 17절 '출시 전 점검' 과 29절 '업무카드 검수' 는 각각 "되돌리지 않을 것" 목록이다. 그 둘은 통째로 읽는다.

## 3. 진행 상황

- 2026-10-22 이후 배포 브랜치에 171커밋이 더 쌓였다(여러 세션). 마지막은 2026-12-22 `1141f0e`
  (증빙 다운로드에서 받지 않는 결의서를 표와 다운로드 현황에 '받지 않음' 으로 남김).
- **리눅스 CI**: `1141f0e` 통과(GitHub Actions '검사', 2026-12-22). 그 앞 네 번도 통과.
- **윈도우 로컬 테스트**(2026-12-31, `1141f0e`, 담당자 PC 의 앱 `.venv` + 임시 폴더의 pytest): 통과 1089 · **실패 21** · 건너뜀 4. 목록은 4절 가.
  리눅스 CI 에는 PySide6 가 없어 화면 테스트가 건너뛰어지고, 이 PC 에는 있어 돌아간다. 그 차이와 윈도우 경로 차이로 보이지만 **원인은 아직 보지 않았다**.
- 이 워크트리 세션이 한 일은 둘이다.
  1. 2026-10-22: 윈도우에서만 실패하던 테스트 셋을 고침(`3963036`, 배포됨). 파일 이름은 `os.path.basename` 으로, git 실행 파일은 확장자 뺀 이름으로 비교.
  2. 2026-12-31: 작업 브랜치를 배포 브랜치 끝으로 빨리 감기(fast-forward)하고 이 문서와 `AGENTS.md` 를 커밋 · 푸시(배포 아님).
- 미저장 작업은 없다. 주 체크아웃은 배포 브랜치와 같고 깨끗하며, 스태시도 없다. Claude 메모리 폴더는 비어 있었다(옮길 기억 없음).

## 4. 남은 일

### 가. 윈도우 로컬 테스트 실패 21건 (리눅스 CI 는 통과)

전체를 한 번에 돌리면 21건, 출장증빙 테스트 파일 넷만 따로 돌리면 4건이 실패한다. 즉 출장증빙 쪽 8건은 **앞선 테스트에 따라 갈리는(순서 의존) 실패**다.
아래 '까닭' 은 오류 글에서 읽은 것이고 '미확인' 은 `assert False` 처럼 글만으로는 알 수 없던 것이다. 고치지 않았다.

| 테스트 | 오류 글에서 읽은 까닭 |
|---|---|
| `test_card.py::test_etc_folder_in_a_payment_folder_is_neither_read_nor_attached` | 앞뒤에 빈칸이 든 폴더 이름(`' 기타 '`)을 윈도우가 만들지 못해 `FileNotFoundError` |
| `test_card_event.py::test_meeting_without_minutes_is_filled_from_result_report_and_plan` | 파일 이름만 기대하는데 윈도우 전체 경로가 옴(2026-10-22 에 고친 셋과 같은 종류) |
| `test_folder_picker.py::test_dialog_picks_several_folders` | `C:/…` 와 `C:\…` 구분자 차이 |
| `test_card_erp.py::test_internal_attendees_go_into_one_finder_window_and_one_confirm` · `::test_a_stray_person_in_the_basket_stops_the_confirm` | Playwright 안쪽의 `AttributeError: … '_pw_impl_instance_'`(이 PC 는 파이썬 3.14) |
| `test_travel_people.py::test_folder_dialog_opens_in_the_travel_folder` | 임시 홈이 아니라 **이 PC 의 진짜 바탕화면 폴더**(`★★지출진행\3. 출장비 …`)가 골라짐. 그 폴더가 있는 PC 에서만 실패한다 |
| `test_travel_manual.py::test_typed_text_goes_into_the_pdf` | PDF 에서 뽑은 글자가 낱말마다 줄이 갈려 `'실비 합계 12,345원'` 을 못 찾음 |
| `test_minutes_pdf.py::test_a_real_table_pdf_drawn_cell_by_cell_is_read_through_pypdf` | 미확인 |
| `test_parking_sheet.py::test_network_report_says_what_to_do` | 미확인 |
| `test_travel.py::test_render_makes_pdf_and_continues_long_toll_pages` · `::test_hipass_print_is_cut_into_receipts` | 뽑은 글자가 비어 있음(`'체류 증빙' in ''`). 미확인 |
| `test_travel_receipts.py::test_a_pdf_with_one_ticket_per_page_is_split_by_page_without_ai` · `::test_pdf_with_only_headings_is_read_by_ai_and_not_dated_from_the_title` | 읽은 줄이 비어 있음. 미확인 |
| 전체 실행에서만 실패하는 8건 — `test_travel_layout.py` 셋 · `test_travel_people.py::test_ai_fills_blank_cells_and_same_receipt_once` · `test_travel_receipts.py` 셋 등 | 순서 의존. 미확인 |

먼저 볼 것은 둘이다. 경로 구분자 · 폴더 이름 종류는 테스트만 고치면 되는지, 그리고 PDF 글자가 비거나 줄이 갈리는 것이 이 PC 의 pypdf · PySide6 판 때문인지 앱의 실제 문제인지.
앱 코드의 문제라면 담당자 PC 에서 출장증빙 PDF 가 다르게 나올 수 있으니 테스트보다 먼저 확인한다.

### 나. 담당자의 실제 확인을 기다리는 것

[`docs/실제-ERP-확인.md`](docs/실제-ERP-확인.md) 가 번호별 확인 순서이고, 끝의 '알려 주실 것' 이 받아야 할 답 목록이다. 2026-10 에 쓴 항목이 많아
그 뒤 커밋에서 이미 확인된 것이 섞여 있다. **항목마다 CLAUDE.md 의 해당 절에서 '실제 ERP 확인' 줄을 먼저 찾아본 뒤** 담당자에게 묻는다.
(보기: 23절 제목은 '실제 ERP 확인 전' 이지만 같은 절 뒤쪽에 2026-10-22 실제 ERP 실행 결과가 적혀 있다.)

### 다. 실측이 와야 할 수 있는 것

CLAUDE.md 에서 `미실측` · `실측 전` 으로 찾는다. 2026-12-14 부터는 앱이 미실측 증빙 창을 넘기는 동안 화면 구조를 저절로 남기고(`screen_watch.py`),
화면 구조 저장 ③ 의 [증빙 창 자동 탐색] 도 있다(19절). 담당자에게 실측을 부탁하기 전에 [로그 보내기] 로 온 기록에 이미 있는지 본다.

### 라. 로드맵 ([`docs/roadmap.md`](docs/roadmap.md)) 의 열린 칸

- 회의록: 옛 `규칙.txt` 옮기기 · 옛 프로그램(jubilant-happiness) 접기 · 2단계 Anthropic API 백엔드 · 3단계 다른 백엔드 비교(담당자가 다시 요청할 때).
- 받기: 상세화면 멈춤 복구 때 재로그인 없이 세션 유지 · 보관 스캔 제외 폴더 설정.
- 배포: 파이썬 없이 도는 실행 파일(PyInstaller).
- 출장비 · 기타소득 인건비 청구는 설계안만 있고 담당자 결정 대기였다(2-2 · 2-3). 일반청구는 2026-10-28 에 장학금 · 혁신인재지원금 · 카드만 남기기로 했으니 다시 묻고 시작한다.

### 마. 인계 뒤 정리할 것 (담당자 결정)

- 이 문서와 `AGENTS.md` 를 배포 브랜치에도 둘지. 지금은 작업 브랜치에만 있다.
- `AGENTS.md` 를 고쳐 둘지 지울지(6절).

## 5. 새 계정에서 시작하는 법

```bash
git clone https://github.com/chaejung0606-source/reimagined-octo-broccoli
cd reimagined-octo-broccoli
git checkout claude/admiring-hamilton-52f868      # 이 문서가 있는 브랜치. 앱 코드는 배포 브랜치 끝과 같다
pip install -e ".[gui,excel,dev]"
python -m pytest -q
python -m claim_downloader.ui.app
```

- 새 작업은 배포 브랜치(`claude/expense-document-review-criteria-yzji9p`)에서 가지를 내고, 배포할 때만 그 브랜치로 푸시한다(담당자 확인 뒤).
- 새 GitHub 계정이면 저장소에 푸시 권한(협업자 추가)이 있어야 한다. 읽기는 공개 주소로 된다(`설치.bat` 이 raw 주소에서 `setup.ps1` 을 받는다).
- **저장소에 없어서 새 계정 · 새 PC 로 따라오지 않는 것**
  - `~/.claim-downloader/` 의 설정과 기록(`config.json` · `_받은기록.json` · `_실행로그.txt` · 관리대장 · 구글 시트 연동 주소와 토큰 · 주차 로그인 …).
    같은 윈도우 사용자면 그대로 있고, 다른 PC 면 담당자가 설정을 다시 한다. 주차 비밀번호는 DPAPI 라 다른 계정 · PC 에서 풀리지 않는다.
  - 앱의 AI 로그인(Claude Code CLI). 회의록 생성 · 카드청구 AI 읽기 · 출장증빙 AI 읽기가 쓴다. Claude 계정이 바뀌면 앱 위쪽 AI 단추로 다시 로그인하고,
    설정의 로그인 메일 미리 채우기(`claude_email`)도 새 주소로 바꾼다.
  - 실제 ERP · 주차 사이트 접속. 에이전트는 실제 ERP 를 돌릴 수 없다. 담당자가 실행하고 [로그 보내기] · [문제 보내기] 로 가린 기록을 준다(18 · 24절).
- 담당자 PC 의 앱 `.venv` 에는 pytest 가 없다. 그 PC 에서 테스트할 때는 임시 폴더에 `pip install --target` 으로 pytest 를 두고 `PYTHONPATH` 로 쓴다(앱 `.venv` 는 건드리지 않는다).
  `ruff` 는 `--target` 폴더가 따로 있어야 실행 파일이 깔린다.
- 테스트는 사용자 홈을 건드리지 않는다(`CLAIM_DOWNLOADER_HOME` 을 conftest 가 임시 폴더로 바꾼다).

## 6. `AGENTS.md` 에 대해

`AGENTS.md` 는 2026-10-22 판 CLAUDE.md 를 'Claude' → 'Codex' 로 바꿔 만든 사본이다. 이 워크트리에 추적되지 않은 채 있어서 그대로 커밋했다(내용은 고치지 않았다).

- **두 달 묵었다.** 그 뒤의 171커밋(24 ~ 29절, 일반청구 종류 걷어냄 등)이 없다.
- **기본 브랜치 이름이 틀렸다.** 3절에 `Codex/expense-document-review-criteria-yzji9p` 라고 적혀 있는데 그런 브랜치는 없다. 맞는 이름은 `claude/…` 다.
- 'Claude Code' 도 'Codex' 로 바뀌어 있다. 앱이 실제로 부르는 것은 Claude Code CLI(`minutes/backends/claude_cli.py`)다.

다른 에이전트 도구에서 이어가려면 이 파일을 믿지 말고 지금의 CLAUDE.md 를 읽게 한다.

## 7. 다른 브랜치에 있는 것 (2026-12-31 확인)

**배포되지 않은 앱 코드는 어느 브랜치에도 없다.** 원격 브랜치를 배포 브랜치와 견줘 본 결과다.

- 같은 날 다른 세션들도 저마다 자기 브랜치에 `HANDOFF.md` 한 파일을 올렸다(앱 코드는 배포 브랜치와 같다). 세션마다 맡았던 일이 달라 '이번 세션에 한 일 · 남은 일' 이 서로 다르다.
  이어받을 때 함께 읽는다: `handoff/2026-12-31` · `claude/awesome-hopper-8moxvy` · `claude/clever-mccarthy-gryeye` · `claude/eager-volta-5ai1hw` ·
  `claude/festive-davinci-jlxq84` · `claude/inspiring-rubin-4sxfv2` · `claude/new-session-j9olgs` · `claude/wizardly-mccarthy-sd9rnl`.
  하나로 합칠지는 담당자가 정한다.
- `checks/daily` — 날마다 쌓인 품질 · 안전 점검 보고(문서만, 2026-10-19 ~ 12-23). 배포 브랜치에 합치지 않는 가지다.
- `claude/expense-document-review-impl-7v6a8c` — 2026-08 의 옛 '지출 서류 검토' 앱 구현. 되살리지 않는다(2절).
