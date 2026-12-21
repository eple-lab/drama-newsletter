"""네이버 뉴스 검색 API 어댑터. 검색어마다 최근 기사를 RawArticle로 돌려준다.

하는 일
1. 검색어마다 뉴스 검색 API(sort=date)를 부르고, 최근 hours시간 안의 글만 RawArticle(kind=press)로 만든다.
2. 제목의 <b> 태그·엔티티는 지우고, 소개(description)는 원본 그대로 넘긴다(태그 제거는 collect가 한다).
3. 검색어 일부가 실패하면 나머지로 계속하고(검색어만 경고 로그), 전부 실패하면 예외를 올린다.
4. 키(NAVER_CLIENT_ID·NAVER_CLIENT_SECRET)가 없으면 make_naver_source가 None을 돌려준다. 키 값은 로그·예외·repr에 쓰지 않는다.

근거: docs/01-prd.md 5절 ① · D-0014

이력
2026-12-21  eple  처음 작성 — 네이버 뉴스 검색 소스
"""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

from newsletter.config.settings import NaverConfig
from newsletter.domain.models import RawArticle
from newsletter.sources.base import HttpGet
from newsletter.sources.rss import strip_tags

log = logging.getLogger(__name__)

API_URL = "https://openapi.naver.com/v1/search/news.json"


def _parse_date(s: object) -> datetime | None:
    """RFC 822 날짜(Mon, 21 Dec 2026 10:00:00 +0900)를 UTC aware로. 읽을 수 없으면 None."""
    try:
        dt = parsedate_to_datetime(str(s))
    except (TypeError, ValueError, IndexError):
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


class NaverNewsSource:
    def __init__(self, queries: Sequence[str], display: int, client_id: str, client_secret: str,
                 get: HttpGet, name: str = "네이버 뉴스") -> None:
        self.name = name
        self._queries = list(queries)
        self._display = display
        self._id = client_id  # 키는 비공개 칸에만 둔다
        self._secret = client_secret
        self._get = get

    def __repr__(self) -> str:
        return f"NaverNewsSource(name={self.name!r}, queries={self._queries!r})"

    def _search(self, query: str) -> list[dict]:
        r = self._get(API_URL, params={"query": query, "display": self._display, "sort": "date"},
                      headers={"X-Naver-Client-Id": self._id, "X-Naver-Client-Secret": self._secret})
        r.raise_for_status()
        items = r.json()["items"]
        if not isinstance(items, list):
            raise ValueError("items가 목록이 아닙니다")
        return items

    def fetch(self, hours: int) -> list[RawArticle]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        out: list[RawArticle] = []
        seen: set[str] = set()
        failed: list[str] = []
        for q in self._queries:
            try:
                items = self._search(q)
            except Exception as e:  # noqa: BLE001 — 검색어 하나가 실패해도 계속한다
                failed.append(q)
                log.warning("네이버 검색어 실패 [%s] (%s)", q, type(e).__name__)  # 키·응답 내용은 쓰지 않는다
                continue
            for it in items:
                if not isinstance(it, dict):
                    continue
                title = strip_tags(it.get("title"))
                url = (it.get("originallink") or "").strip() or (it.get("link") or "").strip()
                at = _parse_date(it.get("pubDate"))
                if not title or not url or not at or at < cutoff or url in seen:
                    continue
                seen.add(url)
                out.append(RawArticle(title=title, url=url, source=self.name, at=at,
                                      html=it.get("description") or "", kind="press"))
        if self._queries and len(failed) == len(self._queries):
            raise RuntimeError(f"네이버 검색 전부 실패 (검색어 {len(failed)}개)")
        return out


def make_naver_source(env: Mapping[str, str], cfg: NaverConfig, get: HttpGet) -> NaverNewsSource | None:
    """환경변수에 키 두 개가 모두 있으면 소스를 만들고, 하나라도 비면 None."""
    cid = (env.get("NAVER_CLIENT_ID") or "").strip()
    secret = (env.get("NAVER_CLIENT_SECRET") or "").strip()
    if not cid or not secret:
        return None
    return NaverNewsSource(cfg.queries, cfg.display, cid, secret, get)
