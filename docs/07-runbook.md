# 실행 방법

## 1. 처음 준비 (로컬, Windows)
1. uv가 있어야 한다(`uv --version`). Python은 uv가 3.12를 받아 쓴다.
2. 의존성 설치:
   ```powershell
   uv sync
   ```
3. 환경변수 파일 만들기:
   ```powershell
   Copy-Item .env.example .env
   ```
   `.env`에 채울 값([03-llm-providers.md](03-llm-providers.md) 6절):
   - `LLM_PROVIDER=claude_cli` (로컬 개발, 비우면 이것) / `anthropic` / `google`
   - 고른 프로바이더의 키 (`claude_cli`는 키 없음, 이 PC의 Claude Code 로그인 사용)
   - `DISCORD_WEBHOOK_URL` (실제로 보낼 때만)
   - `DRY_RUN`은 비워 두면 보내지 않는다.

## 2. 실행
| 하고 싶은 것 | 명령 |
| --- | --- |
| 테스트 | `uv run pytest -q` |
| 시험 실행 (보내지 않음) | `uv run python -m newsletter` (`DRY_RUN`이 비었거나 1) |
| 실제 발행 | `.env`의 `DRY_RUN=0` 후 같은 명령 |
| 기간 바꾸기 | `config/newsletter.toml`의 `[run] hours` |
| 발행 방식 | `PUBLISH_STYLE=cards`(기본, 카드뉴스 이미지) / `embed`(예전 카드) |
| 결과 저장 끄기 | `SAVE_RESULTS=0` (기본은 로컬에서 저장, Actions에서는 저장 안 함) |
| Chrome 위치 지정 | `CHROME_PATH` (못 찾으면 시작할 때 알려 줌) |

### 결과 폴더 (로컬)
```
result/2026-12-18-1726/        ← 뉴스를 작성한 시각(KST), 같은 분이면 뒤에 -초
├── contents.md                 ← 검수 통과 전문, 실행 로그, 원문 링크
├── card-news.md                ← 카드에 쓴 짧은 글, 표지 제목, 해시태그
├── 01-cover.png  02-top5.png
├── 03-article-01.png … (기사 수만큼)
└── 마지막: outro.png
```
`result/`는 git에서 빠진다(기사 요약 권리는 각 매체에 있다).

1. Python이 패키지의 `__main__.py` 실행
2. .env에서 환경변수를 읽고, 설정 로딩
- 소스·수집 시간 등: `newsletter.toml`
- LLM 종류와 Discord 웹훅, DRY_RUN 등: 환경변수 또는 `.env`
- DRY_RUN은 0일경우 Discord로 발송
3. 설정을 바탕으로 RSS와 Hugging Face 논문 소스를 만들고 그래프를 실행
4. 그래프는 `수집` → `선별` → `작성` → `검수`(불합격은 `작성`으로 2회까지 다시) → `카드 편집` → `발행` 순서로 진행. 그래프 연결은 `builder.py`에 정의

출력 끝에 단계별 로그가 나온다. 아래 예는 2026-12-18 AI 뉴스 시절의 dry-run이다. 드라마 전환 뒤의 첫 dry-run(2026-12-21) 단계별 로그와 숫자는 [설계 노트 5절](08-design-notes.md#5-실행-기록)에 있다:
```
▶ LLM  claude_cli · sonnet
① 수집   최근 24시간 · 63건 · 6.0초
② 선별   63 → 예선 16 → 5건 · 21.7초
③ 작성   AI타임스 · 요약 300자   (기사마다 한 줄)
④ 검수   5 → 5건 · 24.3초
⑤ 발행   5건 · dry-run · 0.0초
```

## 3. GitHub Actions
1. 저장소 Settings → Secrets and variables → Actions
   - **Secrets**: `ANTHROPIC_API_KEY` / `GEMINI_API_KEY` / `OPENAI_API_KEY` 중 쓸 것, `DISCORD_WEBHOOK_URL`
   - **Variables**: `LLM_PROVIDER` (`anthropic` 또는 `google`, 없으면 `anthropic`), 선택 `LLM_MODEL`
2. Actions 탭 → `매일 브리핑` → Run workflow (처음에는 `dry_run` 켠 채로) → 로그의 "LLM 프로바이더 = …" 줄과 ①~⑥ 확인.
3. 문제없으면 `dry_run`을 끄고 다시 실행 → Discord 확인.
4. 이후 매일 07:13 KST(UTC 22:13) 자동 실행. GitHub 예약 실행은 늦게 시작할 수 있다(07:30 예약일 때 실제로 10:10~10:30에 돌았다, [D-0013](decisions/0013-schedule-time.md)).
5. 공개 저장소는 60일 동안 활동이 없으면 예약 실행이 꺼질 수 있다. Actions 탭에서 다시 켠다.

## 4. 문제가 생겼을 때
| 증상 | 볼 곳 |
| --- | --- |
| `LLM_PROVIDER`를 바꿨는데 반영이 안 됨 | 실행 전에 `.env`를 저장했는지 (2026-12-18 1차 발행 실패 원인) |
| `ANTHROPIC_API_KEY가 없습니다` 등 | 고른 프로바이더의 키 |
| `모델 '…'을(를) 찾을 수 없습니다 (상태 코드 404)` | `LLM_MODEL`이 다른 프로바이더의 모델 이름(예: openai인데 claude-sonnet-5-5). 비우거나 맞는 이름으로 |
| `키 인증 실패 (상태 코드 401/403)` | 키 값이 틀렸거나 폐기됨. 앞뒤 공백·줄바꿈·따옴표 없이 다시 붙여 넣기, Console(platform.claude.com)에서 만든 API 키인지 확인. 2026-12-20 Actions 첫 실행에서 이 오류가 "선별 예선에서 통과한 기사가 없습니다"로 가려졌던 것을 고침 |
| `응답 없음 [소스]` | 그 소스의 피드 주소가 바뀌었는지 브라우저로 확인 |
| `Discord 전송 실패 (상태 코드 401/404)` | 웹훅이 지워졌거나 주소가 틀림 → 새로 만들기 |
| 아침에 카드가 안 옴 | Actions 탭의 실행 기록(빈 날도 카드가 가므로, 안 왔으면 실행이 멈춘 것) |
| `보안 경고 n건` | 로그의 보안 줄, 로컬은 `logs/security-YYYYMMDD.jsonl` |

## 5. discord-newsletter 시절 실행 기록(참고)
AI 뉴스 소스로 돌린 기록입니다. 드라마 뉴스레터의 실행 기록은 첫 실제 실행 뒤 [08-design-notes.md](08-design-notes.md) 5절에 적습니다.

| 날짜 | 프로바이더 | 모드 | 결과 |
| --- | --- | --- | --- |
| 2026-12-21 09:40 | claude_cli / sonnet | 카드뉴스 dry-run (제목 명사형·목차 short) | 21 → 8 → 5 → 검수 4 → 카드 편집 4(재요청 0, 대체 0), `result/2026-12-21-0940` |
| 2026-12-20 22:32 | openai / gpt-6.2-sol | 카드뉴스 dry-run | 24 → 8 → 5 → 검수 5 → 카드 편집 5(재요청 0, 대체 0) → PNG, `result/2026-12-20-2232`. 직전 시도는 `.env`의 `LLM_MODEL=claude-sonnet-5-5` 때문에 404 |
| 2026-12-18 17:49 | claude_cli / sonnet | 카드뉴스 dry-run (대체 개선 후) | 76 → 16 → 5 → 검수 5 → 카드 편집 5건(재요청 0, 대체 0) → PNG 8장, `result/2026-12-18-1749` |
| 2026-12-18 17:36 | claude_cli / sonnet | **카드뉴스 실제 발행** | 성공: 75 → 16 → 5 → 검수 4(TechCrunch 1건: why에 받은 요약에 없는 "중국산이 시장 주도" 주장) → 카드 편집 4건(재요청 1, **대체 1**) → PNG 7장 보냄. 대체된 #04 카드가 합니다체이고 왜 중요한가가 "…AI…"로 중간에서 잘림 → 대체 방식 개선 필요 |
| 2026-12-18 17:26 | claude_cli / sonnet | 카드뉴스 dry-run | 75 → 16 → 5 → 검수 4(근거 없는 날짜 1건 불합격) → 카드 편집 4건(재요청 1, 대체 0) → PNG 7장 1080×1350, `result/2026-12-18-1726`. 표지 제목이 "AI"만 한 줄로 떨어져 줄바꿈을 CSS에 맡기도록 고침 |
| 2026-12-18 | claude_cli / sonnet | dry-run | 수집 63 → 예선 16 → 선별 5 → 작성 5 → 검수 5. 실패 소스 0, 보안 경고 0. 중첩 스키마(`Shortlist`)도 CLI로 통과 |
| 2026-12-18 | claude_cli / sonnet | 실제 발행 (1차) | 실패: `LLM_PROVIDER`가 비어 있음. 실행(14:29:56)이 `.env` 저장(14:30:04)보다 먼저였음. 보낸 것 없음 |
| 2026-12-18 15:41 | claude_cli / sonnet | 실제 발행 (eple 실행) | 성공: 70 → 16 → 5 → 5 → 검수 5 → 5건 보냄. 5건 모두 AI타임스(Q-06). 2차에서 불합격했던 기사가 이번엔 통과(Q-07) |
| 2026-12-18 | claude_cli / sonnet | 실제 발행 (2차) | 성공: 63 → 16 → 5 → 5 → **검수 4** → 4건 보냄. 불합격 1건: 받은 요약이 문장 중간에서 끊겼는데 브리핑이 끊긴 뒷부분을 단정함 → 검수가 실제로 잡음 |
