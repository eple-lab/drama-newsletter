"""코드 대조(fact_check) 단위 테스트 C-05, 표기 차이 허용.

하는 일
1. 같은 수치·이름이면 합격, 표기 차이(8.5% / 8.5 퍼센트, 1,234 / 1234, 따옴표·꺾쇠)도 같은 값으로 보는지 확인한다.
2. 일부러 틀린 요약(근거에 없는 수치·이름·숫자, 받은 요약에 없는 근거 문장)이 불합격이고 이유에 근거 수치가 나오는지 확인한다.

근거: docs/01-prd.md 7절 C-05 · D-0016

이력
2026-12-21  eple  처음 작성 — 코드 대조 테스트 (D-0016)
"""
from newsletter.nodes.fact_check import check_facts, normalize, numbers
from tests.fakes import briefing

GIVEN = "tvN 드라마 '눈물의 여왕'이 시청률 7.9%로 1위를 기록했습니다. 총 1,234명이 참여했습니다."


def _b(**kw):
    base = dict(title="눈물의 여왕 시청률", given=GIVEN, headline="눈물의 여왕 1위", summary="시청률 7.9%를 기록했습니다.",
                why="화제성이 이어집니다.", evidence=["tvN 드라마 '눈물의 여왕'이 시청률 7.9%로 1위를 기록했습니다."],
                facts=["7.9%", "눈물의 여왕", "tvN"])
    base.update(kw)
    return briefing(1, **base)


def test_same_values_pass():
    assert check_facts(_b()) == []


def test_normalize_and_numbers():
    assert normalize("8.5 퍼센트") == normalize("8.5%") == "8.5%"
    assert normalize("1 위") == "1위"
    assert normalize("1,234명") == "1234명"
    assert normalize("<눈물의 여왕>") == normalize("'눈물의 여왕'") == "눈물의여왕"
    assert numbers("1,234명과 8.5%, 3위") == {"1234", "8.5", "3"}


def test_notation_differences_pass():
    assert check_facts(_b(given="시청률이 8.5%이고 1위, 1,234명입니다.", title="t", facts=["8.5 퍼센트", "1 위", "1234명"],
                          headline="h", summary="s", why="w", evidence=[])) == []
    assert check_facts(_b(facts=["<눈물의 여왕>"])) == []


def test_c05_wrong_number_in_facts_fails_with_source_number():
    probs = check_facts(_b(facts=["9.5%"]))
    assert len(probs) == 1 and "9.5%" in probs[0] and "7.9%" in probs[0]


def test_c05_actor_name_not_in_source_fails():
    probs = check_facts(_b(facts=["김수현"]))
    assert probs and "김수현" in probs[0] and "근거의 수치" not in probs[0]


def test_c05_number_only_in_summary_fails():
    probs = check_facts(_b(summary="시청률 9.5%를 기록했습니다."))
    assert any("'9.5'" in p and "근거에 없는 숫자" in p for p in probs)


def test_c05_evidence_not_in_given_fails():
    probs = check_facts(_b(evidence=["받은 요약에 없는 문장입니다. 정말로 없습니다 아주 긴 문장."]))
    assert any("근거 문장이 받은 요약에 없음" in p for p in probs)


def test_no_unit_conversion():
    assert check_facts(_b(given="출연료 3억 원", title="t", facts=["300000000원"], headline="h", summary="s", why="w", evidence=[]))


# ---- 검수 평가셋(eval/, 2026-12-21 18:44)에서 찾은 오탐 ----

def test_source_name_in_facts_passes():
    # 매체 이름("가상일보 보도에 따르면")은 근거 글에 없어도 기사의 출처라 근거로 본다
    assert check_facts(_b(source="가상일보", facts=["가상일보"])) == []
    assert check_facts(_b(source="가상일보", facts=["다른일보"]))   # 출처가 아닌 매체 이름은 여전히 잡는다
