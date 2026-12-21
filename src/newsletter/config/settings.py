"""환경변수와 config/newsletter.toml을 읽어 검증된 설정 객체로 만든다.

하는 일
1. newsletter.toml(소스·기준·숫자)을 tomllib로 읽고, 환경변수(LLM_PROVIDER 등)를 합쳐 Settings를 만든다.
2. DRY_RUN은 정확히 "0"일 때만 실제 발행으로 본다. 비밀값은 읽기만 하고 출력하지 않는다.
3. .env 읽기(python-dotenv)는 하지 않는다. 진입점이 한다.

근거: docs/02-enterprise-architecture.md 2.2 · D-0005, D-0010

이력
2026-12-18  eple  처음 작성 — settings 로더
2026-12-18  eple  LLM_PROVIDER가 비면 claude_cli (D-0003 보완)
2026-12-18  eple  [cards] 길이 규칙과 PUBLISH_STYLE·SAVE_RESULTS 설정 추가 (D-0011)
2026-12-21  eple  [cards] toc_max(TOP 5 목차 제목 글자 수) 추가 (D-0012)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[3] / "config" / "newsletter.toml"


class ConfigError(Exception):
    """설정이 잘못되었을 때. 메시지에는 변수 이름만 쓰고 값은 쓰지 않는다."""


@dataclass(frozen=True)
class RssConfig:
    name: str
    url: str


@dataclass(frozen=True)
class CardsConfig:
    """카드뉴스 글자 수 규칙(config/newsletter.toml [cards])."""

    headline_max: int
    toc_max: int
    summary_max: int
    why_max: int
    cover_title_max: int
    hashtags: int


@dataclass(frozen=True)
class NewsletterConfig:
    hours: int
    min_summary: int
    user_agent: str
    timeout_seconds: int
    batch: int
    pass_n: int
    target: int
    criteria: str
    rss: tuple[RssConfig, ...]
    hf_limit: int
    hf_min_upvotes: int
    cards: CardsConfig


PUBLISH_STYLES = ("cards", "embed")


@dataclass(frozen=True)
class Settings:
    provider: str
    model_override: str | None
    dry_run: bool
    webhook_url: str | None
    newsletter: NewsletterConfig
    publish_style: str = "cards"
    save_results: bool = True


def load_newsletter_config(path: Path | None = None) -> NewsletterConfig:
    """toml 파일을 읽어 NewsletterConfig로 만든다. 올리는 오류: ConfigError(파일이 없거나 형식이 틀림)."""
    target = path or DEFAULT_CONFIG_PATH
    try:
        with open(target, "rb") as f:
            raw = tomllib.load(f)
        run, http, sel, hf = raw["run"], raw["http"], raw["select"], raw["hf_papers"]
        cd = raw["cards"]
        return NewsletterConfig(
            hours=int(run["hours"]),
            min_summary=int(run["min_summary"]),
            user_agent=str(http["user_agent"]),
            timeout_seconds=int(http["timeout_seconds"]),
            batch=int(sel["batch"]),
            pass_n=int(sel["pass"]),
            target=int(sel["target"]),
            criteria=str(sel["criteria"]),
            rss=tuple(RssConfig(str(r["name"]), str(r["url"])) for r in raw.get("rss", [])),
            hf_limit=int(hf["limit"]),
            hf_min_upvotes=int(hf["min_upvotes"]),
            cards=CardsConfig(
                headline_max=int(cd["headline_max"]),
                toc_max=int(cd.get("toc_max", 18)),
                summary_max=int(cd["summary_max"]),
                why_max=int(cd["why_max"]),
                cover_title_max=int(cd["cover_title_max"]),
                hashtags=int(cd["hashtags"]),
            ),
        )
    except (OSError, KeyError, ValueError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"newsletter.toml을 읽을 수 없습니다 ({type(e).__name__})") from None


def load_settings(env: Mapping[str, str] | None = None, config_path: Path | None = None) -> Settings:
    """환경변수(env 기본값은 os.environ)와 toml로 Settings를 만든다. 올리는 오류: ConfigError(값이 틀림, DRY_RUN=0인데 웹훅 없음)."""
    e = os.environ if env is None else env
    # 비어 있으면 로컬 개발용 claude_cli (eple 결정 2026-12-18). Actions는 워크플로가 anthropic을 넣는다
    provider = (e.get("LLM_PROVIDER") or "").strip() or "claude_cli"
    model = (e.get("LLM_MODEL") or "").strip() or None
    webhook = (e.get("DISCORD_WEBHOOK_URL") or "").strip() or None
    dry_run = e.get("DRY_RUN") != "0"
    if not dry_run and not webhook:
        raise ConfigError("DRY_RUN=0 이지만 환경변수 DISCORD_WEBHOOK_URL이 비어 있습니다")
    style = (e.get("PUBLISH_STYLE") or "").strip().lower() or "cards"
    if style not in PUBLISH_STYLES:
        raise ConfigError("PUBLISH_STYLE은 cards 또는 embed 중 하나여야 합니다")
    # 결과 저장은 로컬에서만: SAVE_RESULTS=0이거나 GitHub Actions면 저장하지 않는다 (D-0011)
    save = e.get("SAVE_RESULTS") != "0" and e.get("GITHUB_ACTIONS") != "true"
    return Settings(
        provider=provider,
        model_override=model,
        dry_run=dry_run,
        webhook_url=webhook,
        newsletter=load_newsletter_config(config_path),
        publish_style=style,
        save_results=save,
    )
