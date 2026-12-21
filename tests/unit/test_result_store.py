"""결과 저장 단위 테스트.

하는 일
1. 폴더 이름(KST YYYY-MM-DD-HHMM)과 같은 분 충돌 시 -초 붙이기를 확인한다.
2. contents.md는 줄이지 않은 본문 전체, card-news.md는 줄인 글만 담는지, PNG가 번호대로 복사되는지 확인한다.
3. SAVE_RESULTS=0, GitHub Actions에서는 저장하지 않는 설정 판단을 확인한다.

근거: docs/05-test-strategy.md · D-0011

이력
2026-12-18  eple  처음 작성 — 결과 저장 테스트
"""
from datetime import datetime, timezone

from newsletter.config.settings import load_settings
from newsletter.domain.models import CardItem, CardNews, RenderedCard, RunInfo
from newsletter.storage.result_store import ResultStore
from tests.fakes import briefing, tiny_png

NOW = datetime(2026, 12, 18, 6, 41, 30, tzinfo=timezone.utc)      # KST 15:41:30
INFO = RunInfo(provider="fake", model="fake-1", security_warnings=1, security_details=["[S] display:none · 숨김 문장"])
FULL = "아주 긴 본문 요약입니다. " * 20


def _save(store, tmp_path, now=NOW, cards=2):
    b = briefing(1, summary=FULL, headline="전체 헤드라인", why="전체 이유입니다.")
    news = CardNews(cover_title="표지", cover_subtitle="부제", hashtags=["a", "b", "c"], collected_count=9,
                    items=[CardItem(rank=1, headline="짧은 헤드", summary="짧은 요약", why="짧은 이유", source="S",
                                    at=b.at, url=b.url)])
    pngs = []
    for n in range(cards):
        p = tmp_path / f"src{n}.png"
        p.write_bytes(tiny_png())
        pngs.append(RenderedCard(filename=f"0{n + 1}-x.png", path=p))
    return store.save(now, "2026-12-18", INFO, ["① 수집   3건", "⑥ 발행"], [b], news, pngs)


def test_folder_name_is_kst_minute(tmp_path):
    folder = _save(ResultStore(tmp_path / "result"), tmp_path)
    assert folder.name == "2026-12-18-1541" and folder.parent.name == "result"


def test_same_minute_gets_seconds_suffix(tmp_path):
    store = ResultStore(tmp_path / "result")
    first, second, third = (_save(store, tmp_path) for _ in range(3))
    assert first.name == "2026-12-18-1541" and second.name == "2026-12-18-1541-30" and third.name == "2026-12-18-1541-30-2"


def test_contents_full_text_and_cards_short_text(tmp_path):
    folder = _save(ResultStore(tmp_path / "result"), tmp_path)
    contents = (folder / "contents.md").read_text(encoding="utf-8")
    cards = (folder / "card-news.md").read_text(encoding="utf-8")
    assert FULL.strip() in contents and "## 1. 전체 헤드라인" in contents and "**왜 중요한가** 전체 이유입니다." in contents
    assert "fake / fake-1" in contents.splitlines()[0] and "[원문](https://example.com/1)" in contents
    assert "① 수집   3건" in contents and "보안 경고 1건" in contents and "숨김 문장" in contents
    assert "짧은 요약" in cards and FULL.strip() not in cards and "표지" in cards and "#a #b #c" in cards
    assert "링크: https://example.com/1" in cards
    assert (folder / "01-x.png").is_file() and (folder / "02-x.png").is_file()


def test_save_flags():
    assert load_settings({}).save_results is True
    assert load_settings({"SAVE_RESULTS": "0"}).save_results is False
    assert load_settings({"GITHUB_ACTIONS": "true"}).save_results is False
    assert load_settings({"SAVE_RESULTS": "1"}).save_results is True
    # Actions: 기본은 저장 안 함, 워크플로가 SAVE_RESULTS=1을 주면 저장해 아티팩트로 올린다 (2026-12-21 eple 요청)
    assert load_settings({"GITHUB_ACTIONS": "true", "SAVE_RESULTS": "1"}).save_results is True
    assert load_settings({"GITHUB_ACTIONS": "true", "SAVE_RESULTS": "0"}).save_results is False


def test_workflow_saves_and_uploads_results():
    from pathlib import Path
    wf = (Path(__file__).resolve().parents[2] / ".github" / "workflows" / "daily.yml").read_text(encoding="utf-8")
    assert 'SAVE_RESULTS: "1"' in wf
    assert "actions/upload-artifact@" in wf and "path: result/" in wf and "retention-days:" in wf


def test_selection_log_jsonl(tmp_path):
    import json
    from newsletter.domain.models import Scored
    from tests.fakes import article
    a, b = article(1), article(2)
    scored = [Scored(article=a, llm_score=8, score=11, labels=["official", "figure"], event="사건", reason="이유 한 줄",
                     selected=True),
              Scored(article=b, llm_score=None, score=None, labels=[], reason="boom", selected=False,
                     drop="점수 실패: 묶음 1")]
    news = CardNews(cover_title="표지", cover_subtitle="", hashtags=["a"], collected_count=2)
    folder = ResultStore(tmp_path / "result").save(NOW, "2026-12-18", INFO, [], [], news, [], scored)
    raw = (folder / "selection-log.jsonl").read_text(encoding="utf-8")
    assert "이유 한 줄" in raw and "\\u" not in raw
    rows = [json.loads(line) for line in raw.splitlines()]
    assert len(rows) == 2
    assert rows[0]["labels"] == ["official", "figure"] and rows[0]["selected"] is True and rows[0]["at"].startswith("2026-12-1")
    assert set(rows[0]) == {"title", "url", "source", "kind", "at", "llm_score", "score", "labels", "event", "reason",
                            "selected", "drop"}
    assert rows[1]["drop"] == "점수 실패: 묶음 1" and rows[1]["score"] is None


def test_no_scored_writes_empty_selection_log(tmp_path):
    """scored를 안 주면 빈 selection-log.jsonl을 쓴다(파일이 항상 있다)."""
    folder = _save(ResultStore(tmp_path / "result"), tmp_path)
    assert (folder / "selection-log.jsonl").read_text(encoding="utf-8") == ""
