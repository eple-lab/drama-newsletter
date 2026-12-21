"""Gemini API(google-genai SDK)로 구조화된 출력을 받는 프로바이더.

하는 일
1. client.interactions.create(system_instruction, input, response_format=JSON 스키마)를 부르고
   output_text를 스키마로 검증한다. 키는 환경변수 자동 인식에 맡기지 않고 명시적으로 넘긴다.
2. 한국어 출력 지시는 guarded_system이 붙인다. 한글 비율 검사와 재요청은 report 노드가 한다.
3. 오류 메시지에는 종류와 상태 코드만 쓴다.

근거: docs/03-llm-providers.md 5 · D-0003

이력
2026-12-18  eple  처음 작성 — Gemini 프로바이더
2026-12-20  eple  401/403은 키 이름을 알려 주는 인증 실패로 올림
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

from typing import Any

from newsletter.llm.base import LLMError, T, api_error, retry_once_on_invalid
from newsletter.prompts.guard import guarded_system


class GoogleClient:
    provider = "google"

    def __init__(self, model: str, api_key: str | None = None, client: Any = None) -> None:
        self.model = model
        if client is None:
            from google import genai  # SDK는 이 파일 안에서만 가져온다

            client = genai.Client(api_key=api_key)
        self._client = client

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        """구조화된 출력 한 건을 받는다. 올리는 오류: LLMAuthError(키·권한·없는 모델 — 노드가 건너뛰면 안 됨), LLMError(그 밖의 실패)."""
        return retry_once_on_invalid(lambda: self._once(system, user, schema))

    def _once(self, system: str, user: str, schema: type[T]) -> T:
        try:
            interaction = self._client.interactions.create(
                model=self.model,
                system_instruction=guarded_system(system),
                input=user,
                response_format={"type": "text", "mime_type": "application/json",
                                 "schema": schema.model_json_schema()},
            )
        except Exception as e:  # noqa: BLE001
            raise api_error(e, "Gemini API", "GEMINI_API_KEY", self.model) from None
        text = getattr(interaction, "output_text", "") or ""
        if not text.strip():
            raise ValueError("output_text가 비어 있습니다")
        return schema.model_validate_json(text)
