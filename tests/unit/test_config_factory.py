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
2026-12-21  eple  [naver] 설정 검증 테스트 추가 (D-0014)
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
    assert (cfg.target, cfg.min_score, cfg.min_summary, cfg.hours, cfg.max_rewrites) == (5, 5, 60, 24, 2)
    assert [(r.name, r.kind) for r in cfg.rss] == [("넷플릭스 코리아 뉴스룸", "official"), ("마이데일리 연예", "press"),
                                                     ("SBS 연예뉴스 방송", "press")]
    assert "드라마" in cfg.criteria and "국내 개발팀" not in cfg.criteria
    assert not hasattr(cfg, "hf_limit")


def test_select_rules_loaded():
    # D-0015: 공식 확정 +3, 수치 +2, 미확정 보도 −3 [가정 값]
    r = load_settings({}).newsletter.rules
    assert (r.official_bonus, r.figure_bonus, r.unconfirmed_penalty) == (3, 2, -3)
    assert "[단독]" in r.unconfirmed_phrases and "단독" not in r.unconfirmed_phrases and "물망" in r.unconfirmed_phrases
    assert "확정" in r.official_phrases
    assert "시청률" in r.figure_words
    # 한 글자 '설'은 '설명'·'설정'에도 걸려서 넣지 않는다(…설 형태로 넣음)
    assert all(len(p) >= 2 for p in r.unconfirmed_phrases + r.official_phrases)


# ---- 일부러 틀린 설정: 시작할 때 바로 실패해야 한다 ----

def _write_bad(tmp_path, old, new):
    from newsletter.config.settings import DEFAULT_CONFIG_PATH
    text = DEFAULT_CONFIG_PATH.read_text(encoding="utf-8")
    assert old in text, f"기본 설정에 '{old}'가 없음 — 테스트 전제 확인"
    p = tmp_path / "bad.toml"
    p.write_text(text.replace(old, new, 1), encoding="utf-8")
    return p


@pytest.mark.parametrize("old,new,hint", [
    ('kind = "official"', 'kind = "ranking"', "kind"),        # 지금 지원하지 않는 소스 종류
    ('kind = "official"', '', "kind"),                         # kind 빠짐
    ("max_rewrites = 2", "max_rewrites = -1", "max_rewrites"),  # 음수
    ("max_rewrites = 2", "max_rewrites = 9", "max_rewrites"),   # 너무 큼(고리가 길어짐)
    ("target = 5", "target = 0", "target"),
    ("display = 20", "display = 0", "display"),
    ("display = 20", "display = 101", "display"),
    ("queries = [\"드라마 캐스팅\", \"출연 확정\", \"편성 확정\", \"드라마 시청률\"]", "queries = []", "queries"),
    ("queries = [\"드라마 캐스팅\", \"출연 확정\", \"편성 확정\", \"드라마 시청률\"]", "queries = [\"\"]", "queries"),
    ("unconfirmed_penalty = -3", "unconfirmed_penalty = 3", "unconfirmed_penalty"),  # 감점이 가산으로
    ("max_rewrites = 2", 'max_rewrites = "두 번"', None),       # 형식 틀림
])
def test_bad_config_fails_at_start(tmp_path, old, new, hint):
    from newsletter.config.settings import load_newsletter_config
    with pytest.raises(ConfigError) as ei:
        load_newsletter_config(_write_bad(tmp_path, old, new))
    if hint:
        assert hint in str(ei.value)


def test_no_rss_source_fails(tmp_path):
    from newsletter.config.settings import load_newsletter_config
    from newsletter.config.settings import DEFAULT_CONFIG_PATH
    p = tmp_path / "empty.toml"  # [[rss]]를 모두 다른 이름으로 바꿔 소스가 0곳인 설정
    p.write_text(DEFAULT_CONFIG_PATH.read_text(encoding="utf-8").replace("[[rss]]", "[[rss_off]]"), encoding="utf-8")
    with pytest.raises(ConfigError) as ei:
        load_newsletter_config(p)
    assert "rss" in str(ei.value)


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
