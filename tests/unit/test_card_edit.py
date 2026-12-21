"""카드 편집 노드 단위 테스트.

하는 일
1. 정상 경로, 길이 위반 재요청, 재요청 뒤에도 위반하면 문장 자르기 대체, 본문에 없는 숫자 거부를 확인한다.
2. 기사 0건이면 LLM을 부르지 않고, 본문(verified)은 그대로인지 확인한다.

근거: docs/05-test-strategy.md · D-0012

이력
2026-12-18  eple  처음 작성 — 카드 편집 테스트
2026-12-18  eple  기사별 재요청·통과 보존·문장 단위 해요체 대체 테스트 (D-0012)
2026-12-21  eple  제목 '요' 금지, TOP 5 짧은 제목 테스트
"""
from newsletter.config.settings import load_newsletter_config
from newsletter.domain.models import CardEdit, CardEditItem
from newsletter.llm.base import LLMError
from newsletter.nodes.card_edit import cut_sentences, make_card_edit, short_title, to_haeyo
from tests.fakes import FakeLLM, article, briefing

CFG = load_newsletter_config().cards
GOOD = dict(headline="새 모델 공개", short="새 모델 공개", summary="새 모델이 나왔고 가격이 내려갔어요.", why="비용을 다시 계산해 봐요.")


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
    bad_item = CardEditItem(no=1, **{**GOOD, "summary": "가" * 61, "why": "나" * 41})
    bad = edit([bad_item, CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: [bad, bad], CardEditItem: bad_item})
    out = run(llm, state())
    first, second = out["card_news"].items
    assert llm.count(CardEdit) == 2 and llm.count(CardEditItem) == 1   # 실패한 기사만 한 번 더
    assert "재요청 1 · 대체 1" in out["log"][0] and any("#01 대체" in l for l in out["log"])
    assert first.summary.startswith("첫 문장이에요.") and "…" not in first.summary   # 해요체, 완결된 문장만
    assert len(first.summary) <= CFG.summary_max and first.why == "이유예요."
    assert first.note.startswith("대체: ") and "summary" in first.note
    assert second.summary == GOOD["summary"] and second.note == ""     # 멀쩡한 기사는 그대로


def test_digit_not_in_verified_text_is_rejected():
    fake_num = edit([CardEditItem(no=1, **{**GOOD, "summary": "가격이 99% 내려갔어요."}), CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: [fake_num, fake_num], CardEditItem: fake_num.items[0]})
    out = run(llm, state())
    assert "99" not in out["card_news"].items[0].summary and "숫자" in llm.calls[1][2] and "숫자" in llm.calls[2][2]
    assert "대체 1" in out["log"][0]


def test_digit_present_in_given_is_allowed():
    ok = edit([CardEditItem(no=1, **{**GOOD, "summary": "가격이 30% 내려갔어요."}), CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: ok})
    out = run(llm, state())
    assert llm.count(CardEdit) == 1 and out["card_news"].items[0].summary == "가격이 30% 내려갔어요."


def test_missing_item_and_bad_hashtags():
    llm = FakeLLM({CardEdit: edit([CardEditItem(no=1, **GOOD)], tags=("하나", "둘 셋", "넷")),
                   CardEditItem: CardEditItem(no=1, **GOOD)})
    out = run(llm, state())
    news = out["card_news"]
    assert llm.count(CardEdit) == 2 and llm.count(CardEditItem) == 1  # 빠진 기사만 따로 받아 채운다
    assert len(news.items) == 2 and news.items[1].note == "" and "대체 0" in out["log"][0]
    assert news.cover_title == news.items[0].headline                # 표지 대체: 첫 기사 헤드라인
    assert len(news.hashtags) == 3 and all(" " not in t for t in news.hashtags)


def test_llm_error_falls_back_everything():
    llm = FakeLLM({CardEdit: LLMError("실패"), CardEditItem: LLMError("실패")})
    out = run(llm, state())
    assert llm.count(CardEdit) == 2 and llm.count(CardEditItem) == 2 and len(out["card_news"].items) == 2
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
    assert cut_sentences("가" * 50, 10) == ""          # 첫 문장부터 길면 자르지 않고 비운다


def test_item_accepted_in_first_attempt_is_kept():
    # 첫 시도에서 통과한 기사 1은 두 번째 시도가 망가뜨려도 그대로 쓴다
    first = edit([CardEditItem(no=1, **GOOD), CardEditItem(no=2, **{**GOOD, "why": "나" * 41})])
    second = edit([CardEditItem(no=1, **{**GOOD, "summary": "가" * 61}), CardEditItem(no=2, **GOOD)])
    out = run(FakeLLM({CardEdit: [first, second]}), state())
    a, b = out["card_news"].items
    assert a.summary == GOOD["summary"] and b.why == GOOD["why"] and "대체 0" in out["log"][0]


def test_fallback_drops_long_why_and_never_cuts_mid_sentence():
    long_why = "금융·채용 등 서비스에 AI를 넣는 팀은 AI 운용자 지위 신설과 AI 활용 고지 의무에 대비해야 합니다."
    st = {"verified": [briefing(0, summary="과기정통부가 공청회를 열고 제도개선 방안을 공개했습니다.", why=long_why)],
          "collected": []}
    bad = CardEditItem(no=1, **{**GOOD, "why": "나" * 41})
    out = run(FakeLLM({CardEdit: edit([bad]), CardEditItem: bad}), st)
    it = out["card_news"].items[0]
    assert it.why == ""                                                    # 길면 비운다
    assert it.summary == "과기정통부가 공청회를 열고 제도개선 방안을 공개했어요."   # 해요체, 중간 자름 없음


def test_to_haeyo_common_endings():
    assert to_haeyo("공개했습니다. 점검해야 합니다.") == "공개했어요. 점검해야 해요."
    assert to_haeyo("적용됩니다. 문제가 있습니다. 6분의 1 수준입니다.") == "적용돼요. 문제가 있어요. 6분의 1 수준이에요."
    assert to_haeyo("새 모델입니다") == "새 모델이에요" and to_haeyo("도구입니다.") == "도구예요."
    assert to_haeyo("값이 높습니다.") == "값이 높습니다."             # 모르는 끝은 그대로


def test_headline_ending_with_yo_is_retried():
    yo = edit([CardEditItem(no=1, **{**GOOD, "headline": "구글이 코딩 토큰 절감 기술을 공개해요"}), CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: [yo, edit()]})
    out = run(llm, state())
    assert "'요'로 끝내지" in llm.calls[1][2] and out["card_news"].items[0].headline == GOOD["headline"]


def test_cover_title_ending_with_yo_is_retried():
    llm = FakeLLM({CardEdit: [edit(cover="데이터와 화면을 함께 봐요"), edit()]})
    out = run(llm, state())
    assert llm.count(CardEdit) == 2 and "cover_title" in llm.calls[1][2]
    assert out["card_news"].cover_title == "AI 에이전트가 값을 내기 시작했다"


def test_short_title_too_long_is_retried():
    long_short = edit([CardEditItem(no=1, **{**GOOD, "short": "가" * (CFG.toc_max + 1)}), CardEditItem(no=2, **GOOD)])
    llm = FakeLLM({CardEdit: [long_short, edit()]})
    out = run(llm, state())
    assert "short" in llm.calls[1][2] and out["card_news"].items[0].short == GOOD["short"]


def test_fallback_short_title_fits_one_line_without_ellipsis():
    st = {"verified": [briefing(0, headline="스카이다이브가 회의 상대 음성에 반응하는 기술 공개")], "collected": []}
    bad = CardEditItem(no=1, **{**GOOD, "why": "나" * 41})
    it = run(FakeLLM({CardEdit: edit([bad]), CardEditItem: bad}), st)["card_news"].items[0]
    assert len(it.short) <= CFG.toc_max and "…" not in it.short and it.short == "스카이다이브가 회의 상대 음성에"


def test_short_title_helper():
    assert short_title("메타, 실시간 음성 API 유료 공개", 20) == "메타, 실시간 음성 API 유료 공개"   # 20자
    assert short_title("메타, 실시간 음성 API 유료 공개", 18) == "메타, 실시간 음성 API 유료"
    assert short_title("가나다라 마바사아 자차카타", 9) == "가나다라 마바사아"
