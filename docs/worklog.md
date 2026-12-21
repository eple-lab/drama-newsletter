# 작업 일지

## 2026-12-18 세션 1 (기획)
| 순서 | 요청 (eple) | 한 일 |
| --- | --- | --- |
| 1 | "수집·선별·요약·검수 5단계로 기사를 정리해 디스코드 웹훅으로 발행하는 뉴스레터 에이전트 프로그램을 만들 거야" | 요청 요약과 진행 순서 확인. 단계가 4개로 적혀 있어 5번째를 물음 → "발행" |
| 2 | 참고 노트북대로, LangGraph, 엔터프라이즈 구조, 오늘 안에 완료, 인터뷰 | 참고 노트북(수집부터 발행까지) 전체를 읽고 5단계 설계 정리. 인터뷰 1회차(Q1~Q4) |
| 3 | "파이썬은 uv 확인" | `uv 0.13.5`, uv Python 3.12.15 / 3.14.7 확인 → D-0007 |
| 4 | Q1~Q4 답, PC 환경 문서 읽기 | PC 환경 문서 확인, `claude` CLI 2.1.341 확인. 인터뷰 2회차(Q5~Q8) |
| 5 | Q5~Q8 답, 모델 ID·SDK를 docs에 | Claude API 스킬 문서, Gemini 공식 문서(aistudio.google.com) 확인. `claude --help`로 CLI 옵션 확인 |
| 6 | "docs에 문서 많이 남겨 줘" | docs 초안 작성: README, 00~06, decisions 0001~0010, worklog |
| 7 | "[실행] 구현 시작" | Sonnet 하위 에이전트에 구현 위임(파일 37개, 테스트 81개). 메인 세션이 pytest 재실행·핵심 파일 검토·개인정보 검색. User-Agent의 "course" 제거 |
| 8 | (이어서) | `claude_cli` 실제 RSS dry-run 성공: 63 → 16 → 5 → 5 → 5, 약 1분 반. docs 03·04·05·06 갱신, 07-runbook·programs 추가 |
| 9 | ".env 넣었어, 발행해" | 1차 실패(`.env` 저장 8초 전에 실행, 보낸 것 없음) → 원인 확인 후 2차 성공: 4건 발행, 검수 불합격 1건 |
| 10 | 가정 3건 확정, "LLM_PROVIDER는 claude_cli로", "보안 경고 내용도 footer에", README·제안·커밋 진행 | Q-01·Q-03 추천대로, Q-02는 내용까지 footer에(최대 5줄·2048자). `LLM_PROVIDER` 기본 `claude_cli`. 테스트 82개. 루트 README 작성 |
| 11 | README를 다른 포트폴리오와 비교 | 필요한 것만 추가: 실행 결과, 보안, 저작권과 이용 범위(라이브러리 라이선스는 설치 패키지 정보로 확인). eple 주석 줄 정렬 |
| 12 | 캡처 2장 확인, 카드뉴스 템플릿 | 첫 캡처(`[테스트]`, 7건, 인공지능신문)는 이 코드 출력이 아님(코드 검색 0건). 두 번째(15:41)는 맞음. embed 시안 5개 제시. 쏠림 Q-06·검수 흔들림 Q-07 기록 |
| 13 | 카드뉴스 스타일 | 이미지 시안 → design 안내 → 참고 카드(미색 미니멀) → TOP 5 간격·기사 여백 수정, eple-lab, 깃펜 로고, #01. D-0011 |
| 14 | "본문 줄임은 card-news.md, 노드 추가" | ⑤ 카드 편집 노드 안 정리 → [실행]. D-0012 |
| 15 | [실행] 카드뉴스 | Sonnet 하위 에이전트 구현(테스트 128). 메인 세션이 실제 PNG 4장을 열어 확인 → 표지 "AI" 한 줄 문제를 고침(테스트 129). docs 갱신 |
| 16 | "응, 보내" → 카드뉴스 실제 발행 | 7장 보냄. #04 대체 카드 품질 문제 발견 |
| 17 | "지금 커밋, 그다음 개선" | 커밋 후 대체 개선(통과 보존·기사별 재요청·문장 단위 해요체·이유 기록), 테스트 133. dry-run 확인 |


## 2026-12-20
| 순서 | 요청 (eple) | 한 일 |
| --- | --- | --- |
| 1 | GitHub에 무엇을 설정하나 | Secrets(DISCORD_WEBHOOK_URL, ANTHROPIC_API_KEY/GEMINI_API_KEY)와 Variables(LLM_PROVIDER, LLM_MODEL, PUBLISH_STYLE) 정리 |
| 2 | .env.dev | 프로그램은 .env만 읽음. .env.dev가 git 무시 대상이 아니던 것을 발견 → `.gitignore`에 `.env.*` (b03b7b6) |
| 3 | Actions 실패 1 | `astral-sh/setup-uv@v10` 태그 없음 → v10.4.2 고정 (af6a95d) |
| 4 | Actions 실패 2 "이상한데?" | Anthropic 401이 "선별 예선 통과 0건"으로 가려짐. 로컬에서 틀린 키로 재현 → LLMAuthError로 구분, 모든 노드가 건너뛰지 않게. 테스트 142 |
| 5 | `sk-proj-` 키 질문 | OpenAI 키임을 설명(eple이 OpenAI에서 200 확인) |
| 6 | "2번(OpenAI 추가), 문서 확인, 커밋 전에 알려 줘" | OpenAI 문서 확인, `openai_api.py` 추가, 404·예선 실패 메시지 개선, 테스트 149, 실제 OpenAI dry-run 성공 |

## 2026-12-21
| 순서 | 요청 (eple) | 한 일 |
| --- | --- | --- |
| 1 | 예약 실행이 10시대에 돎 | cron을 07:13(`13 22 * * *`)으로, D-0013 (51d980e) |
| 2 | 마무리 문구 "7시 30분" | "내일 아침에 다시 만나요" (6133370) |
| 3 | "타이틀이 왜 요로 나오지?", TOP 5 제목 줄이기 | 제목 명사형·'요' 금지, 목차용 short(18자). 테스트 155. dry-run 확인 |
| 4 | 독스트링(Google 스타일) 적용? | 의견 드림 → eple: 안 하기로. 대신 오류를 올리는 공개 함수 20곳에 '올리는 오류' 한 줄 (aac329e 다음) |

### 커밋 (2026-12-18)
- `6b982c3` docs: PRD·아키텍처·결정 기록
- `1222625` feat(newsletter): 5단계 에이전트 구현
- 가이드 `8e18656` docs(newsletter): 달빛 제안 2건
- `09c0ba6` docs: README 실행 결과·보안·저작권
- `8310477` feat(cards): 카드뉴스 발행
- `ab889ad` docs(cards): D-0011·D-0012

### 하위 에이전트가 docs와 다르게 한 것 (검토 후 수용)
- 주석·alt·title·meta는 지시문 패턴이 있을 때만 탐지(워드프레스 블록 주석 오탐 방지).
- "system prompt"는 출력·무시 요구와 함께일 때만 탐지.
- `LLM_PROVIDER` 기본값 없음, Actions에서 `claude_cli` 거부.
- CLI 확인 호출 4회(지시 3회 초과, 가짜 python 스텁 파이프 때문).

### 커밋
- 아직 없음.

### 확인 못 한 것
- Gemini SDK의 `client.models.generate_content` 지원 여부와 최소 버전(새 문서에 없음).
- ~~`claude -p` 결과의 구조화된 값 위치~~ → `structured_output` (구현 때 확인)
- ~~`messages.parse`와 `fallbacks`~~ → `beta.messages.parse`가 받음 (SDK 시그니처로 확인, 실제 호출은 못 함)
- Anthropic·Gemini 실제 호출, GitHub Actions 실행.
