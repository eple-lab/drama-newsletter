"""OpenAI API(openai SDK, Responses API)로 구조화된 출력을 받는 프로바이더.

하는 일
1. client.responses.parse(model, input=[system, user], text_format=스키마)를 부르고 output_parsed를 돌려준다.
2. store=False로 응답을 OpenAI에 저장하지 않게 한다. 도구는 주지 않는다. temperature 등은 보내지 않는다.
3. 거절(refusal)이면 LLMError, 파싱 값이 비면 한 번 다시 부른다. 401/403은 OPENAI_API_KEY를 알려 주는 인증 실패.

근거: docs/03-llm-providers.md 5-1 · D-0003 (2026-12-20 보완: OpenAI 추가)
출처: https://developers.openai.com/api/docs/guides/structured-outputs (2026-12-20 확인)

이력
2026-12-20  eple  처음 작성 — OpenAI 프로바이더 (eple이 가진 sk-proj- 키로 Actions를 돌리기 위해)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

from typing import Any

from newsletter.llm.base import LLMError, T, api_error, retry_once_on_invalid
from newsletter.prompts.guard import guarded_system


class OpenAIClient:
    provider = "openai"

    def __init__(self, model: str, api_key: str | None = None, client: Any = None) -> None:
        self.model = model
        if client is None:
            import openai  # SDK는 이 파일 안에서만 가져온다

            client = openai.OpenAI(api_key=api_key, timeout=180.0)
        self._client = client

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        """구조화된 출력 한 건을 받는다. 올리는 오류: LLMAuthError(키·권한·없는 모델 — 노드가 건너뛰면 안 됨), LLMError(그 밖의 실패)."""
        return retry_once_on_invalid(lambda: self._once(system, user, schema))

    def _once(self, system: str, user: str, schema: type[T]) -> T:
        try:
            response = self._client.responses.parse(
                model=self.model,
                input=[{"role": "system", "content": guarded_system(system)},
                       {"role": "user", "content": user}],
                text_format=schema,
                store=False,
            )
        except Exception as e:  # noqa: BLE001 — SDK 오류 종류가 많아 한곳에서 감싼다
            if isinstance(e, ValueError):
                raise  # 스키마 검증 오류는 재시도 대상
            raise api_error(e, "OpenAI API", "OPENAI_API_KEY", self.model) from None
        parsed = getattr(response, "output_parsed", None)
        if parsed is not None:
            return parsed
        if _has_refusal(response):
            raise LLMError("OpenAI API가 응답을 거절했습니다 (refusal)")
        raise ValueError("output_parsed가 비어 있습니다")


def _has_refusal(response: Any) -> bool:
    """출력 안에 type == "refusal" 조각이 있는지 본다."""
    for item in getattr(response, "output", None) or []:
        for part in getattr(item, "content", None) or []:
            if getattr(part, "type", None) == "refusal":
                return True
    return False
