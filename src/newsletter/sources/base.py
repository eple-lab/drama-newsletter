"""Source 포트와 HTTP 가져오기 함수 타입.

하는 일
1. Source Protocol(name, fetch(hours) -> RawArticle 목록)을 정의한다. 실패하면 예외를 올린다.
2. 기본 HTTP 함수 http_get(고정 User-Agent, 타임아웃)을 만든다. 테스트는 가짜 함수로 바꿔 끼운다.
3. 태그 제거·보안 검사는 하지 않는다(collect 노드가 한다).

근거: docs/02-enterprise-architecture.md 2.3 · D-0002

이력
2026-12-18  eple  처음 작성 — 소스 포트
2026-12-21  eple  http_get에 headers 인자 추가, User-Agent는 유지 (D-0014)
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol

import requests

from newsletter.domain.models import RawArticle

HttpGet = Callable[..., Any]  # (url, params=None, headers=None) -> requests.Response 같은 객체


class Source(Protocol):
    name: str

    def fetch(self, hours: int) -> list[RawArticle]: ...


def make_http_get(user_agent: str, timeout: int) -> HttpGet:
    """고정 User-Agent와 타임아웃을 가진 GET 함수를 만든다."""

    def http_get(url: str, params: dict | None = None, headers: dict | None = None):
        merged = {**(headers or {}), "User-Agent": user_agent}  # User-Agent는 항상 고정값
        return requests.get(url, params=params, headers=merged, timeout=timeout)

    return http_get
