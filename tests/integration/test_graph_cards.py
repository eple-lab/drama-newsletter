"""카드뉴스 그래프 통합 테스트: 가짜 LLM·가짜 렌더러·가짜 전송으로 ⑤ 카드 편집 → ⑥ 발행을 돌린다.

하는 일
1. 기사 0건 분기가 카드 편집을 거쳐 발행(표지+마무리 카드)으로 가는지 확인한다.
2. cards 방식은 PNG 8장을 한 통으로 보내고 result/ 폴더에 저장하는지, embed 방식은 예전 그대로인지 확인한다.
3. 저장을 끄면(store 없음) result/가 만들어지지 않고, dry-run에서도 저장되는지 확인한다.

근거: docs/05-test-strategy.md · D-0011/D-0012

이력
2026-12-18  eple  처음 작성 — 카드뉴스 통합 테스트
2026-12-21  eple  run-report.md 파일 이름이 목록에 들어감 (D-0016)
"""
from datetime import datetime, timezone

from newsletter.config.settings import load_newsletter_config
from newsletter.delivery.output import OutputPipeline
from newsletter.domain.models import CardEdit
from newsletter.domain.state import initial_state
from newsletter.graph.builder import Dependencies, build_graph
from newsletter.publishers.discord import DiscordPublisher
from newsletter.publishers.discord_cards import DiscordCardsPublisher
from newsletter.security.audit_log import AuditLog
from newsletter.storage.result_store import ResultStore
from tests.fakes import FakeLLM, FakeRenderer, FakeResponse, FakeSource, now_utc, raw

NOW = datetime(2026, 12, 18, 6, 41, tzinfo=timezone.utc)


class Sink:
    def __init__(self):
        self.calls, self.out = [], []

    def post(self, url, data=None, files=None, json=None, timeout=0):
        self.calls.append((data, files, json))
        return FakeResponse(status_code=200)


def _run(tmp_path, sources, style="cards", dry_run=False, save=True, llm=None, renderer=None):
    cfg = load_newsletter_config()
    sink, llm, renderer = Sink(), llm or FakeLLM(), renderer or FakeRenderer()
    pub_cls = DiscordCardsPublisher if style == "cards" else DiscordPublisher
    pub = pub_cls("https://h.example/x", dry_run, sink.post, sink.out.append)
    store = ResultStore(tmp_path / "result") if save else None
    out = OutputPipeline(pub, style, cfg.cards, renderer, store)
    # publish 노드의 now를 고정하려고 builder 대신 노드를 직접 쓰지 않고, 폴더 이름은 접두어만 확인한다
    deps = Dependencies(sources=sources, llm=llm, output=out, audit=AuditLog(tmp_path, now_utc), config=cfg)
    return build_graph(deps).invoke(initial_state(24)), sink, llm, renderer


def test_zero_picked_goes_through_card_edit_to_publish(tmp_path):
    result, sink, llm, rend = _run(tmp_path, [FakeSource("a", error=RuntimeError())])
    assert llm.count(CardEdit) == 0 and result["card_news"].items == []
    assert any(line.startswith("⑤ 카드 편집") for line in result["log"])
    assert any(line.startswith("⑥ 발행   새 소식 없음") for line in result["log"])
    assert len(rend.htmls) == 2 and "소식이" in rend.htmls[0]
    assert len(sink.calls[0][1]) == 2


def test_cards_style_sends_eight_pngs_and_saves(tmp_path):
    result, sink, llm, rend = _run(tmp_path, [FakeSource("A", [raw(i, "A") for i in range(8)])])
    assert llm.count(CardEdit) == 1 and len(result["verified"]) == 5
    stages = [line[0] for line in result["log"] if line[0] in "①②③④⑤⑥"]
    assert stages[-2:] == ["⑤", "⑥"]
    data, files, _ = sink.calls[0]
    assert len(files) == 8 and "payload_json" in data
    folders = list((tmp_path / "result").iterdir())
    assert len(folders) == 1
    names = sorted(p.name for p in folders[0].iterdir())
    assert names == ["01-cover.png", "02-top5.png", "03-article-01.png", "04-article-02.png", "05-article-03.png",
                     "06-article-04.png", "07-article-05.png", "08-outro.png", "card-news.md", "contents.md", "run-report.md", "selection-log.jsonl"]
    assert any(line.startswith("   결과 저장 result/") for line in result["log"])
    import re
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{4}(-\d{2})?(-\d+)?", folders[0].name)   # 시각 이름(수집 건수가 섞이지 않음). "63" 포함 검사는 16시 36분에 깨졌다


def test_dry_run_still_saves_but_sends_nothing(tmp_path):
    result, sink, _, _ = _run(tmp_path, [FakeSource("A", [raw(i, "A") for i in range(3)])], dry_run=True)
    assert sink.calls == [] and len(list((tmp_path / "result").iterdir())) == 1
    assert any("dry-run" in line for line in result["log"])


def test_no_store_means_no_result_folder_and_cards_still_sent(tmp_path):
    result, sink, _, _ = _run(tmp_path, [FakeSource("A", [raw(i, "A") for i in range(3)])], save=False)
    assert not (tmp_path / "result").exists() and len(sink.calls[0][1]) == 6   # 표지, top5, 기사 3, 마무리
    assert not any("결과 저장" in line for line in result["log"])


def test_embed_style_keeps_old_behaviour_and_skips_rendering(tmp_path):
    result, sink, _, rend = _run(tmp_path, [FakeSource("A", [raw(i, "A") for i in range(3)])], style="embed", save=False)
    assert rend.htmls == [] and sink.calls[0][2]["username"] == "편집실" and len(sink.calls[0][2]["embeds"]) == 4


def test_cards_style_render_failure_stops_before_sending(tmp_path):
    import pytest

    from newsletter.cards.renderer import RenderError
    from newsletter.publishers.base import PublishError
    with pytest.raises(PublishError):
        _run(tmp_path, [FakeSource("A", [raw(1, "A")])], renderer=FakeRenderer(RenderError("실패")))
