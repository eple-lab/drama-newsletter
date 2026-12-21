"""API 키 인증 실패(401/403) 처리 테스트.

하는 일
1. 프로바이더가 401/403을 LLMAuthError(어떤 키를 볼지 알려 줌)로, 그 밖의 오류는 일반 LLMError로 올리는지 확인한다.
2. 선별·작성·검수·카드 편집 노드가 인증 실패를 건너뛰지 않고 그대로 올리는지 확인한다.
   (2026-12-20 Actions에서 401이 "선별 예선에서 통과한 기사가 없습니다"로 가려졌다)

근거: docs/07-runbook.md 4절 · D-0003

이력
2026-12-20  eple  처음 작성 — 인증 실패 테스트
2026-12-20  eple  404 모델 오류, 예선 전체 실패 시 마지막 오류 표시
2026-12-21  eple  make_verify에 max_rewrites 인자 (D-0016)
"""
from types import SimpleNamespace

import pytest

from newsletter.config.settings import load_newsletter_config
from newsletter.domain.models import CardEdit, CardEditItem, Draft, ScoreSheet, Verdict
from newsletter.config.settings import load_newsletter_config as _lnc
RULES = _lnc().rules
from newsletter.llm.anthropic_api import AnthropicClient
from newsletter.llm.base import LLMAuthError, LLMError, api_error
from newsletter.llm.google_api import GoogleClient
from newsletter.nodes.card_edit import make_card_edit
from newsletter.nodes.report import make_report
from newsletter.nodes.select import make_select
from newsletter.nodes.verify import make_verify
from tests.fakes import FakeLLM, article, briefing


def _err(code, attr="status_code"):
    e = Exception("body sk-ant-secret")
    setattr(e, attr, code)
    return e


@pytest.mark.parametrize("code", [401, 403])
def test_auth_codes_become_auth_error_with_key_name(code):
    e = api_error(_err(code), "Claude API", "ANTHROPIC_API_KEY")
    assert isinstance(e, LLMAuthError) and str(code) in str(e) and "ANTHROPIC_API_KEY" in str(e)
    assert "sk-ant-secret" not in str(e)


@pytest.mark.parametrize("code", [429, 500])
def test_other_codes_stay_plain_llm_error(code):
    e = api_error(_err(code), "Claude API", "ANTHROPIC_API_KEY")
    assert type(e) is LLMError and str(code) in str(e)


def test_anthropic_401_raises_auth_error():
    def parse(**kw):
        raise _err(401)
    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    with pytest.raises(LLMAuthError, match="ANTHROPIC_API_KEY"):
        AnthropicClient("m", client=client).structured("s", "u", Verdict)


def test_google_401_raises_auth_error():
    def create(**kw):
        raise _err(401, attr="code")   # google-genai 오류는 code 속성에 상태 코드가 있다
    client = SimpleNamespace(interactions=SimpleNamespace(create=create))
    with pytest.raises(LLMAuthError, match="GEMINI_API_KEY"):
        GoogleClient("m", client=client).structured("s", "u", Draft)


AUTH = LLMAuthError("Claude API 키 인증 실패 (상태 코드 401)")


def test_select_does_not_hide_auth_error():
    llm = FakeLLM({ScoreSheet: AUTH})
    with pytest.raises(LLMAuthError):
        make_select(llm, "기준", 40, 5, 5, RULES)({"collected": [article(i) for i in range(3)]})


def test_report_and_verify_do_not_swallow_auth_error():
    with pytest.raises(LLMAuthError):
        make_report(FakeLLM({Draft: AUTH}), 60)({"item": article(1, summary="x" * 80), "rank": 0})
    with pytest.raises(LLMAuthError):
        make_verify(FakeLLM({Verdict: AUTH}), 2)({"drafted": [briefing(0)]})


def test_card_edit_does_not_fall_back_on_auth_error():
    cfg = load_newsletter_config().cards
    with pytest.raises(LLMAuthError):
        make_card_edit(FakeLLM({CardEdit: AUTH, CardEditItem: AUTH}), cfg)({"verified": [briefing(0)], "collected": []})


def test_404_is_model_error_with_model_name():
    e = api_error(_err(404), "OpenAI API", "OPENAI_API_KEY", "claude-sonnet-5-5")
    assert isinstance(e, LLMAuthError) and "claude-sonnet-5-5" in str(e) and "LLM_MODEL" in str(e)


def test_select_all_prelim_failed_shows_last_error():
    llm = FakeLLM({ScoreSheet: LLMError("OpenAI API 호출 실패 (APIConnectionError)")})
    with pytest.raises(LLMError) as ei:
        make_select(llm, "기준", 40, 5, 5, RULES)({"collected": [article(i) for i in range(3)]})
    assert "APIConnectionError" in str(ei.value)
