"""라벨 칩·보도 표현 유지·드라마 문구·건너뛴 기사 표시 단위 테스트 (4-6).

하는 일
1. 라벨이 CardItem에서 기사 카드 칩(확정·수치·보도)으로 그려지고, 보도면 안내가 붙는지 확인한다.
2. 보도 기사의 카드 글에서 보도 표현이 사라지면 문제로 잡고, 대체 카드에는 "보도에 따르면"이 붙는지 확인한다.
3. AI 뉴스 시절 문구가 드라마로 바뀐 곳과 건너뛴 기사 표시(top5 줄·표지 부제·contents.md·Discord)를 확인한다.

근거: docs/decisions/0011-card-news.md · 0012-card-edit-node.md · D-0015 · D-0016

이력
2026-12-21  eple  처음 작성 (D-0015, D-0016)
"""
from datetime import datetime, timezone

from newsletter.cards.template import build_cards
from newsletter.config.settings import load_newsletter_config
from newsletter.domain.models import CardEdit, CardEditItem, CardItem, CardNews, RunInfo
from newsletter.nodes.card_edit import FALLBACK_TAGS, _check_item, make_card_edit, subtitle
from newsletter.prompts.card_edit import editor_system, editor_user
from newsletter.publishers.discord import build_embeds
from newsletter.publishers.discord_cards import build_content
from newsletter.storage.result_store import contents_md
from tests.fakes import FakeLLM, article, briefing

CFG = load_newsletter_config().cards
INFO = RunInfo(provider="fake", model="fake-1")
AT = datetime(2026, 12, 17, 3, tzinfo=timezone.utc)
GOOD = dict(headline="새 드라마 공개", short="새 드라마 공개", summary="새 드라마가 공개돼요.", why="챙겨 봐요.")


def item(labels=(), **kw):
    base = dict(rank=1, headline="헤드라인", summary="요약이에요.", why="이유예요.", source="출처", at=AT,
                url="https://x.example/", labels=list(labels))
    base.update(kw)
    return CardItem(**base)


def news(items=None, **kw):
    base = dict(cover_title="표지", cover_subtitle="부제", hashtags=["a", "b", "c"],
                items=items if items is not None else [item()], collected_count=10)
    base.update(kw)
    return CardNews(**base)


def html_of(n, name_part):
    return next(c.html for c in build_cards(n, "2026-12-18", CFG) if name_part in c.name)


# ---- 칩 ----
def test_chips_use_korean_labels():
    h = html_of(news([item(["official", "figure"])]), "article-01")
    assert "확정" in h and "수치" in h and "보도 단계" not in h


def test_no_labels_no_chip_row():
    h = html_of(news([item([])]), "article-01")
    assert "border-radius:10px" not in h and "margin-top:64px" in h


def test_unconfirmed_chip_and_notice():
    h = html_of(news([item(["unconfirmed"])]), "article-01")
    assert "보도" in h and "보도 단계 · 확정 아님" in h and "margin-top:56px" in h


def test_unknown_label_value_is_not_drawn():
    """LABEL_KO에 없는 값은 칩을 그리지 않는다(글자도 HTML에 넣지 않는다)."""
    h = html_of(news([item(["<script>alert(1)</script>"])]), "article-01")
    assert "<script" not in h.lower() and "alert(1)" not in h and "border-radius:10px" not in h


def test_top5_has_no_chip():
    h = html_of(news([item(["unconfirmed"])]), "top5")
    assert "border-radius:10px" not in h


# ---- 라벨 전달 ----
def edit(items):
    return CardEdit(cover_title="편성 확정이 몰린 하루였다", hashtags=["드라마", "캐스팅", "넷플릭스"], items=items)


def state(labels, n=1):
    v = [briefing(i, summary="첫 문장입니다. 두 번째 문장은 조금 더 깁니다. 세 번째 문장이 이어집니다.", labels=list(labels))
         for i in range(n)]
    return {"verified": v, "collected": [article(i) for i in range(3)], "skipped": []}


def test_labels_copied_to_normal_card():
    out = make_card_edit(FakeLLM({CardEdit: edit([CardEditItem(no=1, **GOOD)])}), CFG)(state(["official", "figure"]))
    assert out["card_news"].items[0].labels == ["official", "figure"]


def test_labels_copied_to_fallback_card():
    bad = CardEditItem(no=1, **{**GOOD, "summary": "가" * 61})
    llm = FakeLLM({CardEdit: [edit([bad]), edit([bad])], CardEditItem: bad})
    out = make_card_edit(llm, CFG)(state(["figure"]))
    assert out["card_news"].items[0].note.startswith("대체") and out["card_news"].items[0].labels == ["figure"]


# ---- 보도 표현 ----
def test_check_item_flags_unconfirmed_written_as_confirmed():
    b = briefing(1, labels=["unconfirmed"])
    wrong = CardEditItem(no=1, **{**GOOD, "summary": "배우 A가 출연 확정이에요."})
    assert any("보도 기사인데 확정처럼 씀" in p for p in _check_item(wrong, b, CFG))
    ok = CardEditItem(no=1, **{**GOOD, "summary": "배우 A가 출연한다고 알려졌어요."})
    assert not any("확정처럼" in p for p in _check_item(ok, b, CFG))
    assert not any("확정처럼" in p for p in _check_item(wrong, briefing(1, labels=["official"]), CFG))


def test_unconfirmed_written_as_confirmed_ends_in_fallback_with_report_phrase():
    wrong = CardEditItem(no=1, **{**GOOD, "summary": "배우 A가 출연 확정이에요."})
    llm = FakeLLM({CardEdit: [edit([wrong]), edit([wrong])], CardEditItem: wrong})
    st = state(["unconfirmed"])
    out = make_card_edit(llm, CFG)(st)
    c = out["card_news"].items[0]
    assert c.note.startswith("대체") and c.summary.startswith("보도에 따르면 ") and c.labels == ["unconfirmed"]
    assert len(c.summary) <= CFG.summary_max + CFG.why_max


def test_editor_user_label_line_outside_block():
    text = editor_user([briefing(1, labels=["unconfirmed", "figure"]), briefing(2)])
    assert "[라벨] 보도·수치" in text
    first = text.split("### 기사 2")[0]
    assert first.index("[라벨]") < first.index("<external_content")   # 블록 밖(앞)
    assert "[라벨]" not in first[first.index("<external_content"):]
    assert "[라벨] 없음" in text
    assert "알려졌다" in editor_system(CFG)


# ---- 드라마 문구 ----
def test_drama_phrases_replace_ai():
    assert subtitle(3) == "드라마 캐스팅·제작·시청률 소식 3가지"
    assert FALLBACK_TAGS == ["드라마", "캐스팅", "eple-lab"]
    s = editor_system(CFG)
    assert "AI" not in s and "개발팀" not in s and "드라마 카드뉴스 편집자" in s
    assert "막연" in s
    assert "AI 브리핑" not in build_embeds("2026-12-18", [briefing(1)], INFO)[0]["title"]
    assert "드라마 브리핑" in build_embeds("2026-12-18", [briefing(1)], INFO)[0]["title"]
    assert "드라마 브리핑" in build_content("2026-12-18", [briefing(1)], INFO)
    md = contents_md("2026-12-18", INFO, [], [briefing(1)])
    assert "드라마 브리핑" in md and "AI" not in md.splitlines()[0]


def test_top5_line_says_scored():
    h = html_of(news(collected_count=12), "top5")
    assert "12건 중 점수로 골랐어요" in h and "서로 비교" not in h


# ---- 건너뛴 기사 ----
def test_top5_line_with_skipped():
    h = html_of(news(skipped_count=2), "top5")
    assert "10건 중 점수로 골랐어요<br>검수에서 2건 뺐어요" in h   # 두 줄: 한 줄이면 깃펜 그림과 겹침
    assert "뺐어요" not in html_of(news(skipped_count=0), "top5")


def test_empty_day_cover_subtitle_with_skipped():
    out = make_card_edit(FakeLLM({}), CFG)({"verified": [], "collected": [], "skipped": ["a", "b", "c"]})
    assert out["card_news"].skipped_count == 3
    assert out["card_news"].cover_subtitle == "검수를 넘은 소식이 없어 3건을 뺐어요"
    out0 = make_card_edit(FakeLLM({}), CFG)({"verified": [], "collected": [], "skipped": []})
    assert out0["card_news"].cover_subtitle == "" and out0["card_news"].skipped_count == 0


def test_skipped_count_filled_on_normal_day():
    st = state(["official"])
    st["skipped"] = ["x · 불합격"]
    out = make_card_edit(FakeLLM({CardEdit: edit([CardEditItem(no=1, **GOOD)])}), CFG)(st)
    assert out["card_news"].skipped_count == 1


def test_contents_md_labels_and_skipped_section():
    b = briefing(1, labels=["official", "figure"])
    md = contents_md("2026-12-18", INFO, [], [b], ["기사 A · 다시 쓰기 2회 뒤 불합격"])
    assert "[확정·수치]" in md and "## 검수에서 뺀 기사" in md and "- 기사 A · 다시 쓰기 2회 뒤 불합격" in md
    assert "검수에서 뺀 기사" not in contents_md("2026-12-18", INFO, [], [b])


def test_discord_cards_content_shows_skipped_line():
    c = build_content("2026-12-18", [briefing(1)], INFO, ["a", "b"])
    assert "검수 제외 2건" in c and len(c) <= 2000
    assert "검수 제외" not in build_content("2026-12-18", [briefing(1)], INFO)


def test_fallback_report_prefix_fits_in_room():
    # '보도에 따르면 '을 붙인 뒤에도 요약 한도(summary_max)를 넘지 않아야 한다(렌더에서 문장 중간이 잘리지 않게)
    from newsletter.nodes.card_edit import _fallback_item
    s1 = "배우 A가 새 드라마 출연 제안을 받고 일정을 맞추는 중이라고 합니다."   # 문장 두 개가 한도에 거의 꽉 차게
    s2 = "방송사는 내년 상반기 편성을 목표로 제작진을 꾸리는 중이라고 합니다."
    long = f"{s1} {s2[: CFG.summary_max - len(s1) - 2]}다. 세 번째 문장입니다."
    b = briefing(1, labels=["unconfirmed"], summary=long, why="편성 경쟁에 영향이 있어요.")
    c = _fallback_item(1, b, CFG, "테스트")
    assert c.why and c.summary.startswith("보도에 따르면 ")
    assert len(c.summary) <= CFG.summary_max, (len(c.summary), c.summary)
