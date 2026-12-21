"""Publisher 포트와 발행 오류.

하는 일
1. Publisher Protocol(publish(day, briefings, info) -> 실제로 보냈는지)과 PublishError를 정의한다.
2. 구체 발행처(Discord 등)는 가져오지 않는다.

근거: docs/02-enterprise-architecture.md 2.3 · D-0010

이력
2026-12-18  eple  처음 작성 — 발행 포트
2026-12-18  eple  publish에 카드 이미지(images) 인자 추가 (D-0011)
2026-12-21  eple  publish에 skipped 선택 인자 추가 (D-0016)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from newsletter.domain.models import Briefing, RenderedCard, RunInfo


class PublishError(Exception):
    """발행에 실패했을 때. 메시지에 웹훅 주소를 넣지 않는다."""


class Publisher(Protocol):
    def publish(self, day: str, briefings: Sequence[Briefing], info: RunInfo,
                images: Sequence[RenderedCard] = (), skipped: Sequence[str] = ()) -> bool:
        """images는 카드 이미지, skipped는 검수에서 뺀 기사 요약(embed 발행기는 둘 다 쓰지 않는다). 실제로 보냈으면 True, dry-run이라 보내지 않았으면 False.
        올리는 오류: PublishError(웹훅 없음, 전송 실패 — 메시지에 웹훅 주소는 넣지 않는다)."""
        ...
