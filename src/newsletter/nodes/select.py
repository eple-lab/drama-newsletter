"""② 선별 노드: 40건씩 예선, 통과한 글로 본선을 치러 중요한 기사를 고른다.

하는 일
1. 점수 대신 서로 비교해 고른다(예선 묶음당 PASS건, 본선 TARGET건). 목록에 없는 번호는 버리고 부탁한 건수까지만 쓴다.
2. 본선 결과에서 같은 사건(event)은 앞의 것 하나만 남긴다(코드로 한 번 더 막음).
3. 모은 기사가 0건이면 LLM을 부르지 않는다. 예선 묶음이 실패하면 건너뛰고, 본선이 실패하면 오류로 끝낸다.

근거: docs/01-prd.md 5절 ② · D-0008

이력
2026-12-18  eple  처음 작성 — 선별 노드
2026-12-20  eple  인증 실패(LLMAuthError)는 건너뛰지 않고 그대로 올림
2026-12-20  eple  예선이 모두 실패하면 마지막 오류를 메시지에 붙임
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

from collections.abc import Sequence

from newsletter.domain.models import Article, Pick, Shortlist
from newsletter.domain.state import BriefState
from newsletter.llm.base import LLMClient, LLMAuthError, LLMError
from newsletter.prompts.select import select_system, select_user


def ask_picks(llm: LLMClient, criteria: str, items: Sequence[Article], n: int) -> list[tuple[Article, Pick]]:
    """목록을 한 번에 보여 주고 중요한 순서대로 n건을 고르게 한다."""
    out = llm.structured(select_system(criteria, n), select_user(items), Shortlist)
    picked: list[tuple[Article, Pick]] = []
    seen: set[int] = set()
    for p in out.picks:
        if 0 <= p.index < len(items) and p.index not in seen:  # 목록에 없는 번호는 버린다
            seen.add(p.index)
            picked.append((items[p.index], p))
    return picked[:n]


def make_select(llm: LLMClient, criteria: str, batch: int, pass_n: int, target: int):
    """select 노드를 만든다. 올리는 오류: LLMAuthError(그대로), LLMError(예선이 모두 실패하거나 본선 실패)."""
    def select(state: BriefState) -> dict:
        items = state["collected"]
        if not items:
            return {"picked": [], "log": ["② 선별   0건"]}

        log: list[str] = []
        survivors: list[Article] = []
        last_error: LLMError | None = None
        for i in range(0, len(items), batch):
            try:
                survivors += [a for a, _ in ask_picks(llm, criteria, items[i:i + batch], pass_n)]
            except LLMAuthError:
                raise  # 키 문제는 건너뛰지 않고 바로 멈춘다
            except LLMError as e:
                last_error = e
                log.append(f"   예선 묶음 {i // batch + 1} 건너뜀 · {e}")
        if not survivors:
            why = f" (마지막 오류: {last_error})" if last_error else ""
            raise LLMError(f"선별 예선에서 통과한 기사가 없습니다{why}")

        finals = ask_picks(llm, criteria, survivors, target)  # 본선 실패는 실행 실패로 올린다
        picked: list[Article] = []
        events: set[str] = set()
        for art, pick in finals:
            key = pick.event.strip().lower()
            if key and key in events:
                log.append(f"   같은 사건 제외 · {art.title[:40]}")
                continue
            events.add(key)
            picked.append(art)
        picked = picked[:target]
        return {"picked": picked,
                "log": [f"② 선별   {len(items)} → 예선 {len(survivors)} → {len(picked)}건"] + log}

    return select
