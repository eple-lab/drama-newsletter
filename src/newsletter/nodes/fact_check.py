"""④ 검수의 코드 대조: 브리핑의 수치·이름·근거 문장이 받은 요약에 글자로 있는지 확인하는 순수 함수.

하는 일
1. normalize·numbers로 표기 차이(퍼센트/%, 공백, 쉼표, 따옴표·꺾쇠)를 맞춘다. 단위 환산은 하지 않는다.
2. check_facts_coded가 facts·본문 숫자·evidence를 근거 글(제목 + 받은 요약)과 대조해 (사유 코드, 메시지) 목록을 돌려준다. 빈 목록이면 합격. check_facts는 메시지만 돌려준다.
3. LLM·네트워크·파일을 쓰지 않는다.

근거: docs/decisions/0016-verify-facts-and-rewrite.md · docs/01-prd.md 5절 ④

이력
2026-12-21  eple  처음 작성 — 코드 대조 (D-0016)
2026-12-21  eple  근거에 매체 이름 포함 — 검수 평가셋에서 찾은 오탐 (D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

import re
import unicodedata

from newsletter.domain.models import Briefing

_NUM = re.compile(r"\d+(?:[.,]\d+)*")
_SRC_NUM = re.compile(r"\d+(?:\.\d+)?\s*(?:%|퍼센트|위|회)?")
_COMMA = re.compile(r"(?<=\d),(?=\d)")
_QUOTES = re.compile("[\"'‘’“”「」『』<>《》〈〉‹›]")


def normalize(s: str) -> str:
    """비교용으로 표기를 맞춘다: NFKC, 소문자, 퍼센트→%, 숫자 사이 쉼표·공백·따옴표·꺾쇠 제거."""
    s = unicodedata.normalize("NFKC", s).lower().replace("퍼센트", "%")
    s = _COMMA.sub("", s)
    s = _QUOTES.sub("", s)
    return re.sub(r"\s+", "", s)


def numbers(s: str) -> set[str]:
    """글에서 숫자 토큰을 뽑아 쉼표를 지운 값의 집합."""
    return {m.replace(",", "") for m in _NUM.findall(s)}


CODE_FACT, CODE_NUMBER, CODE_EVIDENCE = "수치·이름 불일치", "근거 없는 숫자", "근거 문장 없음"


def check_facts_coded(b: Briefing) -> list[tuple[str, str]]:
    """브리핑의 문제 목록을 (사유 코드, 메시지)로. 빈 목록이면 합격. 코드는 세 가지로 고정이다."""
    src = f"{b.title} {b.given} {b.source}"   # 매체 이름은 기사의 출처라 근거로 본다(평가셋 오탐, 2026-12-21)
    nsrc, problems = normalize(src), []   # (코드, 메시지)
    for fact in b.facts:
        if normalize(fact) in nsrc:
            continue
        msg = f"근거에 '{fact}'가 없음"
        if _NUM.search(fact):
            found = list(dict.fromkeys(re.sub(r"\s+", "", m) for m in _SRC_NUM.findall(src)))[:3]   # 같은 값은 한 번만
            if found:
                msg += f" (근거의 수치: {', '.join(found)})"
        problems.append((CODE_FACT, msg))
    src_nums = numbers(src)
    seen: set[str] = set()
    for n in sorted(numbers(f"{b.headline} {b.summary} {b.why}")):
        if n not in src_nums and n not in seen:
            seen.add(n)
            problems.append((CODE_NUMBER, f"'{n}'이(가) 근거에 없는 숫자"))
    ngiven = normalize(b.given)
    for sent in b.evidence:
        if normalize(sent) not in ngiven:
            problems.append((CODE_EVIDENCE, f"근거 문장이 받은 요약에 없음: '{sent[:30]}'"))
    return problems


def check_facts(b: Briefing) -> list[str]:
    """브리핑의 문제 메시지 목록. 빈 목록이면 합격."""
    return [m for _, m in check_facts_coded(b)]
