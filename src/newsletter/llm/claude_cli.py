"""claude CLI(claude -p)로 구조화된 출력을 받는 로컬 개발용 프로바이더.

하는 일
1. claude -p를 부르되 도구를 모두 끄고(--tools ""), 새 임시 폴더에서, 프로젝트 설정만 읽게(--setting-sources project) 실행한다.
2. 결과 JSON의 structured_output을 쓰고, 없으면 result 문자열을 JSON으로 읽는다. 스키마가 틀리면 한 번 다시 부른다.
3. --bare는 쓰지 않는다(2026-12-18 시험: 로그인 인증이 빠져 api_error). Actions에서는 쓰지 않는다.

근거: docs/03-llm-providers.md 3 · D-0003

이력
2026-12-18  eple  처음 작성 — claude -p 프로바이더
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from collections.abc import Callable
from typing import Any

from newsletter.llm.base import LLMError, T, retry_once_on_invalid
from newsletter.prompts.guard import guarded_system

Runner = Callable[..., Any]


class ClaudeCliClient:
    provider = "claude_cli"

    def __init__(self, model: str, executable: str, runner: Runner = subprocess.run, timeout: int = 300) -> None:
        self.model = model
        self._exe = executable
        self._run = runner
        self._timeout = timeout

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        """구조화된 출력 한 건을 받는다. 올리는 오류: LLMAuthError(키·권한·없는 모델 — 노드가 건너뛰면 안 됨), LLMError(그 밖의 실패)."""
        return retry_once_on_invalid(lambda: self._once(system, user, schema))

    def _once(self, system: str, user: str, schema: type[T]) -> T:
        cmd = [
            self._exe, "-p", "--model", self.model,
            "--output-format", "json",
            "--json-schema", json.dumps(schema.model_json_schema(), ensure_ascii=False),
            "--system-prompt", guarded_system(system),
            "--tools", "",
            "--no-session-persistence",
            "--setting-sources", "project",
            "--disable-slash-commands",
        ]
        with tempfile.TemporaryDirectory(prefix="newsletter-cli-") as cwd:
            try:
                proc = self._run(cmd, input=user, capture_output=True, text=True, encoding="utf-8",
                                 cwd=cwd, timeout=self._timeout)
            except subprocess.TimeoutExpired:
                raise LLMError("claude CLI 시간 초과") from None
            except OSError as e:
                raise LLMError(f"claude CLI를 실행할 수 없습니다 ({type(e).__name__})") from None
        if proc.returncode != 0:
            raise LLMError(f"claude CLI 오류 (종료 코드 {proc.returncode})")
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError:
            raise LLMError("claude CLI 출력이 JSON이 아닙니다") from None
        if data.get("is_error"):
            raise LLMError(f"claude CLI 오류 ({data.get('terminal_reason') or data.get('subtype') or '알 수 없음'})")
        payload = data.get("structured_output")
        if payload is None:
            result = data.get("result")
            if not isinstance(result, str) or not result.strip():
                raise LLMError("claude CLI 결과에 구조화된 값이 없습니다")
            return schema.model_validate_json(result)
        return schema.model_validate(payload)
