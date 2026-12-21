"""환경변수와 config/newsletter.toml을 읽어 검증된 설정 객체로 만든다.

하는 일
1. newsletter.toml(소스·기준·숫자)을 tomllib로 읽고, 환경변수(LLM_PROVIDER 등)를 합쳐 Settings를 만든다.
2. DRY_RUN은 정확히 "0"일 때만 실제 발행으로 본다. 비밀값은 읽기만 하고 출력하지 않는다.
3. .env 읽기(python-dotenv)는 하지 않는다. 진입점이 한다.

근거: docs/02-enterprise-architecture.md 2.2 · D-0005, D-0010, D-0014~0016

이력
2026-12-18  eple  처음 작성 — settings 로더
2026-12-18  eple  LLM_PROVIDER가 비면 claude_cli (D-0003 보완)
2026-12-18  eple  [cards] 길이 규칙과 PUBLISH_STYLE·SAVE_RESULTS 설정 추가 (D-0011)
2026-12-21  eple  [cards] toc_max(TOP 5 목차 제목 글자 수) 추가 (D-0012)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  드라마 전환: rss kind, [select] min_score·rules, [verify] max_rewrites 추가, [hf_papers] 삭제 (D-0014~0016)
2026-12-21  eple  [naver] 설정(queries, display) 추가 (D-0014)
2026-12-21  eple  [select] pass 삭제 — 점수 선별로 예선이 없어짐 (D-0015)
2026-12-21  eple  Actions도 SAVE_RESULTS=1이면 결과 저장(아티팩트로 내려받기) (D-0011 보완)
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
    kind: str  # official(방송사·OTT 공식) / press(매체). 라벨 붙이기에 쓴다 (D-0015)


SOURCE_KINDS = ("official", "press")
MAX_REWRITES_LIMIT = 3  # 다시 쓰기 고리가 길어지지 않게 (D-0016)


@dataclass(frozen=True)
class SelectRules:
    """선별의 코드 규칙(config/newsletter.toml [select.rules]). 값은 [가정] (D-0015)."""

    official_bonus: int
    figure_bonus: int
    unconfirmed_penalty: int
    official_phrases: tuple[str, ...]
    unconfirmed_phrases: tuple[str, ...]
    figure_words: tuple[str, ...]


@dataclass(frozen=True)
class NaverConfig:
    """네이버 뉴스 검색 설정(config/newsletter.toml [naver]). 키는 환경변수에 있다."""

    queries: tuple[str, ...]
    display: int  # 검색어마다 받을 기사 수 (1~100)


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
    target: int
    min_score: float
    criteria: str
    rules: SelectRules
    max_rewrites: int
    rss: tuple[RssConfig, ...]
    naver: NaverConfig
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
        run, http, sel, cd = raw["run"], raw["http"], raw["select"], raw["cards"]
        cfg = NewsletterConfig(
            hours=int(run["hours"]),
            min_summary=int(run["min_summary"]),
            user_agent=str(http["user_agent"]),
            timeout_seconds=int(http["timeout_seconds"]),
            batch=int(sel["batch"]),
            target=int(sel["target"]),
            min_score=float(sel["min_score"]),
            criteria=str(sel["criteria"]),
            rules=_rules(sel["rules"]),
            max_rewrites=int(raw["verify"]["max_rewrites"]),
            rss=tuple(RssConfig(str(r["name"]), str(r["url"]), str(r["kind"])) for r in raw.get("rss", [])),
            naver=_naver(raw["naver"]),
            cards=CardsConfig(
                headline_max=int(cd["headline_max"]),
                toc_max=int(cd.get("toc_max", 18)),
                summary_max=int(cd["summary_max"]),
                why_max=int(cd["why_max"]),
                cover_title_max=int(cd["cover_title_max"]),
                hashtags=int(cd["hashtags"]),
            ),
        )
    except KeyError as e:  # 빠진 칸 이름은 비밀이 아니라 알려 준다
        raise ConfigError(f"newsletter.toml에 '{e.args[0]}' 칸이 없습니다") from None
    except (OSError, ValueError, TypeError, tomllib.TOMLDecodeError) as e:
        raise ConfigError(f"newsletter.toml을 읽을 수 없습니다 ({type(e).__name__})") from None
    _check(cfg)
    return cfg


def _phrases(raw: object) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(p, str) and p.strip() for p in raw):
        raise ValueError("표현 목록은 빈 칸 없는 문자열 목록이어야 합니다")
    return tuple(p.strip() for p in raw)


def _naver(n: Mapping) -> NaverConfig:
    try:
        queries = _phrases(n["queries"])
    except ValueError:
        raise ConfigError("[naver] queries는 빈 칸 없는 문자열 목록이어야 합니다") from None
    return NaverConfig(queries=queries, display=int(n["display"]))


def _rules(r: Mapping) -> SelectRules:
    return SelectRules(
        official_bonus=int(r["official_bonus"]),
        figure_bonus=int(r["figure_bonus"]),
        unconfirmed_penalty=int(r["unconfirmed_penalty"]),
        official_phrases=_phrases(r["official_phrases"]),
        unconfirmed_phrases=_phrases(r["unconfirmed_phrases"]),
        figure_words=_phrases(r["figure_words"]),
    )


def _check(cfg: NewsletterConfig) -> None:
    """값의 범위를 본다. 메시지에는 설정 이름만 쓴다."""
    if not cfg.rss:
        raise ConfigError("newsletter.toml에 [[rss]] 소스가 하나도 없습니다")
    if any(r.kind not in SOURCE_KINDS for r in cfg.rss):
        raise ConfigError(f"[[rss]] kind는 {' / '.join(SOURCE_KINDS)} 중 하나여야 합니다")
    if cfg.target < 1:
        raise ConfigError("[select] target은 1 이상이어야 합니다")
    if not 0 <= cfg.max_rewrites <= MAX_REWRITES_LIMIT:
        raise ConfigError(f"[verify] max_rewrites는 0~{MAX_REWRITES_LIMIT}이어야 합니다")
    if not cfg.naver.queries:
        raise ConfigError("[naver] queries는 비어 있지 않은 목록이어야 합니다")
    if not 1 <= cfg.naver.display <= 100:
        raise ConfigError("[naver] display는 1~100이어야 합니다")
    r = cfg.rules
    if r.official_bonus < 0 or r.figure_bonus < 0:
        raise ConfigError("[select.rules] official_bonus·figure_bonus는 0 이상이어야 합니다")
    if r.unconfirmed_penalty > 0:
        raise ConfigError("[select.rules] unconfirmed_penalty는 0 이하(감점)여야 합니다")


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
    # Actions는 워크플로가 SAVE_RESULTS=1을 줄 때만 저장하고, 결과는 아티팩트로 올린다(저장소에는 커밋하지 않음, 2026-12-21)
    if e.get("GITHUB_ACTIONS") == "true":
        save = e.get("SAVE_RESULTS") == "1"
    else:
        save = e.get("SAVE_RESULTS") != "0"
    return Settings(
        provider=provider,
        model_override=model,
        dry_run=dry_run,
        webhook_url=webhook,
        newsletter=load_newsletter_config(config_path),
        publish_style=style,
        save_results=save,
    )
