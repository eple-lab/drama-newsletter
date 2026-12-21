"""③ 작성 노드: 기사 한 건의 받은 요약으로 headline / summary / why 세 칸과 근거(evidence)·수치와 이름(facts)을 쓴다.

하는 일
1. 받은 요약이 min_summary자 미만이면 쓰지 않고 로그를 남긴다.
2. 세 칸의 한글 비율이 낮으면 한 번만 다시 요청하고, 그래도 낮으면 제외한다(facts는 영어 작품명이 있어 검사하지 않는다). LLM 오류도 그 기사만 제외한다.
3. 근거 문장(evidence)이 비면 검수할 수 없어 제외한다. 라벨과 검수 불합격 이유(feedback)를 프롬프트에 넘긴다.
4. 받은 요약은 검수용으로 given에 따로 남긴다. 기사별 동시 실행(Send)은 builder가 정한다.

근거: docs/01-prd.md 5절 ③ · D-0006, D-0009, D-0016

이력
2026-12-18  eple  처음 작성 — 작성 노드
2026-12-20  eple  인증 실패(LLMAuthError)는 건너뛰지 않고 그대로 올림
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  evidence·facts·rewrites, 라벨·feedback 전달, 근거 없는 글 제외 (D-0016)
"""
from __future__ import annotations

from typing import NotRequired, TypedDict

from newsletter.domain.models import Article, Briefing, Draft
from newsletter.llm.base import LLMClient, LLMAuthError, LLMError
from newsletter.llm.korean import is_korean
from newsletter.prompts.write import WRITER, write_user


class ReportIn(TypedDict):
    item: Article
    rank: int
    feedback: NotRequired[list[str]]  # 검수 불합격 이유(다시 쓰기일 때)
    rewrites: NotRequired[int]  # 다시 쓰기 회차(처음은 0)


def make_report(llm: LLMClient, min_summary: int):
    """report 노드를 만든다. 올리는 오류: LLMAuthError(그대로). 그 밖의 LLMError는 기사 단위로 건너뛰거나 대체한다."""
    def report(state: ReportIn) -> dict:
        it, rank = state["item"], state["rank"]
        given = it.summary
        if len(given) < min_summary:
            return {"drafted": [], "log": [f"③ 작성   {it.source} · 선별 #{rank + 1} · 제외 (요약 {len(given)}자)"]}
        feedback, rewrites = state.get("feedback") or [], state.get("rewrites") or 0
        again = f" · 다시 쓰기 {rewrites}회차" if rewrites else ""
        retried = False
        for attempt in range(2):
            try:
                d = llm.structured(WRITER, write_user(it.title, given, it.source, it.labels, feedback, retry=attempt == 1), Draft)
            except LLMAuthError:
                raise  # 키 문제는 건너뛰지 않고 바로 멈춘다
            except LLMError as e:
                return {"drafted": [], "log": [f"③ 작성   {it.source} · 선별 #{rank + 1} · 제외 (LLM 오류: {e})"]}
            if is_korean(f"{d.headline} {d.summary} {d.why}"):
                if not any(e.strip() for e in d.evidence):
                    return {"drafted": [], "log": [f"③ 작성   {it.source} · 선별 #{rank + 1} · 제외 (근거 문장 없음){again}"]}
                b = Briefing(**{**it.model_dump(), "given": given, "rank": rank, "rewrites": rewrites, **d.model_dump()})
                note = " · 한국어 재요청" if retried else ""
                return {"drafted": [b], "log": [f"③ 작성   {it.source} · 선별 #{rank + 1} · 요약 {len(given)}자{note}{again}"]}
            retried = True
        return {"drafted": [], "log": [f"③ 작성   {it.source} · 선별 #{rank + 1} · 제외 (한국어 아님, 재요청 후에도)"]}

    return report
