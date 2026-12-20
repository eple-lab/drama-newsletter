"""설정과 LLM 팩토리 단위 테스트 U-16, U-17, C-10.

하는 일
1. DRY_RUN은 정확히 "0"일 때만 실제 발행이 되는지, toml이 읽히는지 확인한다.
2. 키 없는 프로바이더·알 수 없는 프로바이더가 시작할 때 실패하고 메시지에 변수 이름만 있는지 확인한다.
3. 기본 모델과 LLM_MODEL 덮어쓰기, Actions에서 claude_cli 거부를 확인한다.

근거: docs/05-test-strategy.md 2 (U-16, U-17) · D-0003, D-0010

이력
2026-12-18  eple  처음 작성 — 설정·팩토리 테스트
2026-12-18  eple  PUBLISH_STYLE·[cards] 설정 테스트 추가 (D-0011)
2026-12-20  eple  모르는 프로바이더 예를 openai → mistral (openai 지원 추가)
"""
import pytest

from newsletter.config.settings import ConfigError, load_settings
from newsletter.llm.factory import create_client


@pytest.mark.parametrize("value,expected_dry", [(None, True), ("", True), ("1", True), ("true", True), ("00", True), ("0", False)])
def test_dry_run_only_when_exactly_zero(value, expected_dry):
    env = {"LLM_PROVIDER": "anthropic", "DISCORD_WEBHOOK_URL": "https://h.example/x"}
    if value is not None:
        env["DRY_RUN"] = value
    assert load_settings(env).dry_run is expected_dry


def test_real_send_requires_webhook():
    with pytest.raises(ConfigError) as ei:
        load_settings({"LLM_PROVIDER": "anthropic", "DRY_RUN": "0"})
    assert "DISCORD_WEBHOOK_URL" in str(ei.value)


def test_toml_loaded():
    cfg = load_settings({"LLM_PROVIDER": "anthropic"}).newsletter
    assert (cfg.batch, cfg.pass_n, cfg.target, cfg.min_summary, cfg.hours, cfg.hf_min_upvotes) == (40, 8, 5, 60, 24, 10)
    assert [r.name for r in cfg.rss] == ["OpenAI", "Google AI", "TechCrunch", "The Verge", "AI타임스"]
    assert "국내 개발팀" in cfg.criteria


def test_missing_provider_defaults_to_claude_cli():
    # eple 결정(2026-12-18): 비어 있으면 로컬 개발용 claude_cli
    assert load_settings({}).provider == "claude_cli"
    assert load_settings({"LLM_PROVIDER": "  "}).provider == "claude_cli"


def test_u16_missing_key_names_variable_only():
    with pytest.raises(ConfigError) as ei:
        create_client("anthropic", None, {})
    assert "ANTHROPIC_API_KEY" in str(ei.value)
    with pytest.raises(ConfigError) as ei2:
        create_client("google", None, {})
    assert "GEMINI_API_KEY" in str(ei2.value)


def test_u17_unknown_provider_fails():
    # openai는 2026-12-20 지원 프로바이더가 되어, 모르는 이름의 예를 바꿨다
    with pytest.raises(ConfigError):
        create_client("mistral", None, {"MISTRAL_API_KEY": "x"})


def test_default_and_override_models():
    c = create_client("anthropic", None, {"ANTHROPIC_API_KEY": "k"})
    assert (c.provider, c.model) == ("anthropic", "claude-sonnet-5-5")
    g = create_client("google", "gemini-3.5-flash-lite", {"GEMINI_API_KEY": "k"})
    assert (g.provider, g.model) == ("google", "gemini-3.5-flash-lite")
    assert create_client("google", None, {"GEMINI_API_KEY": "k"}).model == "gemini-4-hydrogen"


def test_claude_cli_rejected_on_actions():
    with pytest.raises(ConfigError):
        create_client("claude_cli", None, {"GITHUB_ACTIONS": "true"})


def test_publish_style_default_and_validation():
    assert load_settings({}).publish_style == "cards"
    assert load_settings({"PUBLISH_STYLE": "embed"}).publish_style == "embed"
    assert load_settings({"PUBLISH_STYLE": " CARDS "}).publish_style == "cards"
    with pytest.raises(ConfigError):
        load_settings({"PUBLISH_STYLE": "pdf"})


def test_cards_rules_loaded_from_toml():
    c = load_settings({}).newsletter.cards
    assert (c.headline_max, c.summary_max, c.why_max, c.cover_title_max, c.hashtags) == (32, 60, 40, 30, 3)
