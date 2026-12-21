# 프로그램 목록

| 이름 | 하는 일 | 상태 | 위치 |
| --- | --- | --- | --- |
| newsletter (본체) | 6단계 그래프 실행: 수집 → 선별 → 작성 → 검수(불합격은 작성으로 되돌려 2회까지) → 카드 편집 → 발행 | 사용 중 | `src/newsletter/`, `uv run python -m newsletter` |
| 매일 뉴스레터 워크플로 | 매일 07:13 KST 실행, 수동 실행 시 dry-run 선택 | 작성 완료, Actions 실행 확인 전 | `.github/workflows/daily.yml` |
| 테스트 | 단위·인젝션·통합 284개(2026-12-21), 네트워크·LLM 없이 | 사용 중 | `tests/`, `uv run pytest -q` |
| 설정 | 소스(RSS 3곳·네이버 검색어)·선별 기준·가산/감점·다시 쓰기 한도·카드 글자 수 | 사용 중 | `config/newsletter.toml` |

## 모듈 (계층별)
| 계층 | 모듈 | 역할 |
| --- | --- | --- |
| 진입점 | `__main__.py` | 설정 검증, 소스·발행기 조립, 그래프 실행, 로그 출력 |
| config | `settings.py` | 환경변수 + toml 읽기, 검증 |
| domain | `models.py` | Article·Scored·Draft·Briefing·Verdict·CardEdit·CardNews 등 pydantic 모델, 라벨 이름 |
| domain | `state.py` | BriefState(`scored`·`round`·`rewrite`·`skipped` 포함), 초기값 |
| sources | `base.py` | Source 포트, HTTP 가져오기 |
| sources | `rss.py` | RSS 어댑터(한국어 날짜, 소스 kind) |
| sources | `naver_news.py` | 네이버 뉴스 검색 어댑터(키가 있을 때만) |
| sources | `dedup.py` | 주소 정규화(`link_key`), 중복 제거 |
| llm | `base.py` | LLMClient 포트, 공통 오류 |
| llm | `claude_cli.py`, `anthropic_api.py`, `google_api.py`, `openai_api.py` | 프로바이더 4종 |
| llm | `factory.py` | `LLM_PROVIDER` → 클라이언트 |
| llm | `korean.py` | 한글 비율 검사 |
| prompts | `guard.py` | 방어 지시문, `<external_content>` 감싸기 |
| prompts | `select.py` | 점수 매기기 프롬프트 |
| prompts | `write.py` | 작성 프롬프트(근거 문장·수치/이름, 미확정 안내, 다시 쓰기 이유) |
| prompts | `verify.py` | 뜻 대조 프롬프트 |
| prompts | `card_edit.py` | 카드 편집 프롬프트 |
| security | `hidden_text.py`, `patterns.py` | 숨김 텍스트·지시문 탐지 |
| security | `audit_log.py` | 보안 로그 |
| nodes | `collect.py` | ① 수집, 정리, 보안 탐지 |
| nodes | `select.py` | ② 한 건씩 점수 + 라벨, 범위 밖·중복·하한·건수 초과 탈락 |
| nodes | `report.py` | ③ 작성(기사마다 동시에, 다시 쓰기 포함) |
| nodes | `fact_check.py` | ④ 수치·이름·근거 문장 코드 대조 |
| nodes | `verify.py` | ④ 코드 대조 + 뜻 대조, 다시 쓰기·건너뛰기 |
| nodes | `card_edit.py` | ⑤ 카드용 짧은 글, 보도 표현 검사 |
| nodes | `publish.py` | ⑥ 발행 |
| publishers | `base.py` | Publisher 포트 |
| publishers | `discord.py` | embed 만들기, 한도, 전송 |
| publishers | `discord_cards.py` | 카드 이미지 첨부 전송 |
| cards | `template.py` | 카드 8종 HTML(라벨 칩, 보도 안내, TOP 5 아래 줄) |
| cards | `renderer.py` | Chrome 헤드리스로 PNG |
| storage | `result_store.py` | `result/` 저장(contents.md, card-news.md, selection-log.jsonl, PNG) |
| delivery | `output.py` | 렌더 → 저장 → 발행 묶음 |
| graph | `builder.py` | 조립, 분기, Send, 다시 쓰기 고리(`route_after_verify`), 의존성 주입 |
