"""발행 앞단 조립: 카드 그리기 → 결과 저장 → 발행.

하는 일
1. style이 cards이거나 결과를 저장할 때 카드 HTML을 PNG로 그린다(임시 폴더). 그리기 실패는 cards일 때만 실행을 멈춘다.
2. 저장이 켜져 있으면 ResultStore로 result/ 폴더에 쓴다(dry-run에서도 저장). 선별 기록(scored), 검수 상세, 보안 경고도 함께 넘긴다(run-report.md용).
3. Publisher에 브리핑과 카드 이미지를 넘겨 보낸다. 노드(publish)는 이 클래스만 부른다.

근거: docs/02-enterprise-architecture.md 2.3 · D-0011

이력
2026-12-18  eple  처음 작성 — 발행 파이프라인
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  선별 기록(scored)을 저장소에 넘김 (D-0015)
2026-12-21  eple  건너뛴 기사(skipped)를 저장소와 발행기에 넘김 (D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from newsletter.cards.renderer import CardRenderer, RenderError
from newsletter.cards.template import build_cards
from newsletter.config.settings import CardsConfig
from newsletter.domain.models import Briefing, CardNews, RenderedCard, RunInfo, Scored
from newsletter.publishers.base import PublishError, Publisher
from newsletter.storage.result_store import ResultStore


@dataclass
class DeliveryResult:
    sent: bool
    saved_dir: Path | None = None
    notes: list[str] = field(default_factory=list)


class OutputPipeline:
    def __init__(self, publisher: Publisher, style: str, cards_cfg: CardsConfig,
                 renderer: CardRenderer | None = None, store: ResultStore | None = None) -> None:
        self._publisher = publisher
        self._style = style
        self._cfg = cards_cfg
        self._renderer = renderer
        self._store = store

    def deliver(self, now: datetime, day: str, verified: Sequence[Briefing], news: CardNews | None,
                info: RunInfo, log: Sequence[str], scored: Sequence[Scored] = (), skipped: Sequence[str] = (),
                verify_details: Sequence[dict] = (), security_events: Sequence[dict] = ()) -> DeliveryResult:
        """렌더 → 저장 → 발행. 올리는 오류: PublishError(cards 방식에서 렌더 실패, 전송 실패)."""
        notes: list[str] = []
        need_cards = (self._style == "cards" or self._store is not None) and news is not None
        with tempfile.TemporaryDirectory(prefix="cards-") as tmp:
            rendered: list[RenderedCard] = []
            if need_cards:
                if self._renderer is None:
                    raise PublishError("카드를 그릴 렌더러가 없습니다")
                try:
                    for c in build_cards(news, day, self._cfg):
                        out = Path(tmp) / f"{c.name}.png"
                        self._renderer.render(c.html, out)
                        rendered.append(RenderedCard(filename=f"{c.name}.png", path=out))
                except RenderError as e:
                    if self._style == "cards":
                        raise PublishError(str(e)) from None
                    rendered = []
                    notes.append(f"카드를 그리지 못해 이미지 없이 진행했습니다 ({e})")
            saved = None
            if self._store is not None and news is not None:
                saved = self._store.save(now, day, info, log, verified, news, rendered, scored, skipped,
                                         verify_details, security_events, getattr(self._publisher, "dry_run", None))
            sent = self._publisher.publish(day, verified, info, rendered if self._style == "cards" else (), skipped)
        return DeliveryResult(sent=sent, saved_dir=saved, notes=notes)
