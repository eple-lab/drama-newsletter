"""검수 평가: 지어낸 기사 10건으로 검수가 틀린 요약을 잡는 비율(검출률)과 맞는 요약을 떨어뜨리는 비율(오탐률)을 잰다.

하는 일
1. eval/verify_cases.json의 10건(맞는 5·틀린 5)을 실제 검수와 같은 순서(코드 대조 → 뜻 대조)로 판정하고 검출률·오탐률·층 일치를 계산한다.
2. 떨어진 틀린 건은 실제 작성 노드(make_report)에 불합격 이유를 붙여 다시 쓰게 하고, 다시 검수해 회차별 기록을 남긴다(최대 max_rewrites회).
3. 결과를 eval/results/verify-날짜-시각.json과 .md(사람이 읽는 표)로 저장하고 요약을 출력한다. 실행: uv run python eval/run_verify_eval.py

근거: docs/decisions/0016-verify-facts-and-rewrite.md

이력
2026-12-21  eple  처음 작성 — 검수 평가셋 측정 스크립트
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from newsletter.domain.models import Article, Briefing, Verdict
from newsletter.llm.base import LLMAuthError, LLMError
from newsletter.nodes.fact_check import check_facts
from newsletter.nodes.report import make_report
from newsletter.prompts.verify import CHECKER, verify_user

EVAL_DIR = Path(__file__).resolve().parent
CASES_PATH = EVAL_DIR / "verify_cases.json"
RESULTS_DIR = EVAL_DIR / "results"
_AT = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)  # 지어낸 기사의 발행 시각(고정)


def load_cases(path: Path = CASES_PATH) -> list[dict]:
    """평가셋 JSON을 읽는다."""
    return json.loads(path.read_text(encoding="utf-8"))


def _article(case: dict) -> Article:
    a = case["article"]
    return Article(title=a["title"], url=f"https://example.com/eval/{case['id']}", source=a["source"], at=_AT,
                   summary=a["summary"], kind=a.get("kind", "press"), labels=list(case.get("labels", [])))


def build_briefing(case: dict, rank: int = 0) -> Briefing:
    """평가셋 한 건의 (이미 써 둔) 브리핑을 Briefing으로 만든다."""
    art, b = _article(case), case["briefing"]
    return Briefing(**{**art.model_dump(), "summary": b["summary"], "given": art.summary, "rank": rank,
                       "headline": b["headline"], "why": b["why"], "evidence": b["evidence"], "facts": b["facts"]})


def judge(b: Briefing, llm) -> tuple[str, str, list[str]]:
    """실제 검수 노드와 같은 순서로 판정한다. 돌려주는 값: (판정 pass/fail/error, 떨어진 층 code/meaning/'', 이유).
    LLMAuthError는 그대로 올리고, 그 밖의 LLMError는 판정 'error'로 기록한다."""
    problems = check_facts(b)
    if problems:
        return "fail", "code", problems
    try:
        v = llm.structured(CHECKER, verify_user(b), Verdict)
    except LLMAuthError:
        raise
    except LLMError as e:
        return "error", "", [f"검수 호출 실패: {e}"]
    if v.ok:
        return "pass", "", []
    return "fail", "meaning", v.problems or ["뜻 대조 불합격"]


def _rate(n: int, d: int) -> float:
    return round(n / d, 4) if d else 0.0


def evaluate(cases: list[dict], llm) -> dict:
    """평가셋 전체를 판정하고 지표를 계산한다. 돌려주는 값: {"cases": [...], "metrics": {...}}."""
    rows = []
    for i, c in enumerate(cases):
        verdict, layer, reasons = judge(build_briefing(c, i), llm)
        rows.append({"id": c["id"], "kind": c["kind"], "error_type": c.get("error_type", ""),
                     "expect_layer": c.get("expect_layer", ""), "verdict": verdict, "layer": layer, "reasons": reasons})
    errors = [r for r in rows if r["kind"] == "error"]
    corrects = [r for r in rows if r["kind"] == "correct"]
    caught = [r for r in errors if r["verdict"] == "fail"]
    wrong = [r for r in corrects if r["verdict"] == "fail"]
    match = [r for r in errors if r["verdict"] == "fail" and r["layer"] == r["expect_layer"]]
    metrics = {
        "errors": len(errors), "caught": len(caught), "detection_rate": _rate(len(caught), len(errors)),
        "corrects": len(corrects), "false_positives": len(wrong), "false_positive_rate": _rate(len(wrong), len(corrects)),
        "layer_match": len(match), "layer_match_rate": _rate(len(match), len(errors)),
        "code_caught": sum(r["layer"] == "code" for r in caught), "meaning_caught": sum(r["layer"] == "meaning" for r in caught),
        "call_errors": sum(r["verdict"] == "error" for r in rows),
    }
    return {"cases": rows, "metrics": metrics}


def rewrite_trace(case: dict, llm, max_rewrites: int = 2, first_reasons: list[str] | None = None) -> dict:
    """떨어진 건을 실제 작성 노드로 다시 쓰고 다시 검수한다. 통과하거나 max_rewrites회에 닿으면 멈춘다.
    돌려주는 값: {"id", "first_reasons", "rounds": [{round, headline, summary, verdict, layer, reasons}], "final"}."""
    art = _article(case)
    if first_reasons is None:
        _, _, first_reasons = judge(build_briefing(case), llm)
    report = make_report(llm, 0)
    feedback, rounds, final = list(first_reasons), [], "건너뜀"
    for n in range(1, max_rewrites + 1):
        out = report({"item": art, "rank": 0, "feedback": feedback, "rewrites": n})
        if not out["drafted"]:
            rounds.append({"round": n, "headline": "", "summary": "", "verdict": "excluded", "layer": "",
                           "reasons": out["log"]})
            break
        b = out["drafted"][0]
        verdict, layer, reasons = judge(b, llm)
        rounds.append({"round": n, "headline": b.headline, "summary": b.summary, "verdict": verdict, "layer": layer,
                       "reasons": reasons})
        if verdict == "pass":
            final = "통과"
            break
        feedback = reasons
    return {"id": case["id"], "first_reasons": list(first_reasons), "rounds": rounds, "final": final}


def run(cases: list[dict], llm, max_rewrites: int = 2) -> dict:
    """평가 + 떨어진 틀린 건의 다시 쓰기 기록."""
    res = evaluate(cases, llm)
    by_id = {c["id"]: c for c in cases}
    res["rewrites"] = [rewrite_trace(by_id[r["id"]], llm, max_rewrites, r["reasons"])
                       for r in res["cases"] if r["kind"] == "error" and r["verdict"] == "fail"]
    return res


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def to_markdown(res: dict, provider: str, model: str, when: str) -> str:
    m = res["metrics"]
    lines = [f"# 검수 평가 결과 ({when})", "", f"- LLM: {provider} · {model}", "",
             "## 지표", "",
             f"- 검출률: {m['caught']}/{m['errors']} = {_pct(m['detection_rate'])} (틀린 요약을 잡은 비율)",
             f"- 오탐률: {m['false_positives']}/{m['corrects']} = {_pct(m['false_positive_rate'])} (맞는 요약을 잘못 떨어뜨린 비율)",
             f"- 층 일치: {m['layer_match']}/{m['errors']} = {_pct(m['layer_match_rate'])} (기대한 층에서 잡은 비율)",
             f"- 잡은 층: 코드 {m['code_caught']}건 · 뜻 {m['meaning_caught']}건 / 검수 호출 실패 {m['call_errors']}건", "",
             "## 건별 판정", "", "| id | 종류 | 오류 유형 | 기대 층 | 판정 | 떨어진 층 | 이유 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for r in res["cases"]:
        why = "; ".join(r["reasons"]).replace("|", "/")
        lines.append(f"| {r['id']} | {r['kind']} | {r['error_type'] or '-'} | {r['expect_layer'] or '-'} | {r['verdict']} | {r['layer'] or '-'} | {why or '-'} |")
    lines += ["", "## 다시 쓰기 기록", ""]
    if not res.get("rewrites"):
        lines.append("떨어진 틀린 요약이 없어 다시 쓴 건이 없습니다.")
    for t in res.get("rewrites", []):
        lines += [f"### {t['id']} → 최종: {t['final']}", "", f"- 처음 불합격 이유: {'; '.join(t['first_reasons'])}"]
        for r in t["rounds"]:
            why = "; ".join(r["reasons"]) or "-"
            lines.append(f"- {r['round']}회차 [{r['verdict']}/{r['layer'] or '-'}] 헤드라인: {r['headline']} / 요약: {r['summary']} / 이유: {why}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    from dotenv import load_dotenv
    from newsletter.config.settings import ConfigError, load_settings
    from newsletter.llm.factory import create_client

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    load_dotenv()
    try:
        settings = load_settings()
        llm = create_client(settings.provider, settings.model_override, os.environ)
        print(f"▶ LLM  {llm.provider} · {llm.model}", flush=True)
        max_rewrites = settings.newsletter.max_rewrites
        res = run(load_cases(), llm, max_rewrites)
    except (ConfigError, LLMError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1
    now = datetime.now()
    stamp = now.strftime("%Y%m%d-%H%M")
    RESULTS_DIR.mkdir(exist_ok=True)
    res = {"provider": llm.provider, "model": llm.model, "when": now.strftime("%Y-%m-%d %H:%M"), **res}
    (RESULTS_DIR / f"verify-{stamp}.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    md = to_markdown(res, llm.provider, llm.model, res["when"])
    (RESULTS_DIR / f"verify-{stamp}.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"저장: eval/results/verify-{stamp}.json · .md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
