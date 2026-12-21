"""LangGraph가 노드 사이에 주고받는 State 정의.

하는 일
1. BriefState(TypedDict)와 리듀서를 정의한다. 이어 붙이는 칸은 drafted, skipped, verify_details, log, security_events뿐이다.
2. 초기값 helper(initial_state)를 둔다. 노드 로직은 두지 않는다.

근거: docs/02-enterprise-architecture.md 3.3 · D-0001, D-0016

이력
2026-12-18  eple  처음 작성 — State 정의
2026-12-18  eple  card_news 칸 추가 (D-0012)
2026-12-21  eple  scored 칸 추가(이어 붙이지 않고 바꿔 씀) (D-0015)
2026-12-21  eple  round·skipped·rewrite 칸 추가 (D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from newsletter.domain.models import Article, Briefing, CardNews, Scored


class BriefState(TypedDict):
    hours: int
    collected: list[Article]
    picked: list[Article]
    scored: list[Scored]
    drafted: Annotated[list[Briefing], operator.add]
    verified: list[Briefing]
    round: int  # 지금 몇 번째 검수인지(처음 0)
    skipped: Annotated[list[str], operator.add]  # 건너뛴 기사 한 줄 요약(소스·선별 번호·사유 코드)
    verify_details: Annotated[list[dict], operator.add]  # 검수한 기사마다 한 건(이유 문장 전부). run-report용
    rewrite: list[dict]  # 다음에 다시 쓸 기사(url, rank, feedback, rewrites). 덮어씀
    card_news: CardNews | None
    log: Annotated[list[str], operator.add]
    security_events: Annotated[list[dict], operator.add]


def initial_state(hours: int) -> BriefState:
    """실행을 시작할 때 넣는 State."""
    return {
        "hours": hours,
        "collected": [],
        "picked": [],
        "scored": [],
        "drafted": [],
        "verified": [],
        "round": 0,
        "skipped": [],
        "verify_details": [],
        "rewrite": [],
        "card_news": None,
        "log": [],
        "security_events": [],
    }
