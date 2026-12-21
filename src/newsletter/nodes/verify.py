"""④ 검수 노드: 브리핑이 받은 요약에서 뒷받침되는지 뜻으로 대조한다.

하는 일
1. 작성과 다른 호출로 받은 요약·headline·summary·why를 LLM에 보여 주고 Verdict를 받는다.
2. 통과한 기사만 verified에 담고(작성 때의 순서대로), 불합격은 이유와 함께 로그에 남긴다.
3. 검수 호출이 실패한 기사는 통과시키지 않고 제외한다.

근거: docs/01-prd.md 5절 ④ · D-0009

이력
2026-12-18  eple  처음 작성 — 검수 노드
2026-12-20  eple  인증 실패(LLMAuthError)는 건너뛰지 않고 그대로 올림
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

from newsletter.domain.models import Verdict
from newsletter.domain.state import BriefState
from newsletter.llm.base import LLMClient, LLMAuthError, LLMError
from newsletter.prompts.verify import CHECKER, verify_user


def make_verify(llm: LLMClient):
    """verify 노드를 만든다. 올리는 오류: LLMAuthError(그대로). 그 밖의 LLMError는 기사 단위로 건너뛰거나 대체한다."""
    def verify(state: BriefState) -> dict:
        drafted = sorted(state["drafted"], key=lambda b: b.rank)
        kept, notes = [], []
        for b in drafted:
            try:
                v = llm.structured(CHECKER, verify_user(b), Verdict)
            except LLMAuthError:
                raise  # 키 문제는 건너뛰지 않고 바로 멈춘다
            except LLMError as e:
                notes.append(f"   검수 실패 {b.source} · {b.headline} · {e}")
                continue
            if v.ok:
                kept.append(b)
            else:
                notes.append(f"   불합격 {b.source} · {b.headline} · {v.problems}")
        return {"verified": kept, "log": [f"④ 검수   {len(drafted)} → {len(kept)}건"] + notes}

    return verify
