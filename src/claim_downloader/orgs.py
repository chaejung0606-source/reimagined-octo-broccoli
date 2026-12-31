"""소속이 학교 안인지 — 카드청구의 참석자 나누기(claims/participants.py)와 회의록 생성의 외부참석자(minutes/externals.py)가 같이 쓴다.

회의록 생성(minutes/)은 청구서 쪽 모듈을 읽지 않으므로(CLAUDE.md 13절) 둘이 함께 쓰는 판정을 여기에 둔다 — 2026-12-14 participants.py 에서 옮김.
Qt 없음.
"""
from __future__ import annotations

import re


def _squash(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


HOME_ORG_WORDS = ("강원대", "kangwon")
# 사업단 이름은 적는 사람마다 조금씩 다르다('데이터보안·활용혁신융합대학사업단' · '데이터보안활용 사업단' · 'COSS') — 비슷하면 같은 곳으로(담당자 2026-11-12)
HOME_GROUP_WORDS = ("데이터보안", "혁신융합", "coss")
# 학교 안 조직 — 소속 칸에 학교 이름 없이 이렇게만 적힌 경우(담당자: '학과명이면' 내부)
# 현황표 PDF 는 긴 학과명을 꺾어 '정보보호학' 처럼 끝이 잘리기도 한다 — '…학' 으로 끝나도 학교 안으로 본다
DEPT_RE = re.compile(r"(학과|학부|전공|대학원|사업단|산학협력단|대학|학)$")


def _org_text(org: str) -> str:
    """소속 글 — 띄어쓰기 · 가운뎃점 · 문장부호를 빼고 영문은 작게. 끝에 붙어 읽힌 번호도 뺀다
    (회의록 PDF 글자에서 학번이 학과에 붙어 읽히기도 한다 — '…학과202600001', 담당자 2026-11-12)."""
    text = re.sub(r"\(?\d{5,13}\)?$", "", _squash(org))
    return re.sub(r"[·ㆍ・•\-_.,/]", "", text).lower()


# 소속 끝에 붙는 역할 · 학년 — '컴퓨터공학과 교수' · '정보통신공학과 석사과정' · '지도교수' 를 외부참석자로 보던 것(2026-11-16 검수). 떼고 본다
# '참여인력' · '내부참석자' 처럼 사람 종류를 소속 칸에 적은 것도 소속이 아니다(2026-12-14) — 떼면 빈 소속(학교 안)
ROLE_TAIL = re.compile(r"(명예|겸임|초빙|연구|지도|책임|담당|부|조)?(교수|강사|연구원|조교|직원|교직원|팀장|단장|부단장|학생|학부생|대학원생|재학생|"
                       r"졸업생|석사과정|박사과정|석박사통합과정|석사|박사|[1-6]학년|선생님|님|참여인력|참여연구원|내부참석자|내부인력)$")
# '서울대 컴퓨터공학과' · '한림대 소프트웨어학부' — 학교 이름을 줄여 앞에 쓴 다른 학교. 같은 꼴의 단과대학('공대 …')은 뺀다
OTHER_SCHOOL = re.compile(r"^\s*([가-힣]{2,5})대(?:학교)?\s+\S")
COLLEGE_WORDS = ("공과", "사범", "자연과학", "인문", "사회과학", "경영", "의과", "의", "농업생명과학", "산림환경과학", "동물생명과학", "약학",
                 "수의과", "간호", "예술", "문화예술공과", "정보과학", "미래융합", "소프트웨어융합", "교육", "법학", "치과", "한의과", "생활과학",
                 "체육", "음악", "미술", "디자인", "공", "자연", "IT", "글로벌인재", "융합")


def _strip_roles(text: str) -> str:
    for _ in range(3):
        stripped = ROLE_TAIL.sub("", text)
        if stripped == text:
            break
        text = stripped
    return text


def is_internal_org(org: str) -> bool:
    """담당자 규칙 — 소속이 비었거나 · 강원대(학교) · 데이터보안활용사업단(이름이 비슷하면 같은 곳) · 학과명(학교 이름 없이 학과 · 학부 · 사업단 …)이면 학교 안 사람.
    참여인력이 될 수 있는 것도 이 소속뿐이다(담당자 2026-11-12 "소속이 강원대나 데이터보안활용사업단일때만 참여인력으로 보기. 소속이 안 적혀있는 경우도 있음").
    소속 끝의 역할 · 학년('교수' · '3학년' · '석사과정')은 떼고 보고, 역할만 적혔으면 빈 소속처럼 본다. '서울대 컴퓨터공학과' 처럼 다른 학교를 줄여 쓴 것은 밖."""
    school = OTHER_SCHOOL.match(org or "")
    if school and "강원" not in school.group(1) and school.group(1) not in COLLEGE_WORDS:
        return False
    text = _strip_roles(_org_text(org))
    if not text:
        return True
    if any(word in text for word in HOME_ORG_WORDS):
        return True
    if re.search(r"대학교|대학원대학|기업|회사|㈜|\(주\)|재단|협회|공사|공단|연구원$|청$|시청|도청|군청", text):
        return False                   # 다른 학교 · 회사 · 기관('한림대학교 데이터보안…' 도)
    if any(word in text for word in HOME_GROUP_WORDS):
        return True
    # '컴퓨터공학과(석사)' 처럼 끝에 괄호가 붙어도 학과로 — 괄호 앞을 본다
    return bool(DEPT_RE.search(re.sub(r"(\([^()]*\))+$", "", text)))
