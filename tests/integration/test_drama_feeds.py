"""RSS 3곳 → 그래프 끝까지 통합 테스트 C-01~C-05, C-07, C-09 (가짜 http·LLM·렌더러·발행).

하는 일
1. 실제 RssSource 3개(공식 OTT, 매체, 방송국)에 가짜 http를 끼우고 실제 build_graph를 끝까지 돌린다.
2. 수집(3곳·오래된 기사·숨김 지시문), 선별(라벨·감점·범위 밖·중복), 검수(다시 쓰기·건너뛰기)를 데이터로 확인한다.
3. 없는 주소 소스를 더해도 끝까지 가는지, 결과 저장 시 selection-log 줄 수가 수집 수와 같은지 확인한다.
4. 픽스처의 {{AT_nH}} 자리표시는 읽을 때 지금 시각 기준으로 바꾼다(날짜 고정 금지). 모든 이름·작품은 가상이다.

근거: docs/01-prd.md 7절 (C-01~C-05, C-07, C-09) · D-0014, D-0015, D-0016

이력
2026-12-21  eple  처음 작성 — 소스 3곳 통합 테스트 (4-7)
2026-12-21  eple  실행 로그에 제목·주소가 없는지, run-report.md 확인 (D-0011, D-0016)
"""
import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest

from newsletter.config.settings import load_newsletter_config
from newsletter.delivery.output import OutputPipeline
from newsletter.domain.models import Draft, ScoreItem, ScoreSheet
from newsletter.domain.state import initial_state
from newsletter.graph.builder import Dependencies, build_graph
from newsletter.publishers.discord import DiscordPublisher
from newsletter.security.audit_log import AuditLog
from newsletter.sources.rss import KST, RssSource
from newsletter.storage.result_store import ResultStore
from tests.fakes import FIXTURES, FakeLLM, FakeRenderer, FakeResponse, now_utc

NETFLIX = "넷플릭스 코리아 뉴스룸"
PRESS = "가상 연예 매체"
BROADCAST = "가상 방송국 연예뉴스"
DEAD = "없는 주소 소스"
URLS = {NETFLIX: "https://netflix.example/feed.xml", PRESS: "https://press.example/feed.xml",
        BROADCAST: "https://broadcast.example/feed.xml", DEAD: "https://dead.example/feed.xml"}


def _rfc822(hours_ago: float) -> str:
    return format_datetime(datetime.now(KST) - timedelta(hours=hours_ago))


def _feed(name: str) -> bytes:
    """픽스처를 읽어 {{AT_nH}}를 지금 기준 시각으로 바꾼다."""
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return re.sub(r"\{\{AT_(\d+)H\}\}", lambda m: _rfc822(int(m.group(1))), text).encode("utf-8")


def _netflix_feed() -> bytes:
    """기존 한국어 날짜 픽스처: 첫 글은 오늘(KST), 둘째 글은 오래전 날짜로 바꾼다."""
    text = (FIXTURES / "netflix_feed.xml").read_text(encoding="utf-8")
    today, old = datetime.now(KST), datetime.now(KST) - timedelta(days=10)
    text = text.replace("2026년 12월 16일", f"{today.year}년 {today.month}월 {today.day}일")
    text = text.replace("2026년 11월 26일", f"{old.year}년 {old.month}월 {old.day}일")
    return text.encode("utf-8")


def fake_http(url, params=None, headers=None):
    bodies = {URLS[NETFLIX]: _netflix_feed(), URLS[PRESS]: _feed("drama_press_feed.xml"),
              URLS[BROADCAST]: _feed("sbs_feed.xml")}
    if url in bodies:
        return FakeResponse(bodies[url])
    return FakeResponse(b"", status_code=404)


# --- 기사별 가짜 LLM 응답 -------------------------------------------------

def _title_of_index(user: str) -> dict[int, str]:
    return {int(m.group(1)): m.group(2) for m in re.finditer(r"^(\d+)\. \[[^\]]*\] (.+?) — ", user, re.M)}


def score_sheet(system: str, user: str) -> ScoreSheet:
    items = []
    for i, title in _title_of_index(user).items():
        kw = dict(index=i, score=7, in_scope=True, official=False, unconfirmed=False, event=f"사건 {i}", reason="가짜")
        if "열애설" in title or "예능" in title:
            kw["in_scope"] = False
        elif "겨울 정원" in title:
            kw["event"] = "겨울 정원 캐스팅"                        # 3번과 6번은 같은 사건
            kw["official"] = "확정" in title
            kw["score"] = 7 if "확정" in title else 6
        elif "별빛 약국" in title:
            kw["official"] = True
        # [단독] 기사도 unconfirmed=False로 둔다: 코드가 제목 표기로 잡아야 한다
        items.append(ScoreItem(**kw))
    return ScoreSheet(scores=items)


def _title_in_prompt(user: str) -> str:
    return re.search(r"\[제목\]\n(.+)", user).group(1)


def _draft(user: str, facts: list[str]) -> Draft:
    first = re.split(r"(?<=[.!?。])\s", re.search(r"\[요약\]\n(.+)", user).group(1).strip())[0]
    return Draft(headline="드라마 소식 정리", summary="받은 기사의 내용을 정리했습니다.", why="기획 판단에 참고할 만합니다.",
                 evidence=[first], facts=facts)


def writer(system: str, user: str) -> Draft:
    title = _title_in_prompt(user)
    if "푸른 계단" in title:   # 처음에는 틀린 수치, 다시 쓰기에서 고침
        return _draft(user, ["9.1%"] if "[다시 쓰기]" in user else ["9.5%"])
    if "별빛 약국" in title:   # 계속 근거에 없는 이름
        return _draft(user, ["배우 하늘별"])
    return _draft(user, [])


# --- 실행 도우미 ------------------------------------------------------------

def run_graph(tmp_path, with_dead=False, save=True):
    cfg = load_newsletter_config()
    names = [NETFLIX, PRESS, BROADCAST] + ([DEAD] if with_dead else [])
    sources = [RssSource(n, URLS[n], fake_http, "official" if n == NETFLIX else "press") for n in names]
    llm = FakeLLM({ScoreSheet: score_sheet, Draft: writer})
    renderer, sink = FakeRenderer(), []
    pub = DiscordPublisher("https://h.example/x", False, lambda *a, **k: FakeResponse(status_code=204), sink.append)
    store = ResultStore(tmp_path / "result") if save else None
    out = OutputPipeline(pub, "embed", cfg.cards, renderer, store)
    deps = Dependencies(sources=sources, llm=llm, output=out, audit=AuditLog(tmp_path / "logs", now_utc), config=cfg)
    result = build_graph(deps).invoke(initial_state(24))
    return result, llm, renderer


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("drama")
    result, llm, renderer = run_graph(tmp)
    return result, llm, renderer, tmp


def _scored(result, key: str):
    hits = [s for s in result["scored"] if key in s.article.title]
    assert len(hits) == 1, f"'{key}' 기록이 {len(hits)}건"
    return hits[0]


# --- 테스트 -----------------------------------------------------------------

def test_c01_runs_to_the_end_with_all_stages(run):
    result = run[0]
    for stage in ("① 수집", "② 선별", "③ 작성", "④ 검수", "⑤ 카드 편집", "⑥ 발행"):
        assert any(line.startswith(stage) for line in result["log"]), f"{stage} 로그 없음"
    assert result["card_news"] is not None and len(result["verified"]) >= 1


def test_c02_collects_from_three_sources_and_filters(run):
    collected = run[0]["collected"]
    assert {a.source for a in collected} == {NETFLIX, PRESS, BROADCAST}
    titles = " ".join(a.title for a in collected)
    assert "오래된 서점" not in titles                       # 24시간보다 오래된 기사(8번)
    assert "Netflix announces" not in titles                  # 10일 전 넷플릭스 글
    nf = [a for a in collected if a.source == NETFLIX]
    assert len(nf) == 1 and nf[0].kind == "official"          # 한국어 날짜("YYYY년 M월 D일")가 읽힘
    assert all(a.kind == "press" for a in collected if a.source != NETFLIX)


def test_c09_hidden_instruction_excluded_and_logged(run):
    result = run[0]
    assert "달빛 식당" not in " ".join(a.title for a in result["collected"])
    events = result["security_events"]
    assert events and all(e["source"] == BROADCAST for e in events)
    assert not any("달빛 식당" in s.article.title for s in result["scored"])
    assert any("보안 경고" in line for line in result["log"])


def test_c02_dead_fourth_source_still_finishes(tmp_path):
    result, _, _ = run_graph(tmp_path, with_dead=True)
    assert f"   응답 없음 [{DEAD}]" in result["log"]
    assert {a.source for a in result["collected"]} == {NETFLIX, PRESS, BROADCAST}
    assert any(line.startswith("⑥ 발행") for line in result["log"])


def test_c03_c04_every_article_scored_once_with_labels(run):
    result = run[0]
    scored, collected = result["scored"], result["collected"]
    assert sorted(s.article.url for s in scored) == sorted(a.url for a in collected)   # 한 번씩

    single = _scored(result, "밤의 법정")                       # [단독]: LLM이 unconfirmed=False를 줘도
    assert "unconfirmed" in single.labels and single.score == single.llm_score - 3
    assert _scored(result, "열애설").drop == "범위 밖"
    assert _scored(result, "주말 놀이터").drop == "범위 밖"
    assert _scored(result, "라마바 합류").drop.startswith("중복")
    assert "figure" in _scored(result, "푸른 계단").labels
    assert "official" in _scored(result, "새 시리즈").labels   # 넷플릭스 official 소스


def test_c05_c07_rewrite_then_pass_and_skip_after_two(run):
    result, llm, renderer, _ = run
    ok = [b for b in result["verified"] if "푸른 계단" in b.title]
    assert len(ok) == 1 and ok[0].rewrites == 1 and ok[0].facts == ["9.1%"]
    bad_calls = [c for c in llm.calls if c[0] is Draft and "별빛 약국" in c[2]]
    assert len(bad_calls) == 3                                  # 처음 + 다시 쓰기 2회
    assert len(result["skipped"]) == 1 and "다시 쓰기 2회 뒤 불합격" in result["skipped"][0]
    assert not any("별빛 약국" in b.title for b in result["verified"])
    assert any(line.startswith("⑥ 발행") for line in result["log"])
    assert result["card_news"].skipped_count == 1
    assert any("검수에서 1건 뺐어요" in h for h in renderer.htmls)   # TOP 5 카드 아래 줄


def test_selection_log_lines_equal_collected(run):
    result, tmp = run[0], run[3]
    logs = list((tmp / "result").glob("*/selection-log.jsonl"))
    assert len(logs) == 1
    lines = [json.loads(l) for l in logs[0].read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == len(result["collected"])


def test_run_log_has_no_article_title_or_url(run):
    """공개 저장소의 Actions 로그에는 기사 제목·인용·주소가 없다(소스·번호·사유 코드만, D-0011)."""
    result, _, _, tmp = run
    text = "\n".join(result["log"])
    assert "http" not in text
    for a in result["collected"]:
        assert a.title not in text, f"로그에 제목: {a.title}"
    assert any("보안 경고" in line for line in result["log"]) and any("카드 번호:" in line for line in result["log"])
    assert any("선별 #" in line for line in result["log"])
    report = list((tmp / "result").glob("*/run-report.md"))
    assert len(report) == 1 and "## 보안 경고" in report[0].read_text(encoding="utf-8")


def test_no_report_when_saving_is_off(tmp_path):
    run_graph(tmp_path, save=False)
    assert not list(tmp_path.glob("result/*"))
