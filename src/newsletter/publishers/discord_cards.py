"""Discord 웹훅으로 카드 이미지(PNG)와 짧은 글 한 통을 보낸다.

하는 일
1. 멀티파트 한 통을 보낸다: payload_json(username, content, allowed_mentions 차단, attachments) + files[i] PNG(최대 10장).
2. content는 "🗞️ 날짜 드라마 브리핑 · 생성: provider / model", 기사 줄("N. 헤드라인 — <url>"), 보안 경고 줄(최대 5줄 x 120자), 검수 제외 건수 한 줄이며
   2000자를 넘으면 기사 줄을 뒤에서부터 뺀다. 링크는 <>로 감싸 미리보기를 막는다.
3. DRY_RUN이면 카드 수 한 줄만 출력하고 보내지 않는다. 실패는 상태 코드만 담은 PublishError(웹훅 주소 없음).

근거: docs/01-prd.md 5절 · docs/04-security.md 2.2 · D-0011

이력
2026-12-18  eple  처음 작성 — 카드 이미지 발행기
2026-12-21  eple  머리 '드라마 브리핑', 검수 제외 건수 한 줄 (D-0016)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

import requests

from newsletter.domain.models import Briefing, RenderedCard, RunInfo
from newsletter.publishers.base import PublishError
from newsletter.publishers.discord import DETAIL_CHARS, DETAIL_LINES

CONTENT_MAX = 2000
FILE_MAX = 10


def build_content(day: str, briefings: Sequence[Briefing], info: RunInfo, skipped: Sequence[str] = ()) -> str:
    head = f"🗞️ {day} 드라마 브리핑 · 생성: {info.provider} / {info.model}"
    tail: list[str] = []
    if info.security_warnings > 0:
        tail.append(f"⚠️ 보안 경고 {info.security_warnings}건")
        tail += ["- " + " ".join(d.split())[:DETAIL_CHARS] for d in info.security_details[:DETAIL_LINES]]
        rest = info.security_warnings - min(len(info.security_details), DETAIL_LINES)
        if rest > 0:
            tail.append(f"- 외 {rest}건 (로그 확인)")
    if skipped:
        tail.append(f"검수 제외 {len(skipped)}건")
    lines = [f"{i}. {' '.join(b.headline.split())} — <{b.url}>" for i, b in enumerate(briefings, 1)]
    if not briefings:
        lines = ["오늘은 새 소식이 없어요."]

    def join(ls: list[str]) -> str:
        return "\n".join([head, *ls, *tail])

    while lines and len(join(lines)) > CONTENT_MAX:
        lines.pop()
    return join(lines)[:CONTENT_MAX]


class DiscordCardsPublisher:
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
        """Discord로 보낸다. 올리는 오류: PublishError(웹훅 없음, 카드 이미지 없음, 전송 실패·상태 코드)."""
        files = list(images)[:FILE_MAX]
        content = build_content(day, briefings, info, skipped)
        if self._dry_run:
            self._out(f"[dry-run] 카드 {len(files)}장 · 보내지 않음")   # 내용·링크는 run-report.md에서 본다(D-0011)
            return False
        if not self._url:
            raise PublishError("DISCORD_WEBHOOK_URL이 없어 보낼 수 없습니다")
        if not files:
            raise PublishError("보낼 카드 이미지가 없습니다")
        payload = {"username": "eple-lab", "content": content, "allowed_mentions": {"parse": []},
                   "attachments": [{"id": i, "filename": f.filename} for i, f in enumerate(files)]}
        try:
            upload = [(f"files[{i}]", (f.filename, f.path.read_bytes(), "image/png")) for i, f in enumerate(files)]
        except OSError as e:
            raise PublishError(f"카드 이미지를 읽지 못했습니다 ({type(e).__name__})") from None
        try:
            r = self._post(self._url, data={"payload_json": json.dumps(payload, ensure_ascii=False)},
                           files=upload, timeout=60)
        except requests.RequestException as e:
            raise PublishError(f"Discord 전송 실패 ({type(e).__name__})") from None
        if r.status_code >= 300:
            raise PublishError(f"Discord 전송 실패 (상태 코드 {r.status_code})")
        return True
