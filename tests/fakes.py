"""테스트용 가짜 부품(FakeLLM, FakeSource, FakeResponse, 샘플 만들기).

하는 일
1. 네트워크·LLM 없이 노드와 그래프를 돌릴 수 있게 포트(LLMClient, Source)를 흉내 낸다.
2. 호출 기록(calls)을 남겨 "LLM을 몇 번 불렀는지"를 확인할 수 있게 한다.
3. 실제 구현의 규칙은 여기에 복사하지 않는다.

근거: docs/05-test-strategy.md 1 · D-0002

이력
2026-12-18  eple  처음 작성 — 가짜 부품
2026-12-18  eple  CardEdit 기본 응답, FakeRenderer, 작은 PNG 만들기 추가 (D-0011, D-0012)
2026-12-21  eple  카드 기본 응답에 short, 표지 제목 명사형
2026-12-21  eple  선별 기본 응답을 ScoreSheet(전부 7점)로 바꿈 (D-0015)
2026-12-21  eple  Draft 기본 응답에 evidence(요약 첫 문장)·facts 추가 (D-0016)
"""
from __future__ import annotations

import re
import struct
import zlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

from newsletter.domain.models import (Article, Briefing, CardEdit, CardEditItem, Draft, RawArticle,
                                      ScoreItem, ScoreSheet, Verdict)

FIXTURES = Path(__file__).parent / "fixtures"
KOREAN_DRAFT = Draft(headline="새 모델 공개", summary="새 모델이 공개되었고 가격이 내려갔습니다.",
                     why="API 비용을 다시 계산해 볼 때입니다.", evidence=["근거 문장입니다."], facts=[])
ENGLISH_DRAFT = Draft(headline="New model released", summary="A new model was released with lower prices.",
                      why="Recalculate your API costs.", evidence=["A new model was released."], facts=[])


class FakeLLM:
    """schema 종류별로 응답을 돌려준다. handlers[schema]는 모델 하나 또는 (system, user)를 받는 함수/목록."""

    provider = "fake"
    model = "fake-1"

    def __init__(self, handlers: dict | None = None) -> None:
        self.handlers = handlers or {}
        self.calls: list[tuple[type, str, str]] = []

    def count(self, schema: type) -> int:
        return sum(1 for s, _, _ in self.calls if s is schema)

    def structured(self, system: str, user: str, schema):
        self.calls.append((schema, system, user))
        h = self.handlers.get(schema)
        if isinstance(h, list):
            h = h.pop(0) if len(h) > 1 else h[0]
        if callable(h):
            h = h(system, user)
        if isinstance(h, Exception):
            raise h
        if h is not None:
            return h
        return self._default(system, user, schema)

    @staticmethod
    def _default(system: str, user: str, schema):
        if schema is ScoreSheet:
            idx = [int(m) for m in re.findall(r"^(\d+)\. ", user, re.M)]
            return ScoreSheet(scores=[ScoreItem(index=i, score=7, in_scope=True, official=False, unconfirmed=False,
                                                event=f"사건 {i}", reason="기본") for i in idx])
        if schema is Draft:
            m = re.search(r"\[요약\]\n(.+)", user)
            first = re.split(r"(?<=[.!?。])\s", m.group(1).strip())[0] if m else "근거 문장입니다."
            return KOREAN_DRAFT.model_copy(update={"evidence": [first], "facts": []})
        if schema is Verdict:
            return Verdict(ok=True, problems=[])
        if schema is CardEdit:
            n = len(re.findall(r"^### 기사 \d+", user, re.M))
            return CardEdit(cover_title="오늘의 새 소식 모음", hashtags=["AI뉴스", "개발팀", "브리핑"],
                            items=[CardEditItem(no=i, headline="새 모델 공개", short="새 모델 공개", summary="새 모델이 공개되었어요.",
                                                why="비용을 다시 계산해 봐요.") for i in range(1, n + 1)])
        raise AssertionError(f"처리할 수 없는 스키마 {schema}")


class FakeSource:
    def __init__(self, name: str, items: list[RawArticle] | None = None, error: Exception | None = None) -> None:
        self.name = name
        self._items = items or []
        self._error = error

    def fetch(self, hours: int) -> list[RawArticle]:
        if self._error:
            raise self._error
        return list(self._items)


class FakeResponse:
    def __init__(self, content: bytes = b"", status_code: int = 200, data=None) -> None:
        self.content = content
        self.status_code = status_code
        self._data = data

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._data


def now_utc() -> datetime:
    return datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc)


def raw(i: int, source: str = "S", summary: str | None = None, title: str | None = None) -> RawArticle:
    text = summary if summary is not None else f"This is the received summary number {i} with enough characters to pass the minimum."
    return RawArticle(title=title or f"Title {i}", url=f"https://example.com/{source}/{i}", source=source,
                      at=now_utc() - timedelta(hours=2), html=text)


def article(i: int, summary: str | None = None, source: str = "S") -> Article:
    text = summary if summary is not None else f"This is the received summary number {i} with enough characters to pass the minimum."
    return Article(title=f"Title {i}", url=f"https://example.com/{source}/{i}", source=source,
                   at=now_utc() - timedelta(hours=2), summary=text)


def briefing(i: int = 0, **kw) -> Briefing:
    base = dict(title=f"Title {i}", url=f"https://example.com/{i}", source="S", at=now_utc(), summary="요약입니다.",
                given="given text", headline=f"헤드라인 {i}", why="이유입니다.", rank=i)
    base.update(kw)
    return Briefing(**base)


def tiny_png(width: int = 1, height: int = 1) -> bytes:
    """머리글에 width x height를 적은 작은 PNG(1x1 픽셀 데이터)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00")) + chunk(b"IEND", b""))


class FakeRenderer:
    """HTML을 기록만 하고 작은 PNG를 쓴다. Chrome을 쓰지 않는다."""

    def __init__(self, error: Exception | None = None) -> None:
        self.htmls: list[str] = []
        self._error = error

    def render(self, html: str, out_png: Path) -> None:
        if self._error:
            raise self._error
        self.htmls.append(html)
        Path(out_png).write_bytes(tiny_png())
