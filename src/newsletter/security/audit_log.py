"""보안 이벤트를 만들고 logs/security-YYYYMMDD.jsonl과 콘솔에 남긴다.

하는 일
1. Finding과 기사 정보로 SecurityEvent(URL, KST 시각, 80자 문장, 방식, 소스)를 만든다.
2. 파일(JSON Lines, 날짜는 KST)에 주소·문장까지 덧붙이고, 콘솔 경고에는 소스와 방식만 남긴다. 파일을 쓸 수 없어도 실행은 멈추지 않는다.
3. 비밀값은 다루지 않는다.

근거: docs/04-security.md 2.2 · D-0006

이력
2026-12-18  eple  처음 작성 — 보안 로그
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from pathlib import Path

from newsletter.domain.models import Finding, SecurityEvent

KST = timezone(timedelta(hours=9))
_logger = logging.getLogger("newsletter.security")


class AuditLog:
    def __init__(self, log_dir: Path, now: Callable[[], datetime] | None = None) -> None:
        self._dir = log_dir
        self._now = now or (lambda: datetime.now(timezone.utc))

    def make_event(self, finding: Finding, url: str, source: str) -> SecurityEvent:
        t = self._now().astimezone(KST)
        return SecurityEvent(
            url=url,
            time=t.isoformat(timespec="seconds"),
            snippet=finding.snippet[:80],
            method=finding.method,
            source=source,
        )

    def write(self, events: list[SecurityEvent]) -> None:
        """이벤트를 파일에 덧붙이고 콘솔 경고를 남긴다."""
        if not events:
            return
        for ev in events:
            _logger.warning("보안 경고 %s · %s", ev.source, ev.method)   # 주소는 파일에만(공개 로그 보호)
        day = self._now().astimezone(KST).strftime("%Y%m%d")
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            with open(self._dir / f"security-{day}.jsonl", "a", encoding="utf-8") as f:
                for ev in events:
                    f.write(json.dumps(ev.model_dump(), ensure_ascii=False) + "\n")
        except OSError:
            _logger.warning("보안 로그 파일을 쓸 수 없어 콘솔에만 남깁니다")
