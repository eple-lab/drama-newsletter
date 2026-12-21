"""카드 HTML 템플릿 단위 테스트.

하는 일
1. 모든 동적 값(제목·요약·출처·해시태그 등)에서 <script>, &, 따옴표가 이스케이프되는지 확인한다.
2. 기사 카드 태그 #01, Top5의 수집 건수, 카드 이름 번호 이어짐, 빈 날 구성(표지+마무리)을 확인한다.

근거: docs/04-security.md · D-0011

이력
2026-12-18  eple  처음 작성 — 템플릿 테스트
"""
from datetime import datetime, timezone

from newsletter.cards.template import build_cards, clamp
from newsletter.config.settings import load_newsletter_config
from newsletter.domain.models import CardItem, CardNews

CFG = load_newsletter_config().cards
EVIL = '<script>alert("x")</script> & \'q\''


def news(n=5, **kw):
    items = [CardItem(rank=i, headline=f"헤드라인 {i}", summary="요약이에요.", why="이유예요.", source="출처",
                      at=datetime(2026, 12, 17, 3, tzinfo=timezone.utc), url="https://x.example/") for i in range(1, n + 1)]
    base = dict(cover_title="표지 제목이에요", cover_subtitle=f"오늘 개발팀이 알아야 할 AI 뉴스 {n}가지",
                hashtags=["하나", "둘", "셋"], items=items, collected_count=63)
    base.update(kw)
    return CardNews(**base)


def test_every_dynamic_field_is_escaped():
    item = CardItem(rank=1, headline=EVIL[:30], summary=EVIL, why=EVIL, source=EVIL,
                    at=datetime(2026, 12, 17, tzinfo=timezone.utc), url="https://x.example/")
    n = CardNews(cover_title=EVIL, cover_subtitle=EVIL, hashtags=[EVIL, "b", "c"], items=[item], collected_count=3)
    for c in build_cards(n, "2026-12-18", CFG):
        low = c.html.lower()
        assert "<script" not in low
    html = "".join(c.html for c in build_cards(n, "2026-12-18", CFG))
    assert "&lt;script&gt;" in html and "&amp;" in html and "&quot;" in html and "&#x27;" in html


def test_article_tag_is_zero_padded_and_cover_has_date():
    cards = build_cards(news(), "2026-12-18", CFG)
    by = {c.name: c.html for c in cards}
    assert "eple-lab<br>#01" in by["03-article-01"] and "eple-lab<br>#05" in by["07-article-05"]
    assert "eple-lab<br>12.18" in by["01-cover"] and "eple-lab<br>12.18" in by["08-outro"]
    assert "12월 17일" in by["03-article-01"]


def test_top5_uses_collected_count_and_item_count():
    html = build_cards(news(3, collected_count=77), "2026-12-18", CFG)[1].html
    assert "77건을 서로 비교해 골랐어요" in html and "3가지 소식" in html and ">01<" in html


def test_names_follow_item_count():
    assert [c.name for c in build_cards(news(5), "2026-12-18", CFG)] == [
        "01-cover", "02-top5", "03-article-01", "04-article-02", "05-article-03", "06-article-04", "07-article-05", "08-outro"]
    assert [c.name for c in build_cards(news(3), "2026-12-18", CFG)][-2:] == ["05-article-03", "06-outro"]
    assert [c.name for c in build_cards(news(0, cover_title="오늘은 새 소식이 없어요", cover_subtitle=""), "2026-12-18", CFG)] == [
        "01-cover", "02-outro"]


def test_html_has_quill_pretendard_and_no_script():
    html = build_cards(news(1), "2026-12-18", CFG)[0].html
    assert "pretendard" in html and "<svg" in html and "<script" not in html.lower()


def test_long_text_is_clamped_to_config_limits():
    n = news(1)
    n.items[0].summary = "가" * 300
    html = build_cards(n, "2026-12-18", CFG)[2].html
    assert "가" * 300 not in html and "가" * (CFG.summary_max - 1) + "…" in html


def test_clamp_helper():
    assert clamp("가나다", 5) == "가나다" and clamp("가나다라마바", 4) == "가나다…"


def test_cover_title_not_force_broken():
    # 글자 수로 <br>을 넣으면 "AI"만 한 줄에 남았다. 줄바꿈은 CSS(keep-all)에 맡긴다
    n = news()
    n.cover_title = "AI 에이전트가\n음성으로 말을 걸기 시작했다"
    html = build_cards(n, "2026-12-18", CFG)[0].html
    assert "AI 에이전트가 음성으로 말을 걸기 시작했다" in html and "AI<br>" not in html


def test_empty_why_paragraph_is_omitted():
    n = news()
    n.items[0].why = ""
    n.items[0].summary = "가" * (CFG.summary_max + 10)
    html = build_cards(n, "2026-12-18", CFG)[2].html
    assert html.count('class="b"') == 1                  # 요약 문단만
    assert "가" * (CFG.summary_max + 10) in html         # 비운 칸만큼 요약이 더 들어간다


def test_top5_uses_short_title():
    n = news()
    n.items[0].headline = "아주 긴 기사 카드 제목이라 목차 한 줄에는 들어가지 않음"
    n.items[0].short = "짧은 목차 제목"
    html = build_cards(n, "2026-12-18", CFG)[1].html
    assert "짧은 목차 제목" in html and "아주 긴 기사 카드 제목" not in html
