"""LangGraph가 노드 사이에 주고받는 State 정의.

하는 일
1. BriefState(TypedDict)와 리듀서를 정의한다. 이어 붙이는 칸은 drafted, log, security_events뿐이다.
2. 초기값 helper(initial_state)를 둔다. 노드 로직은 두지 않는다.

근거: docs/02-enterprise-architecture.md 3.3 · D-0001

이력
2026-12-18  eple  처음 작성 — State 정의
2026-12-18  eple  card_news 칸 추가 (D-0012)
2026-12-21  eple  scored 칸 추가(이어 붙이지 않고 바꿔 씀) (D-0015)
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
        "card_news": None,
        "log": [],
        "security_events": [],
    }
