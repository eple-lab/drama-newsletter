"""LLM_PROVIDER 값으로 LLM 클라이언트 하나를 만든다.

하는 일
1. claude_cli | anthropic | google | openai 중 하나를 고르고, LLM_MODEL이 있으면 모델을 덮어쓴다.
2. 고른 프로바이더에 필요한 키/실행 파일이 없으면 시작할 때 바로 실패한다. 메시지에는 변수 이름만 쓴다.
3. Actions(GITHUB_ACTIONS=true)에서 claude_cli는 거부한다. 자동으로 다른 프로바이더로 넘어가지 않는다.

근거: docs/03-llm-providers.md 1, 6 · D-0003

이력
2026-12-18  eple  처음 작성 — 팩토리
2026-12-20  eple  openai 프로바이더 추가 (D-0003 보완)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

import shutil
from collections.abc import Mapping

from newsletter.config.settings import ConfigError
from newsletter.llm.anthropic_api import AnthropicClient
from newsletter.llm.base import LLMClient
from newsletter.llm.claude_cli import ClaudeCliClient
from newsletter.llm.google_api import GoogleClient
from newsletter.llm.openai_api import OpenAIClient

DEFAULT_MODELS = {
    "claude_cli": "sonnet",
    "anthropic": "claude-sonnet-5-5",
    "google": "gemini-4-hydrogen",
    "openai": "gpt-6.2-sol",   # 문서의 "성능·비용 균형" 모델 (2026-12-20 확인)
}


def create_client(provider: str, model_override: str | None, env: Mapping[str, str]) -> LLMClient:
    """프로바이더 이름으로 클라이언트를 만든다. 올리는 오류: ConfigError(모르는 프로바이더, 키·CLI 없음, Actions에서 claude_cli)."""
    if provider not in DEFAULT_MODELS:
        raise ConfigError("LLM_PROVIDER가 올바르지 않습니다 (claude_cli | anthropic | google | openai 중 하나)")
    model = model_override or DEFAULT_MODELS[provider]

    if provider == "claude_cli":
        if env.get("GITHUB_ACTIONS") == "true":
            raise ConfigError("LLM_PROVIDER=claude_cli 는 GitHub Actions에서 쓸 수 없습니다 (anthropic, google, openai 중 하나)")
        exe = shutil.which("claude")
        if not exe:
            raise ConfigError("claude CLI를 찾을 수 없습니다. 설치하고 PATH에 추가하세요")
        return ClaudeCliClient(model=model, executable=exe)
    if provider == "anthropic":
        key = env.get("ANTHROPIC_API_KEY")
        if not key:
            raise ConfigError("환경변수 ANTHROPIC_API_KEY가 없습니다")
        return AnthropicClient(model=model, api_key=key)
    if provider == "openai":
        key = env.get("OPENAI_API_KEY")
        if not key:
            raise ConfigError("환경변수 OPENAI_API_KEY가 없습니다")
        return OpenAIClient(model=model, api_key=key)
    key = env.get("GEMINI_API_KEY")
    if not key:
        raise ConfigError("환경변수 GEMINI_API_KEY가 없습니다")
    return GoogleClient(model=model, api_key=key)
