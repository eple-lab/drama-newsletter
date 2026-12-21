"""진입점: 설정 검증 → LLM 만들기 → 그래프 실행 → 로그 출력.

하는 일
1. .env를 읽고(없어도 됨) 설정을 검증한 뒤 LLM 클라이언트를 만든다. 첫 줄에 "▶ LLM  <provider> · <model>"을 출력한다.
2. PUBLISH_STYLE(cards|embed)에 따라 발행기를 고르고, 카드를 그리거나 저장하면 Chrome이 있는지 먼저 확인한다(없으면 CHROME_PATH 안내).
3. 소스·발행기를 만들어 그래프를 실행하고, 단계별 로그를 출력한다.
4. 설정·LLM·발행 오류는 한국어 한 줄(비밀값 없음)로 알리고 종료 코드 1로 끝낸다.

근거: docs/02-enterprise-architecture.md 2.2 · D-0005, D-0010

이력
2026-12-18  eple  처음 작성 — 진입점
2026-12-18  eple  PUBLISH_STYLE·SAVE_RESULTS, Chrome 확인, 발행 파이프라인 조립 (D-0011)
2026-12-21  eple  소스 kind, 네이버 소스(키가 있을 때만), run_graph로 recursion_limit 명시 (D-0014, D-0016)
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from langgraph.errors import GraphRecursionError

from newsletter.cards.renderer import ChromeRenderer, require_chrome
from newsletter.config.settings import ConfigError, load_settings
from newsletter.delivery.output import OutputPipeline
from newsletter.graph.builder import Dependencies, run_graph
from newsletter.llm.base import LLMError
from newsletter.llm.factory import create_client
from newsletter.publishers.base import PublishError
from newsletter.publishers.discord import DiscordPublisher
from newsletter.publishers.discord_cards import DiscordCardsPublisher
from newsletter.security.audit_log import AuditLog
from newsletter.sources.base import make_http_get
from newsletter.sources.naver_news import make_naver_source
from newsletter.sources.rss import RssSource
from newsletter.storage.result_store import ResultStore

REPO_ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m newsletter",
        description="드라마 뉴스레터 에이전트: 수집 → 선별 → 작성 → 검수 → 발행(Discord). "
                    "설정은 환경변수(.env)와 config/newsletter.toml.")
    parser.add_argument("--hours", type=int, default=None, help="최근 몇 시간의 기사를 모을지 (기본: 설정 파일 값)")
    args = parser.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    load_dotenv()

    try:
        settings = load_settings()
        llm = create_client(settings.provider, settings.model_override, os.environ)
        print(f"▶ LLM  {llm.provider} · {llm.model}", flush=True)
        cfg = settings.newsletter
        get = make_http_get(cfg.user_agent, cfg.timeout_seconds)
        sources = [RssSource(r.name, r.url, get, r.kind) for r in cfg.rss]
        naver = make_naver_source(os.environ, cfg.naver, get)
        if naver is None:
            print("▶ 네이버 뉴스  키 없음(NAVER_CLIENT_ID·NAVER_CLIENT_SECRET) → 건너뜀", flush=True)
        else:
            sources.append(naver)
            print(f"▶ 네이버 뉴스  검색어 {len(cfg.naver.queries)}개", flush=True)
        needs_chrome = settings.publish_style == "cards" or settings.save_results
        renderer = ChromeRenderer(require_chrome(os.environ)) if needs_chrome else None
        if settings.publish_style == "cards":
            publisher = DiscordCardsPublisher(settings.webhook_url, settings.dry_run)
        else:
            publisher = DiscordPublisher(settings.webhook_url, settings.dry_run)
        store = ResultStore(REPO_ROOT / "result") if settings.save_results else None
        output = OutputPipeline(publisher, settings.publish_style, cfg.cards, renderer, store)
        deps = Dependencies(
            sources=sources, llm=llm, output=output,
            audit=AuditLog(REPO_ROOT / "logs"), config=cfg)
        result = run_graph(deps, args.hours or cfg.hours)
    except GraphRecursionError:
        print("오류: 그래프가 단계 한도(recursion_limit)를 넘어 멈췄습니다. 다시 쓰기 고리를 확인하세요.", file=sys.stderr)
        return 1
    except (ConfigError, LLMError, PublishError) as e:
        print(f"오류: {e}", file=sys.stderr)
        return 1

    for line in result["log"]:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
