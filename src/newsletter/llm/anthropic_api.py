"""Claude API(anthropic SDK)로 구조화된 출력을 받는 프로바이더.

하는 일
1. client.beta.messages.parse(output_format=스키마)를 부르고 parsed_output을 돌려준다.
   서버 측 대체 모델(betas=["server-side-fallback-2026-07-01"], fallbacks="default")을 함께 켠다.
2. temperature·top_p·top_k는 보내지 않는다(Sonnet 5.5는 400). 읽기 전에 stop_reason == "refusal"을 확인한다.
3. 도구는 주지 않는다. 오류 메시지에는 종류와 상태 코드만 쓴다.

근거: docs/03-llm-providers.md 4 · D-0003

이력
2026-12-18  eple  처음 작성 — Claude API 프로바이더
2026-12-20  eple  401/403은 키 이름을 알려 주는 인증 실패로 올림
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

from typing import Any

from newsletter.llm.base import LLMError, T, api_error, retry_once_on_invalid
from newsletter.prompts.guard import guarded_system

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicClient:
    provider = "anthropic"

    def __init__(self, model: str, api_key: str | None = None, client: Any = None, use_fallbacks: bool = True) -> None:
        self.model = model
        if client is None:
            import anthropic  # SDK는 이 파일 안에서만 가져온다

            client = anthropic.Anthropic(api_key=api_key, timeout=180.0)
        self._client = client
        self._use_fallbacks = use_fallbacks

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        """구조화된 출력 한 건을 받는다. 올리는 오류: LLMAuthError(키·권한·없는 모델 — 노드가 건너뛰면 안 됨), LLMError(그 밖의 실패)."""
        return retry_once_on_invalid(lambda: self._once(system, user, schema))

    def _once(self, system: str, user: str, schema: type[T]) -> T:
        kwargs: dict[str, Any] = {}
        if self._use_fallbacks:
            kwargs = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        try:
            response = self._client.beta.messages.parse(
                model=self.model,
                max_tokens=16000,
                system=guarded_system(system),
                messages=[{"role": "user", "content": user}],
                output_format=schema,
                **kwargs,
            )
        except Exception as e:  # noqa: BLE001 — SDK 오류 종류가 많아 한곳에서 감싼다
            if isinstance(e, ValueError):
                raise  # 스키마 검증 오류는 재시도 대상
            raise api_error(e, "Claude API", "ANTHROPIC_API_KEY", self.model) from None
        if getattr(response, "stop_reason", None) == "refusal":
            raise LLMError("Claude API가 응답을 거절했습니다 (refusal)")
        parsed = getattr(response, "parsed_output", None)
        if parsed is None:
            raise ValueError("parsed_output이 비어 있습니다")
        return parsed
