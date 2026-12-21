"""검수 평가셋·측정 스크립트 단위 테스트 (가짜 LLM만 사용, 실제 호출 없음).

하는 일
1. 평가셋이 10건(맞는 5·틀린 5, 오류 유형 5가지 하나씩)이고, 코드 대조가 잡을 것·못 잡을 것이 설계대로인지 확인한다.
2. 가짜 LLM으로 evaluate가 검출률·오탐률·층 일치를 올바로 계산하는지 확인한다.
3. 뜻 대조가 아무것도 못 잡으면 검출률이 3/5로 떨어지는지, rewrite_trace가 회차를 기록하고 max_rewrites에서 멈추는지 확인한다.

근거: docs/decisions/0016-verify-facts-and-rewrite.md

이력
2026-12-21  eple  처음 작성 — 검수 평가셋·측정 스크립트 테스트
"""
import json
from pathlib import Path

from eval.run_verify_eval import build_briefing, evaluate, load_cases, rewrite_trace
from newsletter.domain.models import Draft, Verdict
from newsletter.nodes.fact_check import check_facts
from tests.fakes import FakeLLM

CASES = load_cases()
MEANING_MARKERS = ("주연 출연을 확정했습니다", "올해 최고 흥행작")


def _verdict(system: str, user: str) -> Verdict:
    bad = any(m in user for m in MEANING_MARKERS)
    return Verdict(ok=not bad, problems=["근거에 없는 단정·과장"] if bad else [])


def test_평가셋은_10건이고_맞는5_틀린5_유형은_하나씩():
    raw = json.loads((Path(__file__).parents[2] / "eval" / "verify_cases.json").read_text(encoding="utf-8"))
    assert len(raw) == 10 and len({c["id"] for c in raw}) == 10
    assert sum(c["kind"] == "correct" for c in raw) == 5
    errors = [c for c in raw if c["kind"] == "error"]
    assert sorted(c["error_type"] for c in errors) == sorted(
        ["wrong_number", "unknown_name", "number_only_in_summary", "unconfirmed_as_confirmed", "exaggeration"])
    assert all(120 <= len(c["article"]["summary"]) <= 250 for c in raw)


def test_맞는_5건은_코드_대조를_통과한다():
    for c in CASES:
        if c["kind"] == "correct":
            assert check_facts(build_briefing(c, 0)) == [], c["id"]


def test_코드_기대_오류_3건은_코드가_잡고_뜻_기대_2건은_코드를_통과한다():
    for c in CASES:
        if c["kind"] != "error":
            continue
        problems = check_facts(build_briefing(c, 0))
        if c["expect_layer"] == "code":
            assert problems, c["id"]
        else:
            assert problems == [], c["id"]
    assert sum(c.get("expect_layer") == "code" for c in CASES) == 3
    assert sum(c.get("expect_layer") == "meaning" for c in CASES) == 2


def test_evaluate_검출률_1_오탐률_0_층_모두_일치():
    llm = FakeLLM({Verdict: _verdict})
    m = evaluate(CASES, llm)["metrics"]
    assert m["detection_rate"] == 1.0 and m["false_positive_rate"] == 0.0
    assert m["layer_match"] == 5 and m["layer_match_rate"] == 1.0
    assert llm.count(Verdict) == 7  # 코드가 잡은 3건은 뜻 대조를 부르지 않는다


def test_evaluate_뜻_대조가_못_잡으면_검출률_3_5():
    llm = FakeLLM({Verdict: Verdict(ok=True, problems=[])})
    res = evaluate(CASES, llm)
    m = res["metrics"]
    assert m["detection_rate"] == 0.6 and m["caught"] == 3 and m["false_positive_rate"] == 0.0
    missed = [r["id"] for r in res["cases"] if r["kind"] == "error" and r["verdict"] == "pass"]
    assert sorted(missed) == ["e4-unconfirmed-as-confirmed", "e5-exaggeration"]


def test_evaluate_오탐은_맞는_건이_떨어진_비율():
    llm = FakeLLM({Verdict: Verdict(ok=False, problems=["일부러 불합격"])})
    m = evaluate(CASES, llm)["metrics"]
    assert m["false_positive_rate"] == 1.0 and m["detection_rate"] == 1.0


def _bad_draft(case):
    first = case["briefing"]["evidence"][0]
    return Draft(headline="다시 쓴 제목", summary="다시 쓴 요약입니다.", why="다시 쓴 의미입니다.",
                 evidence=[first], facts=["근거에 없는 값"])


def test_rewrite_trace_계속_틀리면_max_rewrites에서_멈춘다():
    case = next(c for c in CASES if c["id"] == "e4-unconfirmed-as-confirmed")
    llm = FakeLLM({Draft: _bad_draft(case), Verdict: _verdict})
    t = rewrite_trace(case, llm, max_rewrites=2, first_reasons=["처음 불합격 이유"])
    assert [r["round"] for r in t["rounds"]] == [1, 2]
    assert all(r["verdict"] == "fail" and r["layer"] == "code" for r in t["rounds"])
    assert t["final"] == "건너뜀" and llm.count(Draft) == 2


def test_rewrite_trace_고쳐지면_그_회차에서_멈춘다():
    case = next(c for c in CASES if c["id"] == "e5-exaggeration")
    first = case["briefing"]["evidence"][0]
    good = Draft(headline="은빛 언덕 시청률 경신", summary="자체 최고 시청률을 경신했습니다.", why="상승세가 확인됐습니다.",
                 evidence=[first], facts=["은빛 언덕"])
    llm = FakeLLM({Draft: good, Verdict: _verdict})
    t = rewrite_trace(case, llm, max_rewrites=2, first_reasons=["과장"])
    assert len(t["rounds"]) == 1 and t["rounds"][0]["verdict"] == "pass" and t["final"] == "통과"
    assert t["rounds"][0]["headline"] == "은빛 언덕 시청률 경신"
