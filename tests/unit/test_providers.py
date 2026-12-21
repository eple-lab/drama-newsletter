"""LLM 프로바이더 3종(가짜 SDK·가짜 subprocess) 단위 테스트.

하는 일
1. claude_cli: 명령 인자(도구 끔, 임시 폴더, 방어 지시문), structured_output/result 둘 다 읽기, 오류 처리를 확인한다.
2. anthropic: refusal 처리, 샘플링 값을 보내지 않는지, 스키마 오류 한 번 재시도를 확인한다.
3. google: interactions.create 인자와 output_text 검증을 확인한다. 실제 호출은 하지 않는다.

근거: docs/03-llm-providers.md 2 ~ 5 · D-0003

이력
2026-12-18  eple  처음 작성 — 프로바이더 테스트
"""
import json
import subprocess
from types import SimpleNamespace

import pytest

from newsletter.domain.models import Draft, Verdict
from newsletter.llm.anthropic_api import FALLBACK_BETA, AnthropicClient
from newsletter.llm.base import LLMError
from newsletter.llm.claude_cli import ClaudeCliClient
from newsletter.llm.google_api import GoogleClient
from newsletter.prompts.guard import DEFENSE_PROMPT

GOOD = {"ok": True, "problems": []}


def _cli(stdout, returncode=0, record=None):
    def runner(cmd, **kw):
        if record is not None:
            record.update(cmd=cmd, **kw)
        return SimpleNamespace(stdout=stdout, returncode=returncode, stderr="")
    return ClaudeCliClient("sonnet", "claude", runner=runner)


def test_cli_command_and_structured_output():
    rec = {}
    out = _cli(json.dumps({"structured_output": GOOD, "is_error": False}), record=rec).structured("SYS", "USER", Verdict)
    assert out.ok is True
    cmd = rec["cmd"]
    assert cmd[:2] == ["claude", "-p"] and cmd[cmd.index("--tools") + 1] == ""
    assert "--no-session-persistence" in cmd and "--bare" not in cmd
    assert cmd[cmd.index("--setting-sources") + 1] == "project"
    assert cmd[cmd.index("--system-prompt") + 1].startswith(DEFENSE_PROMPT)
    assert json.loads(cmd[cmd.index("--json-schema") + 1])["properties"]["ok"]
    assert rec["input"] == "USER" and rec["encoding"] == "utf-8" and rec["timeout"] == 300
    assert "newsletter-cli-" in rec["cwd"]


def test_cli_falls_back_to_result_string():
    out = _cli(json.dumps({"result": json.dumps(GOOD)})).structured("s", "u", Verdict)
    assert out.ok is True


def test_cli_errors():
    with pytest.raises(LLMError):
        _cli("not json").structured("s", "u", Verdict)
    with pytest.raises(LLMError):
        _cli("{}", returncode=1).structured("s", "u", Verdict)
    with pytest.raises(LLMError):
        _cli(json.dumps({"is_error": True, "terminal_reason": "api_error"})).structured("s", "u", Verdict)

    def timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, 1)

    with pytest.raises(LLMError):
        ClaudeCliClient("sonnet", "claude", runner=timeout).structured("s", "u", Verdict)


def test_cli_invalid_schema_retried_once_then_llm_error():
    calls = []

    def runner(cmd, **kw):
        calls.append(1)
        return SimpleNamespace(stdout=json.dumps({"structured_output": {"wrong": 1}}), returncode=0, stderr="")

    with pytest.raises(LLMError):
        ClaudeCliClient("sonnet", "claude", runner=runner).structured("s", "u", Verdict)
    assert len(calls) == 2


class _FakeAnthropic:
    def __init__(self, responses):
        self.responses = list(responses)
        self.kwargs = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kw):
        self.kwargs.append(kw)
        return self.responses.pop(0)


def test_anthropic_call_shape_and_result():
    fake = _FakeAnthropic([SimpleNamespace(stop_reason="end_turn", parsed_output=Verdict(ok=True, problems=[]))])
    out = AnthropicClient("claude-sonnet-5-5", client=fake).structured("SYS", "USER", Verdict)
    kw = fake.kwargs[0]
    assert out.ok and kw["output_format"] is Verdict and kw["model"] == "claude-sonnet-5-5"
    assert kw["system"].startswith(DEFENSE_PROMPT) and kw["messages"] == [{"role": "user", "content": "USER"}]
    assert not {"temperature", "top_p", "top_k"} & set(kw)
    assert kw["betas"] == [FALLBACK_BETA] and kw["fallbacks"] == "default"


def test_anthropic_refusal_raises():
    fake = _FakeAnthropic([SimpleNamespace(stop_reason="refusal", parsed_output=None)])
    with pytest.raises(LLMError):
        AnthropicClient("m", client=fake).structured("s", "u", Verdict)


def test_anthropic_empty_parsed_retried_once():
    good = SimpleNamespace(stop_reason="end_turn", parsed_output=Verdict(ok=True, problems=[]))
    fake = _FakeAnthropic([SimpleNamespace(stop_reason="end_turn", parsed_output=None), good])
    assert AnthropicClient("m", client=fake).structured("s", "u", Verdict).ok
    assert len(fake.kwargs) == 2


def test_anthropic_sdk_error_message_has_no_body():
    class Boom(Exception):
        status_code = 429

    def parse(**kw):
        raise Boom("secret body sk-abc")

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    with pytest.raises(LLMError) as ei:
        AnthropicClient("m", client=client).structured("s", "u", Verdict)
    assert "429" in str(ei.value) and "sk-abc" not in str(ei.value)


def test_google_call_shape_and_parse():
    seen = {}

    def create(**kw):
        seen.update(kw)
        return SimpleNamespace(output_text=Draft(headline="가", summary="나", why="다", evidence=["라"], facts=[]).model_dump_json())

    client = SimpleNamespace(interactions=SimpleNamespace(create=create))
    out = GoogleClient("gemini-4-hydrogen", client=client).structured("SYS", "USER", Draft)
    assert out.headline == "가"
    assert seen["model"] == "gemini-4-hydrogen" and seen["input"] == "USER"
    assert seen["system_instruction"].startswith(DEFENSE_PROMPT)
    rf = seen["response_format"]
    assert rf["mime_type"] == "application/json" and rf["schema"]["properties"]["headline"]


def test_google_bad_json_retried_then_error():
    calls = []

    def create(**kw):
        calls.append(1)
        return SimpleNamespace(output_text="not json")

    with pytest.raises(LLMError):
        GoogleClient("m", client=SimpleNamespace(interactions=SimpleNamespace(create=create))).structured("s", "u", Draft)
    assert len(calls) == 2
