"""카드 편집 노드 단위 테스트.

하는 일
1. 정상 경로, 길이 위반 재요청, 재요청 뒤에도 위반하면 문장 자르기 대체, 본문에 없는 숫자 거부를 확인한다.
2. 기사 0건이면 LLM을 부르지 않고, 본문(verified)은 그대로인지 확인한다.

근거: docs/05-test-strategy.md · D-0012

이력
2026-12-18  eple  처음 작성 — 카드 편집 테스트
"""
from newsletter.config.settings import load_newsletter_config
from newsletter.domain.models import CardEdit, CardEditItem
from newsletter.llm.base import LLMError
from newsletter.nodes.card_edit import cut_sentences, make_card_edit
from tests.fakes import FakeLLM, article, briefing

CFG = load_newsletter_config().cards
GOOD = dict(headline="새 모델이 공개됐어요", summary="새 모델이 나왔고 가격이 내려갔어요.", why="비용을 다시 계산해 봐요.")


def edit(items=None, cover="AI 에이전트가 값을 내기 시작했다", tags=("AI", "개발팀", "에이전트")):
    items = items if items is not None else [CardEditItem(no=1, **GOOD), CardEditItem(no=2, **GOOD)]
    return CardEdit(cover_title=cover, hashtags=list(tags), items=items)


def state(n=2, **kw):
    v = [briefing(i, summary="첫 문장입니다. 두 번째 문장은 조금 더 깁니다. 세 번째 문장이 이어집니다. 네 번째 문장도 있습니다.",
                  given="given 30 percent", **kw) for i in range(n)]
    return {"verified": v, "collected": [article(i) for i in range(63)]}


def run(llm, st):
    return make_card_edit(llm, CFG)(st)


def test_happy_path_one_call():
    llm = FakeLLM({CardEdit: edit()})
    st = state()
    out = run(llm, st)
    news = out["card_news"]
    assert llm.count(CardEdit) == 1
    assert [i.rank for i in news.items] == [1, 2]
    assert news.items[0].headline == GOOD["headline"] and news.items[0].url == st["verified"][0].url
    assert news.items[0].source == "S" and news.cover_subtitle == "오늘 개발팀이 알아야 할 AI 뉴스 2가지"
    assert news.hashtags == ["AI", "개발팀", "에이전트"] and news.collected_count == 63
    assert "재요청 0 · 대체 0" in out["log"][0] and out["log"][0].startswith("⑤ 카드 편집")


def test_length_violation_retries_then_succeeds():
    too_long = edit([CardEditItem(no=1, **{**GOOD, "summary": "가" * 61}), CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: [too_long, edit()]})
    out = run(llm, state())
    assert llm.count(CardEdit) == 2 and "[재요청]" in llm.calls[1][2] and "summary" in llm.calls[1][2]
    assert out["card_news"].items[0].summary == GOOD["summary"]
    assert "재요청 1 · 대체 0" in out["log"][0]


def test_still_violating_falls_back_to_sentence_cut():
    bad = edit([CardEditItem(no=1, **{**GOOD, "summary": "가" * 61, "why": "나" * 41}), CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: [bad, bad]})
    st = state()
    out = run(llm, st)
    first, second = out["card_news"].items
    assert llm.count(CardEdit) == 2 and "재요청 1 · 대체 1" in out["log"][0]
    assert len(first.summary) <= CFG.summary_max and len(first.why) <= CFG.why_max
    assert first.summary.endswith(".") and st["verified"][0].summary.startswith(first.summary)   # 문장 경계
    assert second.summary == GOOD["summary"]                                                        # 멀쩡한 기사는 그대로


def test_digit_not_in_verified_text_is_rejected():
    fake_num = edit([CardEditItem(no=1, **{**GOOD, "summary": "가격이 99% 내려갔어요."}), CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: [fake_num, fake_num]})
    out = run(llm, state())
    assert "99" not in out["card_news"].items[0].summary and "숫자" in llm.calls[1][2]
    assert "대체 1" in out["log"][0]


def test_digit_present_in_given_is_allowed():
    ok = edit([CardEditItem(no=1, **{**GOOD, "summary": "가격이 30% 내려갔어요."}), CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: ok})
    out = run(llm, state())
    assert llm.count(CardEdit) == 1 and out["card_news"].items[0].summary == "가격이 30% 내려갔어요."


def test_missing_item_and_bad_hashtags():
    llm = FakeLLM({CardEdit: edit([CardEditItem(no=1, **GOOD)], tags=("하나", "둘 셋", "넷"))})
    out = run(llm, state())
    news = out["card_news"]
    assert llm.count(CardEdit) == 2 and len(news.items) == 2          # 빠진 기사는 대체로 채운다
    assert news.cover_title == news.items[0].headline                # 표지 대체: 첫 기사 헤드라인
    assert len(news.hashtags) == 3 and all(" " not in t for t in news.hashtags)


def test_llm_error_falls_back_everything():
    llm = FakeLLM({CardEdit: LLMError("실패")})
    out = run(llm, state())
    assert llm.count(CardEdit) == 2 and len(out["card_news"].items) == 2
    assert all(len(i.summary) <= CFG.summary_max for i in out["card_news"].items)


def test_empty_verified_makes_no_llm_call():
    llm = FakeLLM()
    out = run(llm, {"verified": [], "collected": []})
    assert llm.calls == [] and out["card_news"].items == []
    assert out["card_news"].cover_title == "오늘은 새 소식이 없어요"


def test_verified_briefings_are_not_modified():
    st = state()
    before = [b.model_dump() for b in st["verified"]]
    run(FakeLLM({CardEdit: edit()}), st)
    assert [b.model_dump() for b in st["verified"]] == before


def test_prompt_wraps_external_and_states_limits():
    llm = FakeLLM({CardEdit: edit()})
    run(llm, state())
    _, system, user = llm.calls[0]
    assert "<external_content" in user and "### 기사 2" in user
    assert str(CFG.summary_max) in system and "본문에 없는 숫자" in system


def test_cut_sentences_boundaries():
    t = "가나다라마. 바사아자차카타. 파하."
    assert cut_sentences(t, 100) == t
    assert cut_sentences(t, 16) == "가나다라마. 바사아자차카타."
    assert cut_sentences("가" * 50, 10) == "가" * 9 + "…"
