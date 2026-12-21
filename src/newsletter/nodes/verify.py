"""④ 검수 노드: 코드 대조(수치·이름·근거 문장)와 뜻 대조(LLM)로 브리핑을 검수하고, 불합격은 다시 쓰기로 돌린다.

하는 일
1. 이번 차례(round)에 작성된 초안만 본다. 먼저 코드 대조를 하고, 문제가 없을 때만 작성과 다른 호출로 뜻 대조(Verdict)를 한다.
2. 통과한 기사는 이전 verified에 더해 rank 순으로 돌려준다. 불합격은 max_rewrites 안이면 rewrite에 이유와 함께 담고, 넘으면 skipped에 남긴다.
3. 검수 호출이 실패한 기사는 다시 쓰지 않고 건너뛴다. 로그에는 차례·건수와 "소스 · 선별 #n · 사유 코드"만 남기고, 이유 문장 전부는 verify_details에 담는다(D-0011).

근거: docs/01-prd.md 5절 ④ · D-0009, D-0016

이력
2026-12-18  eple  처음 작성 — 검수 노드
2026-12-20  eple  인증 실패(LLMAuthError)는 건너뛰지 않고 그대로 올림
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  코드 대조 추가, 불합격은 다시 쓰기(rewrite)·건너뛰기(skipped), 차례(round) 도입 (D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

from collections import Counter

from newsletter.domain.models import Verdict
from newsletter.domain.state import BriefState
from newsletter.llm.base import LLMClient, LLMAuthError, LLMError
from newsletter.nodes.fact_check import check_facts_coded
from newsletter.prompts.verify import CHECKER, verify_user


def make_verify(llm: LLMClient, max_rewrites: int):
    """verify 노드를 만든다. 올리는 오류: LLMAuthError(그대로). 그 밖의 LLMError는 기사 단위로 건너뛴다.

    로그에는 제목·이유 문장 없이 "소스 · 선별 #n · 사유 코드"만 남기고(공개 Actions 로그, D-0011),
    이유 문장 전부는 verify_details에 담아 run-report.md로 보낸다.
    """
    def verify(state: BriefState) -> dict:
        rnd = state.get("round", 0)
        mine = sorted((b for b in state["drafted"] if b.rewrites == rnd), key=lambda b: b.rank)
        passed, rewrite, skipped, notes, details = [], [], [], [], []

        def detail(b, result: str, layer: str, codes: list[str], problems: list[str]) -> None:
            details.append({"round": rnd + 1, "rank": b.rank, "source": b.source, "title": b.title, "headline": b.headline,
                            "result": result, "layer": layer, "codes": codes, "problems": problems, "rewrites": b.rewrites})

        for b in mine:
            who = f"{b.source} · 선별 #{b.rank + 1}"
            coded = check_facts_coded(b)
            layer, codes, problems, label = "code", [c for c, _ in coded], [m for _, m in coded], ""
            if coded:
                counts = Counter(codes)
                label = "[코드] " + ", ".join(f"{c} {k}" for c, k in counts.items())
                codes = list(counts)
            else:
                try:
                    v = llm.structured(CHECKER, verify_user(b), Verdict)
                except LLMAuthError:
                    raise  # 키 문제는 건너뛰지 않고 바로 멈춘다
                except LLMError:
                    skipped.append(f"{who} · 검수 호출 실패")
                    notes.append(f"   검수 실패 {who} · 호출 오류")   # 오류 메시지는 로그에 넣지 않는다
                    detail(b, "call_error", "meaning", [], [])
                    continue
                if v.ok:
                    passed.append(b)
                    detail(b, "pass", "", [], [])
                    continue
                layer, codes, problems = "meaning", list(dict.fromkeys(v.kinds)) or ["기타"], v.problems or ["뜻 대조 불합격"]
                label = "[뜻] " + "·".join(codes)
            if b.rewrites < max_rewrites:
                rewrite.append({"url": b.url, "rank": b.rank, "feedback": problems, "rewrites": b.rewrites + 1})
                notes.append(f"   불합격 {who} · {label} → 다시 쓰기")
                detail(b, "rewrite", layer, codes, problems)
            else:
                skipped.append(f"{who} · 다시 쓰기 {b.rewrites}회 뒤 불합격: {', '.join(codes)}")
                notes.append(f"   불합격 {who} · {label} → 건너뜀")
                detail(b, "skip", layer, codes, problems)
        verified = sorted([*state.get("verified", []), *passed], key=lambda b: b.rank)
        head = (f"④ 검수 {rnd + 1}차   {len(mine)}건 → 통과 {len(passed)} · 다시 쓰기 {len(rewrite)} · 건너뜀 {len(skipped)}")
        return {"verified": verified, "rewrite": rewrite, "round": rnd + 1, "skipped": skipped, "log": [head, *notes],
                "verify_details": details}

    return verify
