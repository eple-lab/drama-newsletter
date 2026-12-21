"""RSS 소개 글·시간대·수집 노드 단위 테스트 U-03, U-04, U-05, U-19.

하는 일
1. content → summary 순서, 시간대 없는 날짜의 KST 해석, 날짜 없는 글 버림을 확인한다.
2. 소스 하나가 실패해도 나머지로 계속하고 "응답 없음 [이름]"이 남는지 확인한다.
3. 이모지·태그·멘션이 든 요약을 정리하는지 확인한다.

근거: docs/05-test-strategy.md 2 (U-03, U-04, U-05, U-19) · D-0004

이력
2026-12-18  eple  처음 작성 — RSS 테스트
2026-12-21  eple  한국어 날짜·kind 테스트 추가 (D-0014)
"""
from datetime import datetime, timedelta, timezone

import feedparser

from newsletter.nodes.collect import make_collect
from newsletter.security.audit_log import AuditLog
from newsletter.sources.rss import RssSource, intro_text, published_at, strip_tags
from tests.fakes import FIXTURES, FakeResponse, FakeSource, now_utc, raw


def _entries():
    return {e.title: e for e in feedparser.parse((FIXTURES / "normal_feed.xml").read_bytes()).entries}


def test_u03_intro_text_content_then_summary():
    e = _entries()
    assert intro_text(e["With content field"]) == "Content field intro with bold text & more."
    assert intro_text(e["Without content field"]) == "Only summary field text here."
    assert intro_text(e["Empty content field"]) == "Fallback to summary when content is blank."


def test_u04_zone_less_date_is_kst():
    e = _entries()
    assert published_at(e["No zone date"]) == datetime(2026, 12, 18, 1, 0, tzinfo=timezone.utc)  # 10:00 KST
    assert published_at(e["Without content field"]) == datetime(2026, 12, 17, 10, 0, tzinfo=timezone.utc)
    assert published_at(e["No date item"]) is None


def test_rss_source_drops_dateless_and_old(tmp_path):
    src = RssSource("N", "https://n.example/feed", lambda url, params=None: FakeResponse((FIXTURES / "normal_feed.xml").read_bytes()))
    titles = {r.title for r in src.fetch(hours=10**6)}
    assert "No date item" not in titles and len(titles) == 4
    assert src.fetch(hours=1) == []  # 2026-12-17 글은 최근 1시간이 아니다(실제 현재 시각 기준)


def test_u05_dead_source_is_skipped_and_logged(tmp_path):
    ok = FakeSource("정상", [raw(1, "정상")])
    dead = FakeSource("고장", error=RuntimeError("404"))
    collect = make_collect([dead, ok], AuditLog(tmp_path), now_utc)
    out = collect({"hours": 24})
    assert len(out["collected"]) == 1
    assert "   응답 없음 [고장]" in out["log"]


def test_u19_special_characters_cleaned(tmp_path):
    html = "<p>이모지 🎉 와 <script>alert(1)</script>태그 그리고 @everyone 멘션 text for the summary body.</p>"
    collect = make_collect([FakeSource("S", [raw(1, summary=html)])], AuditLog(tmp_path), now_utc)
    summary = collect({"hours": 24})["collected"][0].summary
    assert "<script>" not in summary and "<p>" not in summary
    assert "🎉" in summary and "@everyone" in summary  # 멘션은 allowed_mentions로 막는다(test_discord)


def test_strip_tags_handles_escaped_tags():
    assert "<" not in strip_tags("a &lt;b&gt;c&lt;/b&gt; d")


# ---- 한국어 날짜 (D-0014): feedparser가 "2026년 12월 16일"을 12-01로 잘못 읽는다 ----

KST = timezone(timedelta(hours=9))


def test_korean_date_fixture_is_end_of_day_kst():
    es = {e.title: e for e in feedparser.parse((FIXTURES / "netflix_feed.xml").read_bytes()).entries}
    assert published_at(es["넷플릭스, 새 시리즈 출연진 공개"]) == datetime(2026, 12, 16, 23, 59, 59, tzinfo=KST)  # 12-01이 아님
    assert published_at(es["Netflix announces a new Korean series"]) == datetime(2026, 11, 26, 23, 59, 59, tzinfo=KST)


def test_korean_date_single_digits_and_spaces():
    assert published_at({"published": " 2026년 1월 5일 "}) == datetime(2026, 1, 5, 23, 59, 59, tzinfo=KST)


def test_korean_date_invalid_is_none():
    assert published_at({"published": "2026년 13월 40일"}) is None


def test_korean_date_clamped_to_now():
    now = datetime(2026, 12, 21, 3, 0, tzinfo=timezone.utc)  # 오늘 12:00 KST
    assert published_at({"published": "2026년 12월 21일"}, now) == now  # 오늘 23:59:59 KST는 미래 → 현재로 자른다


def test_english_rfc_date_still_works():
    e = {"published": "Fri, 18 Dec 2026 10:00:00 +0900", "published_parsed": (2026, 12, 18, 1, 0, 0, 4, 352, 0)}
    assert published_at(e) == datetime(2026, 12, 18, 1, 0, tzinfo=timezone.utc)


def _korean_feed(*dates: str) -> bytes:
    items = "".join(f"<item><title>글 {i}</title><link>https://n.example/{i}</link>"
                    f"<description>d</description><pubDate>{d}</pubDate></item>" for i, d in enumerate(dates))
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>t</title>{items}</channel></rss>'.encode()


def test_rss_source_kind_official_and_default():
    feed = _korean_feed("2026년 12월 16일")
    get = lambda url, params=None, headers=None: FakeResponse(feed)
    assert RssSource("N", "u", get, "official").fetch(hours=10**6)[0].kind == "official"
    assert RssSource("N", "u", get).fetch(hours=10**6)[0].kind == "press"


def test_date_only_post_from_yesterday_is_in_24h_window_at_0713(monkeypatch):
    # 아침 07:13 KST 실행: 어제 날짜(날짜만 있는) 글은 24시간 안, 이틀 전 글은 밖
    import newsletter.sources.rss as rss_mod

    class FixedDT(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 21, 7, 13, tzinfo=KST).astimezone(tz)

    monkeypatch.setattr(rss_mod, "datetime", FixedDT)
    feed = _korean_feed("2026년 12월 20일", "2026년 12월 19일")
    src = RssSource("N", "u", lambda url, params=None, headers=None: FakeResponse(feed), "official")
    assert [r.title for r in src.fetch(hours=24)] == ["글 0"]


def test_kind_flows_through_collect(tmp_path):
    r = raw(1, "공식").model_copy(update={"kind": "official"})
    out = make_collect([FakeSource("공식", [r]), FakeSource("매체", [raw(2, "매체")])], AuditLog(tmp_path), now_utc)({"hours": 24})
    assert {a.source: a.kind for a in out["collected"]} == {"공식": "official", "매체": "press"}
