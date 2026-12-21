"""그래프 폭주 방지(recursion_limit) 테스트.

하는 일
1. recursion_limit이 max_rewrites에 맞춰 계산되고, 가장 긴 정상 경로(다시 쓰기 최대 3회)보다 크다는 것을 확인한다.
2. 늘 틀리는 기사가 있어도 run_graph가 한도 안에서 끝나는지 확인한다.
3. 한도를 일부러 작게 주면 LangGraph가 GraphRecursionError로 멈추는지 확인한다(고리가 끝나지 않을 때의 마지막 안전장치).

근거: docs/02-enterprise-architecture.md · D-0016

이력
2026-12-21  eple  처음 작성 — recursion_limit 명시
"""
import dataclasses

import pytest
from langgraph.errors import GraphRecursionError

from newsletter.config.settings import load_newsletter_config
from newsletter.delivery.output import OutputPipeline
from newsletter.domain.models import Draft
from newsletter.domain.state import initial_state
from newsletter.graph.builder import Dependencies, build_graph, recursion_limit, run_graph
from newsletter.publishers.discord import DiscordPublisher
from newsletter.security.audit_log import AuditLog
from tests.fakes import FakeLLM, FakeResponse, FakeSource, now_utc, raw

GIVEN = ("드라마 시청률이 7.9%를 기록했습니다. 방송 시작 이후 가장 높은 수치이며 "
         "시청자 반응도 이어지고 있습니다. 제작진은 다음 회차 준비에 들어갔습니다.")   # 요약 하한(60자)을 넘게


def _always_wrong(system, user):
    # 근거는 7.9%인데 늘 9.5%로 쓴다 → 코드 대조에서 매번 떨어진다
    return Draft(headline="시청률 상승", summary="시청률 9.5%를 기록했습니다.", why="화제성이 이어집니다.",
                 evidence=["드라마 시청률이 7.9%를 기록했습니다."], facts=["9.5%"])


def _deps(tmp_path, max_rewrites):
    cfg = dataclasses.replace(load_newsletter_config(), max_rewrites=max_rewrites)
    out = OutputPipeline(DiscordPublisher("https://h.example/x", True, lambda *a, **k: FakeResponse(status_code=204), [].append),
                         "embed", cfg.cards)
    items = [raw(1, "A", summary=GIVEN, title="드라마 1")]
    return Dependencies(sources=[FakeSource("A", items)], llm=FakeLLM({Draft: _always_wrong}), output=out,
                        audit=AuditLog(tmp_path, now_utc), config=cfg)


def test_limit_follows_max_rewrites():
    # 가장 긴 정상 경로: collect, select, (report, verify) x (max_rewrites + 1), card_edit, publish
    for n in range(0, 4):
        longest = 2 + 2 * (n + 1) + 2
        assert recursion_limit(n) > longest
    assert recursion_limit(3) > recursion_limit(2)


@pytest.mark.parametrize("max_rewrites", [0, 2, 3])
def test_always_wrong_finishes_within_limit(tmp_path, max_rewrites):
    result = run_graph(_deps(tmp_path, max_rewrites), 24)
    assert len(result["skipped"]) == 1 and result["verified"] == []
    assert any("⑥" in line for line in result["log"])   # 발행까지 갔다


def test_too_small_limit_stops_graph(tmp_path):
    # 한도가 고리보다 작으면 LangGraph가 멈춘다: 고리가 끝나지 않는 버그가 생겨도 무한히 돌지 않는다
    with pytest.raises(GraphRecursionError):
        build_graph(_deps(tmp_path, 3)).invoke(initial_state(24), config={"recursion_limit": 5})
