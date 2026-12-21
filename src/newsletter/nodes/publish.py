"""⑥ 발행 노드: 검수를 통과한 브리핑과 카드뉴스를 발행 파이프라인에 넘긴다.

하는 일
1. verified·card_news와 실행 정보(프로바이더·모델·보안 경고 수와 내용)를 OutputPipeline에 넘긴다. 기사가 0건이어도 넘긴다(빈 날 카드).
2. 로그에 건수와 보냄/dry-run을 남기고, 결과를 저장했으면 폴더 이름을, 보안 경고가 있으면 요약 줄을 남긴다.
3. 카드 그리기·저장·전송은 파이프라인이 한다. 전송 실패는 PublishError로 그대로 올린다.

근거: docs/01-prd.md 5절 ⑥ · D-0010 · D-0011

이력
2026-12-18  eple  처음 작성 — 발행 노드
2026-12-18  eple  보안 경고 내용을 RunInfo로 넘김 (D-0006 보완)
2026-12-18  eple  카드 편집 노드가 생겨 ⑤→⑥, 발행 파이프라인(카드·저장)으로 위임 (D-0011)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  선별 기록(scored)을 발행 파이프라인에 넘김 (D-0015)
2026-12-21  eple  건너뛴 기사(skipped)도 넘김 (D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone

from newsletter.delivery.output import OutputPipeline
from newsletter.domain.models import RunInfo
from newsletter.domain.state import BriefState

KST = timezone(timedelta(hours=9))


def make_publish(output: OutputPipeline, provider: str, model: str,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
    """publish 노드를 만든다. 올리는 오류: PublishError(OutputPipeline에서 그대로)."""
    def publish(state: BriefState) -> dict:
        verified = state["verified"]
        events = state["security_events"]
        warnings = len(events)
        details = [f"[{ev.get('source', '')}] {ev.get('method', '')} · {ev.get('snippet', '')}" for ev in events]
        info = RunInfo(provider=provider, model=model, security_warnings=warnings, security_details=details)
        t = now().astimezone(KST)
        res = output.deliver(t, t.strftime("%Y-%m-%d"), verified, state.get("card_news"), info, state["log"], state.get("scored", []), state.get("skipped", []),
                             state.get("verify_details", []), events)
        count = f"{len(verified)}건" if verified else "새 소식 없음"
        log = [f"⑥ 발행   {count} · {'보냄' if res.sent else 'dry-run'}"]
        if res.saved_dir is not None:
            log.append(f"   결과 저장 result/{res.saved_dir.name}")
        log += [f"   {n}" for n in res.notes]
        if warnings:
            log.append(f"   보안 경고 {warnings}건이 있었습니다 (logs/security-*.jsonl 확인)")
        return {"log": log}

    return publish
