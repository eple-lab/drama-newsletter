"""StateGraph를 조립한다: 노드에 의존성을 넣고, 조건 분기와 Send를 정한다.

하는 일
1. Dependencies(소스·LLM·발행 파이프라인·보안 로그·설정)로 여섯 노드를 만들어 그래프에 잇는다.
2. select 뒤에서 기사마다 report를 Send로 동시에 띄우고, 고른 기사가 0건이면 card_edit로 바로 간다(빈 날 카드).
   verify 뒤에서는 다시 쓸 기사가 있으면 원래 기사(picked)로 report를 다시 띄우고, 없으면 card_edit로 간다.
3. 노드마다 소요 시간을 첫 로그 줄에 붙인다. 노드의 업무 로직은 두지 않는다.
4. run_graph는 recursion_limit을 max_rewrites에 맞춰 명시해 실행한다(다시 쓰기 고리의 마지막 안전장치).

근거: docs/02-enterprise-architecture.md 2.2, 2.5 · D-0001, D-0002, D-0016

이력
2026-12-18  eple  처음 작성 — 그래프 조립
2026-12-18  eple  ⑤ 카드 편집 노드 추가, 0건 분기는 card_edit로, 발행기는 OutputPipeline으로 (D-0011, D-0012)
2026-12-21  eple  select에 min_score·rules를 넘김, pass 삭제 (D-0015)
2026-12-21  eple  verify 뒤 조건 분기(다시 쓰기 고리), make_verify에 max_rewrites (D-0016)
2026-12-21  eple  recursion_limit 명시(run_graph) — 폭주 방지를 기본값 25에 맡기지 않음 (D-0016)
"""
from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from newsletter.config.settings import NewsletterConfig
from newsletter.domain.state import BriefState, initial_state
from newsletter.llm.base import LLMClient
from newsletter.delivery.output import OutputPipeline
from newsletter.nodes.card_edit import make_card_edit
from newsletter.nodes.collect import make_collect
from newsletter.nodes.publish import make_publish
from newsletter.nodes.report import ReportIn, make_report
from newsletter.nodes.select import make_select
from newsletter.nodes.verify import make_verify
from newsletter.security.audit_log import AuditLog
from newsletter.sources.base import Source


@dataclass
class Dependencies:
    sources: Sequence[Source]
    llm: LLMClient
    output: OutputPipeline
    audit: AuditLog
    config: NewsletterConfig


def _timed(fn: Callable[[BriefState], dict]) -> Callable[[BriefState], dict]:
    """첫 로그 줄 끝에 소요 시간을 붙인다."""

    def wrapped(state: BriefState) -> dict:
        t0 = time.perf_counter()
        out = fn(state)
        if out.get("log"):
            out["log"][0] += f" · {time.perf_counter() - t0:.1f}초"
        return out

    return wrapped


def fan_report(state: BriefState):
    """select 뒤에서 어디로 갈지 정한다. 고른 기사가 없으면 바로 card_edit."""
    if not state["picked"]:
        return "card_edit"
    return [Send("report", {"item": it, "rank": i}) for i, it in enumerate(state["picked"])]


def route_after_verify(state: BriefState):
    """verify 뒤: 다시 쓸 기사가 없으면 card_edit. 있으면 picked의 원래 기사로 report를 다시 띄운다(못 찾으면 보내지 않음)."""
    by_url = {a.url: a for a in state["picked"]}
    sends = [Send("report", {"item": by_url[r["url"]], "rank": r["rank"], "feedback": r["feedback"], "rewrites": r["rewrites"]})
             for r in state.get("rewrite") or [] if r["url"] in by_url]
    return sends or "card_edit"


def build_graph(deps: Dependencies):
    cfg = deps.config
    g = StateGraph(BriefState)
    g.add_node("collect", _timed(make_collect(deps.sources, deps.audit)))
    g.add_node("select", _timed(make_select(deps.llm, cfg.criteria, cfg.batch, cfg.target, cfg.min_score, cfg.rules)))
    g.add_node("report", make_report(deps.llm, cfg.min_summary), input_schema=ReportIn)
    g.add_node("verify", _timed(make_verify(deps.llm, cfg.max_rewrites)))
    g.add_node("card_edit", _timed(make_card_edit(deps.llm, cfg.cards)))
    g.add_node("publish", _timed(make_publish(deps.output, deps.llm.provider, deps.llm.model)))
    g.add_edge(START, "collect")
    g.add_edge("collect", "select")
    g.add_conditional_edges("select", fan_report, ["report", "card_edit"])
    g.add_edge("report", "verify")
    g.add_conditional_edges("verify", route_after_verify, ["report", "card_edit"])
    g.add_edge("card_edit", "publish")
    g.add_edge("publish", END)
    return g.compile()


def recursion_limit(max_rewrites: int) -> int:
    """그래프가 밟을 수 있는 최대 단계 수.

    가장 긴 정상 경로는 collect, select, (report, verify) x (max_rewrites + 1), card_edit, publish다.
    다시 쓰기는 verify가 횟수를 세어 멈추고, 이 한도는 그 셈이 틀렸을 때의 마지막 안전장치라 여유 4단계만 둔다.
    """
    return 2 + 2 * (max_rewrites + 1) + 2 + 4


def run_graph(deps: Dependencies, hours: int) -> dict:
    """그래프를 recursion_limit을 명시해 실행한다. 올리는 오류: 노드가 올리는 오류, GraphRecursionError(한도 초과)."""
    limit = recursion_limit(deps.config.max_rewrites)
    return build_graph(deps).invoke(initial_state(hours), config={"recursion_limit": limit})
