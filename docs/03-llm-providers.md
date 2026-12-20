# LLM 프로바이더

결정: [D-0003](decisions/0003-llm-providers.md). 확인 날짜: 2026-12-18.

## 1. 한눈에
| `LLM_PROVIDER` | 어디서 | 인증 | 기본 모델 | 구조화된 출력 |
| --- | --- | --- | --- | --- |
| `claude_cli` | **로컬 개발용**. Actions에서는 쓰지 않는다 | 이 PC의 Claude Code 로그인 (키 없음) | `sonnet` (CLI 별칭) | `--json-schema` + `--output-format json` |
| `anthropic` | 로컬·Actions | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5` | `client.messages.parse(output_format=PydanticModel)` |
| `google` | 로컬·Actions | `GEMINI_API_KEY` | `gemini-4-hydrogen` | `response_format` JSON 스키마 + `model_validate_json` |
| `openai` | 로컬·Actions | `OPENAI_API_KEY` | `gpt-6.2-sol` | `client.responses.parse(text_format=PydanticModel)` → `output_parsed` |

- 모델은 `LLM_MODEL`로 덮어쓸 수 있다. 비워 두면 위 기본값.
- 고른 프로바이더는 세 곳에 보인다: 실행 로그 첫 줄, Discord 머리말 카드 footer(`생성: anthropic / claude-sonnet-5-5`), GitHub Actions 실행 로그.
- 한 번 실행에 한 프로바이더만 쓴다. 자동으로 다른 프로바이더로 넘어가지 않는다.

## 2. 공통 인터페이스 (포트)
```python
class LLMClient(Protocol):
    provider: str   # "claude_cli" | "anthropic" | "google"
    model: str
    def structured(self, system: str, user: str, schema: type[T]) -> T: ...
```
- 노드는 이 포트만 안다. SDK import는 각 구현 파일 안에만 있다.
- 모든 구현의 `system`에는 [방어 지시문](04-security.md#2-프롬프트-인젝션-방어)과 한국어 지정이 앞에 붙는다.
- 응답이 스키마와 안 맞으면 한 번 다시 요청, 그래도 안 되면 `LLMError`.

## 3. claude_cli (로컬 개발용)
- 이 PC에 `claude` 2.1.341이 있다(2026-12-18 `claude --version`).
- 부르는 모양(2026-12-18 구현에서 확정):
  ```
  claude -p --model sonnet --output-format json --json-schema <스키마 JSON>
         --system-prompt <방어 지시문 + 시스템 프롬프트> --tools "" --no-session-persistence
         --setting-sources project --disable-slash-commands
  ```
  사용자 입력(기사 내용)은 stdin으로 넘기고, 매번 새 임시 폴더를 작업 폴더로 쓴다.
- `--tools ""`로 도구를 모두 끈다. 외부 글이 들어가는 호출이 파일·명령에 손대지 못하게 하기 위해서다.
- 느려도 된다(eple: "개발용일 때는 늦어도 돼").
- 구현 때 시험해서 확인한 것(2026-12-18, 실제 CLI 호출 4회):
  | 확인 | 결과 |
  | --- | --- |
  | 구조화된 값의 위치 | JSON의 `structured_output`(객체). `result`에도 같은 내용이 문자열로 온다. 코드는 `structured_output`을 먼저, 없으면 `result`를 JSON으로 읽는다 |
  | `--bare` | 쓸 수 없다. 로그인 인증을 읽지 않아 `api_error` |
  | 임시 폴더만 쓸 때 | 사용자 전역 설정이 따라 들어와 응답에 운영자 이름이 나왔다 |
  | `--setting-sources project --disable-slash-commands` 추가 | 사용자 설정이 끼어들지 않았다(이름을 모른다고 답함) |
- 확인 못 한 것: 중첩 스키마(`Shortlist` 안의 `Pick`)가 `--json-schema`로 잘 통과하는지 → 첫 실제 dry-run에서 확인([07-runbook.md](07-runbook.md) 기록).
- 근거: `claude --help` 출력(2026-12-18)에 `--json-schema`, `--tools`, `--system-prompt`, `--no-session-persistence`, `--output-format`이 있다.

## 4. anthropic (Claude API)
- SDK: `anthropic` (Python). 버전은 `pyproject.toml`에 고정.
- 모델: `claude-sonnet-5-5` (eple이 "소넷"을 지정). 날짜 접미사를 붙이지 않는다.
- 구조화된 출력: `client.messages.parse(model=..., max_tokens=..., system=..., messages=[...], output_format=Draft)` → `response.parsed_output`.
- Sonnet 5.5 주의:
  - `temperature` 같은 샘플링 값을 기본값이 아닌 값으로 보내면 400. **보내지 않는다.**
  - `thinking: {type: "disabled"}`는 400. 기본(adaptive)으로 두고 짧은 판정 작업이라 `output_config.effort`를 낮게 두는 것을 검토한다 [가정].
  - `stop_reason == "refusal"`일 수 있다. 내용을 읽기 전에 확인한다.
  - 서버 측 대체 모델을 켠다: `client.beta.messages.parse(..., betas=["server-side-fallback-2026-07-01"], fallbacks="default", output_format=...)`. 설치한 `anthropic 2.22.0`에서 `beta.messages.parse`가 `betas`와 `fallbacks`(`Literal["default"]`)를 받는 것을 확인했다(일반 `messages.parse`에는 `fallbacks`가 없다). 실제 서버 호출은 키가 없어 확인 못 했다.
- 인증: `ANTHROPIC_API_KEY`. (로컬에서 키 대신 `ant auth login` 프로필도 SDK가 읽지만, 이 프로젝트는 Actions와 같게 키를 쓴다.)
- 출처: Claude API 스킬 문서(모델 표 캐시 2026-11-03, Python `tool-use.md` Structured Outputs 절).

## 5. google (Gemini API)
- SDK: `google-genai` (`from google import genai`). 버전은 `pyproject.toml`에 고정.
- 공식 문서 주소가 `ai.google.dev/gemini-api/docs/*`에서 `aistudio.google.com/docs/*`로 옮겨졌다(301, 2026-12-18 확인).
- 호출 모양(공식 문서 2026-12-18):
  ```python
  client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
  interaction = client.interactions.create(
      model="gemini-4-hydrogen",
      system_instruction=SYSTEM,
      input=USER,
      response_format={"type": "text", "mime_type": "application/json",
                       "schema": Draft.model_json_schema()},
  )
  draft = Draft.model_validate_json(interaction.output_text)
  ```
- 키 변수: 문서의 REST 예시가 `GEMINI_API_KEY`를 쓴다. SDK가 어떤 변수를 자동으로 읽는지는 문서에 없어서, **키를 명시적으로 넘긴다**.
- 모델 선택:
  | 모델 | 문서 표시 | 메모 |
  | --- | --- | --- |
  | `gemini-4-hydrogen` | 상태 표시 없음 | 문서가 새 프로젝트에 권함("Gemini 4 Hydrogen or 3.5 Flash-Lite") |
  | `gemini-3.5-flash-lite` | Stable | 가장 빠르고 싸다 |
  | `gemini-3.8-flash` | Stable | 이전 세대 Flash |
  | `gemini-2.5-flash` / `2.5-pro` | 지원 중단 | 쓰지 않는다 |
  기본값은 `gemini-4-hydrogen`, 한국어 품질이 나쁘면 `gemini-3.8-flash`로 바꾼다(eple 확정 2026-12-18, Q-01).
- 한국어: eple이 "재미나이는 한국어가 깨지는 경우가 있다"고 해서, 시스템 지시에 한국어(UTF-8) 출력을 지정하고 코드로 한글 비율을 검사해 한 번만 다시 요청한다.
- 출처: https://aistudio.google.com/docs/models , https://aistudio.google.com/docs/structured-output , https://aistudio.google.com/docs/text-generation (2026-12-18 확인)
- 설치한 `google-genai 3.11.1`에 `client.interactions.create(**body)`가 있고 반환값에 `output_text`가 있다(2026-12-18 확인).
- 확인 못 한 것: `response_format`이 실제 서버에서 받아들여지는지(키 없음), `client.models.generate_content` 방식이 아직 지원되는지(새 문서에 없음).

## 5-1. openai (OpenAI API, 2026-12-20 추가)
- 추가 이유: eple이 가진 키가 OpenAI 프로젝트 키(`sk-proj-`)였다. 이 키를 `ANTHROPIC_API_KEY`에 넣어 Actions가 401로 실패했다. eple: "2번이고 문서 확인해도 돼" (OpenAI 프로바이더 추가).
- SDK: `openai==3.74.1`. 호출: `client.responses.parse(model=…, input=[system, user], text_format=스키마, store=False)` → `response.output_parsed`. 거절은 출력 조각 `type == "refusal"`.
- `store=False`: 응답을 OpenAI 쪽에 저장하지 않게 한다. temperature는 보내지 않는다. 도구는 주지 않는다.
- 키: `OPENAI_API_KEY`(SDK 기본 변수). 401은 `AuthenticationError`(`status_code`) → `OPENAI_API_KEY`를 알려 주는 인증 실패.
- 모델 (developers.openai.com/api/docs/models, deprecations, 2026-12-20 확인):
  | 모델 | 문서 설명 | 메모 |
  | --- | --- | --- |
  | `gpt-6.3-astra` | 최상위, 복잡한 추론·코딩 | 비쌈 |
  | **`gpt-6.2-sol`** | 성능과 비용의 균형 | **기본값** |
  | `gpt-6-luna` | 가장 효율적, 대량 처리 | 더 싸게 돌리려면 `LLM_MODEL=gpt-6-luna` |
  | `gpt-5`, `gpt-5-mini` | 2026-12-11 종료 | 쓰지 않음 |
  | `gpt-4.1-mini` (참고 설계 모델) | 2027-01-14 종료 예정 | 쓰지 않음 |
- 실제 실행(2026-12-20 22:32, dry-run): 24 → 예선 8 → 5 → 검수 5 → 카드 편집 5(재요청 0, 대체 0). 해요체 카드 정상.
- 주의: 프로바이더를 바꿀 때 `LLM_MODEL`도 같이 바꾸거나 비운다. `.env`에 `LLM_MODEL=claude-sonnet-5-5`를 둔 채 `openai`로 돌리자 404가 났다 → 404는 "모델을 찾을 수 없음, LLM_MODEL 확인"으로 바로 멈추게 했다.

## 6. 환경변수 정리
| 변수 | 로컬 `.env` | GitHub | 비밀 |
| --- | --- | --- | --- |
| `LLM_PROVIDER` | `claude_cli` (개발, 비우면 이것) | **Variables** (`anthropic` 또는 `google`) | 아님 |
| `LLM_MODEL` | 선택 | Variables (선택) | 아님 |
| `ANTHROPIC_API_KEY` | `anthropic` 쓸 때 | **Secrets** | 비밀 |
| `GEMINI_API_KEY` | `google` 쓸 때 | **Secrets** | 비밀 |
| `OPENAI_API_KEY` | `openai` 쓸 때 (`sk-proj-…` 전체) | **Secrets** | 비밀 |
| `DISCORD_WEBHOOK_URL` | 필요 | **Secrets** | 비밀 |
| `DRY_RUN` | 기본 `1` | 예약 실행 `0`, 수동 실행은 입력값 | 아님 |
| `PUBLISH_STYLE` | `cards`(기본) / `embed` | Variables (없으면 `cards`) | 아님 |
| `SAVE_RESULTS` | 기본 저장, `0`이면 안 함 | 저장 안 함(`GITHUB_ACTIONS=true`) | 아님 |
| `CHROME_PATH` | 선택 (못 찾을 때) | 선택 (보통 `google-chrome` 자동) | 아님 |

- `LLM_PROVIDER`가 비어 있으면 `claude_cli`를 쓴다(eple 결정 2026-12-18). 어느 프로바이더로 돌았는지는 로그 첫 줄에 항상 나온다.
- Actions(`GITHUB_ACTIONS=true`)에서 `LLM_PROVIDER=claude_cli`이면 시작할 때 실패한다(CLI가 없다). 워크플로는 `vars.LLM_PROVIDER`가 없으면 `anthropic`을 쓴다.
- `DRY_RUN=0`인데 `DISCORD_WEBHOOK_URL`이 없으면 시작할 때 실패한다.

## 7. 고정한 버전 (2026-12-18, `pyproject.toml`)
| 패키지 | 버전 |
| --- | --- |
| langgraph | 1.3.4 |
| pydantic | 2.14.4 |
| requests | 2.34.2 |
| feedparser | 6.0.14 |
| anthropic | 2.22.0 |
| google-genai | 3.11.1 |
| openai | 3.74.1 (2026-12-20 추가) |
| python-dotenv | 1.2.4 |
| pytest (개발) | 9.2.0 |

GitHub Actions: `actions/checkout@v7`, `astral-sh/setup-uv@v10.4.2` (`gh api`로 최신 릴리스 확인. 처음엔 `@v10`으로 적었으나 v8 이후 큰 번호 태그가 없어 Actions에서 "unable to find version" 실패 → 2026-12-20 정확한 버전으로 고정).
- 고른 프로바이더의 키가 없으면 변수 **이름**만 알리고 실패한다. 값은 출력하지 않는다.
