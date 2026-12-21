"""LLMClient 포트, 공통 오류, 스키마 재시도 도우미.

하는 일
1. LLMClient Protocol(provider, model, structured(system, user, schema))과 LLMError를 정의한다.
2. retry_once_on_invalid: 응답이 스키마와 안 맞으면 한 번만 다시 요청하고, 그래도 안 되면 LLMError를 올린다.
3. describe_error: 오류에서 종류와 상태 코드만 뽑는다(키·주소·본문은 메시지에 넣지 않는다).
4. SDK는 가져오지 않는다.

근거: docs/03-llm-providers.md 2 · D-0003

이력
2026-12-18  eple  처음 작성 — LLM 포트
2026-12-20  eple  401/403을 LLMAuthError로 구분 (Actions에서 인증 실패가 '선별 통과 0건'으로 가려진 문제)
2026-12-20  eple  404(없는 모델)도 바로 멈추게 (OpenAI에 Claude 모델 이름이 간 일)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """LLM 호출이 실패했을 때."""


class LLMAuthError(LLMError):
    """설정 문제로 어떤 호출도 성공할 수 없는 실패: 키 인증·권한(401/403), 없는 모델(404).
    노드가 건너뛰지 않고 실행을 바로 멈춘다."""


AUTH_CODES = (401, 403)


def _status(e: BaseException):
    code = getattr(e, "status_code", None) or getattr(e, "code", None)
    return code if isinstance(code, int) else None


def api_error(e: BaseException, label: str, key_name: str, model: str | None = None) -> LLMError:
    """SDK 오류를 LLMError로 바꾼다. 401/403·404는 무엇을 확인할지 알려 주는 LLMAuthError."""
    code = _status(e)
    if code == 404:
        return LLMAuthError(f"{label}에서 모델 '{model or '?'}'을(를) 찾을 수 없습니다 (상태 코드 404). "
                            "LLM_MODEL이 이 프로바이더의 모델인지 확인하세요")
    if code in AUTH_CODES:
        return LLMAuthError(f"{label} 키 인증 실패 (상태 코드 {code}). "
                            f"GitHub Secrets 또는 .env의 {key_name} 값을 확인하세요")
    return LLMError(f"{label} 호출 실패 ({describe_error(e)})")


class LLMClient(Protocol):
    provider: str
    model: str

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        """구조화된 출력 한 건을 받는다. 올리는 오류: LLMAuthError(키·권한·없는 모델 — 노드가 건너뛰면 안 됨), LLMError(그 밖의 실패)."""
        ...


def describe_error(e: BaseException) -> str:
    """오류 종류와 상태 코드만 문자열로 돌려준다."""
    code = _status(e)
    return f"{type(e).__name__}" + (f" (상태 코드 {code})" if code else "")


def retry_once_on_invalid(attempt: Callable[[], T]) -> T:
    """attempt()가 스키마 오류를 내면 한 번만 다시 부른다. 호출 자체의 오류는 그대로 LLMError로 올린다."""
    last: Exception | None = None
    for _ in range(2):
        try:
            return attempt()
        except (ValidationError, json.JSONDecodeError, ValueError) as e:
            last = e
    raise LLMError(f"응답이 스키마와 맞지 않습니다 ({type(last).__name__})")
