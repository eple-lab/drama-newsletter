"""① 수집 노드: 소스에서 기사를 모으고 검사해 후보를 만든다.

하는 일
1. 소스마다 fetch를 부르고, 실패한 소스는 건너뛰며 "응답 없음 [이름]"을 로그에 남긴다.
2. 태그를 지우기 전 원본 HTML에서 숨김 텍스트·지시문 패턴을 검사한다. 걸린 글은 후보에서 빼고 보안 로그를 남긴다.
3. 입력 검사(http/https만, 제목 300자, 요약 1000자, 미래 1시간 넘는 날짜 버림) 후 중복을 제거한다.
4. LLM은 부르지 않는다.

근거: docs/01-prd.md 5절 ① · docs/04-security.md 2.2, 3 · D-0004, D-0006

이력
2026-12-18  eple  처음 작성 — 수집 노드(보안 검사 포함)
2026-12-21  eple  기사의 kind(official/press)를 Article로 넘김 (D-0014)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timedelta, timezone

from newsletter.domain.models import Article, RawArticle
from newsletter.domain.state import BriefState
from newsletter.security.audit_log import AuditLog
from newsletter.security.hidden_text import find_hidden
from newsletter.security.patterns import find_patterns
from newsletter.sources.base import Source
from newsletter.sources.dedup import drop_duplicates
from newsletter.sources.rss import strip_tags

TITLE_MAX, SUMMARY_MAX = 300, 1000


def to_article(raw: RawArticle, now: datetime) -> Article | None:
    """입력 검사와 태그 제거를 거쳐 Article로 만든다. 통과하지 못하면 None."""
    if not raw.url.lower().startswith(("http://", "https://")):
        return None
    if raw.at > now + timedelta(hours=1):
        return None
    title = strip_tags(raw.title)[:TITLE_MAX]
    if not title:
        return None
    return Article(title=title, url=raw.url, source=raw.source, at=raw.at,
                   summary=strip_tags(raw.html)[:SUMMARY_MAX], kind=raw.kind)


def make_collect(sources: Sequence[Source], audit: AuditLog,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)):
    """소스 목록과 보안 로그를 주입받아 collect 노드 함수를 만든다."""

    def collect(state: BriefState) -> dict:
        hours = state["hours"]
        items: list[Article] = []
        dead: list[str] = []
        events = []
        for src in sources:
            try:
                raws = src.fetch(hours)
            except Exception:  # noqa: BLE001 — 소스 하나가 실패해도 계속한다
                dead.append(src.name)
                continue
            for raw in raws:
                findings = find_hidden(raw.html) + find_hidden(raw.title)
                findings += find_patterns(strip_tags(raw.title) + "\n" + strip_tags(raw.html))
                if findings:
                    events += [audit.make_event(f, raw.url, raw.source) for f in findings]
                    continue
                art = to_article(raw, now())
                if art:
                    items.append(art)
        audit.write(events)
        items = drop_duplicates(items)

        log = [f"① 수집   최근 {hours}시간 · {len(items)}건"]
        log += [f"   응답 없음 [{name}]" for name in dead]
        if sources and len(dead) == len(sources):
            log.append("   전체 소스 실패 — 0건으로 진행합니다")
        counts: dict[tuple[str, str], int] = {}
        for e in events:
            counts[(e.source, e.method)] = counts.get((e.source, e.method), 0) + 1
        log += [f"   보안 경고 {s} · {m} {k}건" for (s, m), k in counts.items()]   # 주소·문장은 로컬 파일에만
        return {"collected": items, "log": log, "security_events": [e.model_dump() for e in events]}

    return collect
