"""③ 작성 노드: 기사 한 건의 받은 요약으로 headline / summary / why 세 칸을 쓴다.

하는 일
1. 받은 요약이 min_summary자 미만이면 쓰지 않고 로그를 남긴다.
2. 세 칸의 한글 비율이 낮으면 한 번만 다시 요청하고, 그래도 낮으면 제외한다. LLM 오류도 그 기사만 제외한다.
3. 받은 요약은 검수용으로 given에 따로 남긴다. 기사별 동시 실행(Send)은 builder가 정한다.

근거: docs/01-prd.md 5절 ③ · D-0006, D-0009

이력
2026-12-18  eple  처음 작성 — 작성 노드
2026-12-20  eple  인증 실패(LLMAuthError)는 건너뛰지 않고 그대로 올림
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

from typing import TypedDict

from newsletter.domain.models import Article, Briefing, Draft
from newsletter.llm.base import LLMClient, LLMAuthError, LLMError
from newsletter.llm.korean import is_korean
from newsletter.prompts.write import WRITER, write_user


class ReportIn(TypedDict):
    item: Article
    rank: int


def make_report(llm: LLMClient, min_summary: int):
    """report 노드를 만든다. 올리는 오류: LLMAuthError(그대로). 그 밖의 LLMError는 기사 단위로 건너뛰거나 대체한다."""
    def report(state: ReportIn) -> dict:
        it, rank = state["item"], state["rank"]
        given = it.summary
        if len(given) < min_summary:
            return {"drafted": [], "log": [f"③ 작성   {it.source} · 제외 (요약 {len(given)}자)"]}
        retried = False
        for attempt in range(2):
            try:
                d = llm.structured(WRITER, write_user(it.title, given, it.source, retry=attempt == 1), Draft)
            except LLMAuthError:
                raise  # 키 문제는 건너뛰지 않고 바로 멈춘다
            except LLMError as e:
                return {"drafted": [], "log": [f"③ 작성   {it.source} · 제외 (LLM 오류: {e})"]}
            if is_korean(f"{d.headline} {d.summary} {d.why}"):
                b = Briefing(**{**it.model_dump(), "given": given, "rank": rank, **d.model_dump()})
                note = " · 한국어 재요청" if retried else ""
                return {"drafted": [b], "log": [f"③ 작성   {it.source} · 요약 {len(given)}자{note}"]}
            retried = True
        return {"drafted": [], "log": [f"③ 작성   {it.source} · 제외 (한국어 아님, 재요청 후에도)"]}

    return report
