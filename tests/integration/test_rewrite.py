"""다시 쓰기 고리 통합 테스트 C-07 (verify → report → verify).

하는 일
1. 첫 초안은 틀린 수치, 다시 쓰기 초안은 맞는 수치일 때 통과하고 rewrites == 1이며 프롬프트에 불합격 이유가 들어가는지 확인한다.
2. 늘 틀리는 기사는 다시 쓰기 2회 뒤 건너뛰고 나머지로 발행까지 끝나는지, max_rewrites=0이면 바로 건너뛰는지 확인한다.
3. 다시 쓰는 차례에 작성이 LLMError로 실패해도 그래프가 끝까지 가는지 확인한다.

근거: docs/01-prd.md 7절 C-07 · D-0016

이력
2026-12-21  eple  처음 작성 — 다시 쓰기 고리 테스트 (D-0016)
"""
import dataclasses
import re

from newsletter.config.settings import load_newsletter_config
from newsletter.delivery.output import OutputPipeline
from newsletter.domain.models import Draft
from newsletter.domain.state import initial_state
from newsletter.graph.builder import Dependencies, build_graph
from newsletter.llm.base import LLMError
from newsletter.publishers.discord import DiscordPublisher
from newsletter.security.audit_log import AuditLog
from tests.fakes import FakeLLM, FakeResponse, FakeSource, now_utc, raw

GIVEN = "tvN 드라마 시청률이 7.9%를 기록했습니다. 방송 시작 이후 가장 높은 수치이며 시청자 반응이 이어지고 있습니다 {tag}"


def _article(i: int, bad: bool = False):
    return raw(i, "A", summary=GIVEN.format(tag="불량" if bad else "정상") + f" {i}", title=f"드라마 {i}")


def _draft(user: str, facts: list[str]) -> Draft:
    first = re.search(r"\[요약\]\n(.+)", user).group(1).split(". ")[0] + "."
    return Draft(headline="시청률 상승", summary="시청률 7.9%를 기록했습니다.", why="화제성이 이어집니다.",
                 evidence=[first], facts=facts)


def _run(tmp_path, llm, items, max_rewrites=2):
    cfg = dataclasses.replace(load_newsletter_config(), max_rewrites=max_rewrites)
    sink = []
    out = OutputPipeline(DiscordPublisher("https://h.example/x", True, lambda *a, **k: FakeResponse(status_code=204), sink.append),
                         "embed", cfg.cards)
    deps = Dependencies(sources=[FakeSource("A", items)], llm=llm, output=out, audit=AuditLog(tmp_path, now_utc), config=cfg)
    return build_graph(deps).invoke(initial_state(24))


def test_c07a_rewrite_with_feedback_then_pass(tmp_path):
    def writer(system, user):
        return _draft(user, ["7.9%"] if "[다시 쓰기]" in user else ["9.5%"])

    llm = FakeLLM({Draft: writer})
    result = _run(tmp_path, llm, [_article(1)])
    assert len(result["verified"]) == 1 and result["verified"][0].rewrites == 1
    drafts = [c for c in llm.calls if c[0] is Draft]
    assert len(drafts) == 2 and "[다시 쓰기]" not in drafts[0][2]
    assert "9.5%" in drafts[1][2] and "7.9%" in drafts[1][2]  # 이전 불합격 이유
    assert any("④ 검수 1차" in l for l in result["log"]) and any("④ 검수 2차" in l for l in result["log"])
    assert any("다시 쓰기 1회차" in l for l in result["log"]) and result["skipped"] == []


def test_c07b_always_wrong_skipped_others_published(tmp_path):
    def writer(system, user):
        return _draft(user, ["9.5%"] if "불량" in user else ["7.9%"])

    llm = FakeLLM({Draft: writer})
    result = _run(tmp_path, llm, [_article(1), _article(2, bad=True)])
    bad_calls = [c for c in llm.calls if c[0] is Draft and "불량" in c[2]]
    assert len(bad_calls) == 3  # 처음 + 다시 쓰기 2회
    assert len(result["verified"]) == 1 and len(result["skipped"]) == 1
    assert "다시 쓰기 2회 뒤 불합격" in result["skipped"][0]
    assert any("⑤" in l for l in result["log"]) and any("⑥" in l for l in result["log"])
    assert result["card_news"] is not None and len(result["card_news"].items) == 1


def test_zero_max_rewrites_skips_without_rewrite(tmp_path):
    llm = FakeLLM({Draft: lambda s, u: _draft(u, ["9.5%"])})
    result = _run(tmp_path, llm, [_article(1)], max_rewrites=0)
    assert llm.count(Draft) == 1 and result["verified"] == [] and len(result["skipped"]) == 1
    assert any("⑥" in l for l in result["log"])


def test_rewrite_report_failure_still_finishes(tmp_path):
    state = {"n": 0}

    def writer(system, user):
        if "[다시 쓰기]" in user:
            return LLMError("실패")
        return _draft(user, ["9.5%"])

    llm = FakeLLM({Draft: writer})
    result = _run(tmp_path, llm, [_article(1), _article(2)])
    assert result["verified"] == [] and any("⑥" in l for l in result["log"])
    assert any("④ 검수 2차" in l for l in result["log"])
