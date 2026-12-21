"""Discord 웹훅으로 embed 카드를 만들어 보낸다.

하는 일
1. 머리말 카드 1장(footer에 생성: provider / model, 보안 경고 n건과 내용 최대 5줄) + 기사 카드 n장을 만든다. 기사가 0건이면 "새 소식 없음" 카드 1장.
2. 한도(제목 256, 설명 4096, 카드 10개, 전체 5800자)를 지키고, 넘으면 뒤에서부터 뺀다. allowed_mentions로 멘션을 막는다.
3. DRY_RUN이면 건수 한 줄만 출력하고 보내지 않는다. 실패는 상태 코드만 담은 PublishError로 알린다(웹훅 주소는 쓰지 않는다).

근거: docs/01-prd.md 5절 ⑤ · docs/04-security.md 2.2 · D-0010

이력
2026-12-18  eple  처음 작성 — 참고 노트북의 build_embeds/send 이식
2026-12-18  eple  footer에 보안 경고 내용(최대 5줄) 표시 (D-0006 보완)
2026-12-18  eple  포트에 맞춰 images 인자를 받고 무시 (D-0011)
2026-12-21  eple  머리 제목 '드라마 브리핑', publish가 skipped 인자를 받고 무시 (D-0016)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import timedelta, timezone
from typing import Any

import requests

from newsletter.domain.models import Briefing, RenderedCard, RunInfo
from newsletter.publishers.base import PublishError

KST = timezone(timedelta(hours=9))
TITLE_MAX, DESC_MAX, EMBED_MAX = 256, 4096, 10
TOTAL_MAX = 5800


def embed_size(embeds: list[dict]) -> int:
    """카드 전체의 글자 수."""
    return sum(len(e.get("title", "")) + len(e.get("description", "")) + len(e.get("footer", {}).get("text", ""))
               for e in embeds)


FOOTER_MAX = 2048          # Discord footer 한도
DETAIL_LINES, DETAIL_CHARS = 5, 120


def footer_text(info: RunInfo) -> str:
    """머리말 footer: 프로바이더·모델, 보안 경고 건수와 내용(최대 5줄, 줄마다 120자)."""
    text = f"생성: {info.provider} / {info.model}"
    if info.security_warnings > 0:
        text += f" · 보안 경고 {info.security_warnings}건"
        for d in info.security_details[:DETAIL_LINES]:
            text += "\n- " + " ".join(d.split())[:DETAIL_CHARS]   # 줄바꿈 제거, 길이 제한
        rest = info.security_warnings - min(len(info.security_details), DETAIL_LINES)
        if rest > 0:
            text += f"\n- 외 {rest}건 (로그 확인)"
    return text[:FOOTER_MAX]


def _assemble(day: str, arts: Sequence[Briefing], info: RunInfo) -> list[dict]:
    header = {"title": f"🗞️ {day} · 드라마 브리핑", "description": f"오늘은 {len(arts)}건을 골랐습니다.",
              "footer": {"text": footer_text(info)}}
    embeds = [header]
    for i, a in enumerate(arts, 1):
        embeds.append({
            "title": f"{i}. {a.headline}"[:TITLE_MAX],
            "description": f"{a.summary}\n\n💡 **{a.why}**"[:DESC_MAX],
            "url": a.url,
            "footer": {"text": f"{a.source} · {a.at.astimezone(KST).strftime('%m-%d %H:%M')}"[:2048]},
        })
    return embeds


def build_embeds(day: str, briefings: Sequence[Briefing], info: RunInfo) -> list[dict]:
    """브리핑 목록을 Discord 카드 목록으로 바꾼다. 한도를 넘으면 뒤의 기사부터 뺀다."""
    if not briefings:
        return [{"title": f"🗞️ {day}"[:TITLE_MAX], "description": "오늘은 새 소식이 없습니다.",
                 "footer": {"text": footer_text(info)}}]
    arts = list(briefings)
    embeds = _assemble(day, arts, info)
    while arts and (len(embeds) > EMBED_MAX or embed_size(embeds) > TOTAL_MAX):
        arts.pop()
        embeds = _assemble(day, arts, info)
    return embeds


class DiscordPublisher:
    def __init__(self, webhook_url: str | None, dry_run: bool = True,
                 post: Callable[..., Any] = requests.post, out: Callable[[str], None] = print) -> None:
        self._url = webhook_url
        self._dry_run = dry_run
        self._post = post
        self._out = out

    @property
    def dry_run(self) -> bool:
        return self._dry_run

    def publish(self, day: str, briefings: Sequence[Briefing], info: RunInfo,
                images: Sequence[RenderedCard] = (), skipped: Sequence[str] = ()) -> bool:
        """Discord로 보낸다. 올리는 오류: PublishError(웹훅 없음, 전송 실패·상태 코드)."""
        embeds = build_embeds(day, briefings, info)
        if self._dry_run:
            self._out(f"[dry-run] 기사 {len(briefings)}건 · 보내지 않음")   # 내용·링크는 run-report.md에서 본다(D-0011)
            return False
        if not self._url:
            raise PublishError("DISCORD_WEBHOOK_URL이 없어 보낼 수 없습니다")
        payload = {"username": "편집실", "embeds": embeds, "allowed_mentions": {"parse": []}}
        try:
            r = self._post(self._url, json=payload, timeout=20)
        except requests.RequestException as e:
            raise PublishError(f"Discord 전송 실패 ({type(e).__name__})") from None
        if r.status_code >= 300:
            raise PublishError(f"Discord 전송 실패 (상태 코드 {r.status_code})")
        return True
