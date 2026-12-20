# 프로그램 목록

| 이름 | 하는 일 | 상태 | 위치 |
| --- | --- | --- | --- |
| newsletter (본체) | 5단계 그래프 실행: 수집 → 선별 → 작성 → 검수 → 발행 | 사용 중 | `src/newsletter/`, `uv run python -m newsletter` |
| 매일 브리핑 워크플로 | 매일 07:30 KST 실행, 수동 실행 시 dry-run 선택 | 작성 완료, Actions 실행 확인 전 | `.github/workflows/daily.yml` |
| 테스트 | 단위·인젝션·통합 149개, 네트워크·LLM 없이 | 사용 중 | `tests/`, `uv run pytest -q` |
| 설정 | 소스·선별 기준·숫자 | 사용 중 | `config/newsletter.toml` |

## 모듈 (계층별)
| 계층 | 모듈 | 역할 |
| --- | --- | --- |
| 진입점 | `__main__.py` | 설정 검증, 그래프 실행, 로그 출력 |
| config | `settings.py` | 환경변수 + toml, 검증 |
| domain | `models.py`, `state.py` | Article, Pick, Shortlist, Draft, Briefing, Verdict, RunInfo / State |
| sources | `rss.py`, `hf_papers.py`, `dedup.py`, `base.py` | 수집 어댑터, 중복 제거, HTTP |
| llm | `claude_cli.py`, `anthropic_api.py`, `google_api.py`, `openai_api.py`, `factory.py`, `korean.py`, `base.py` | 프로바이더 4종, 한글 비율 |
| prompts | `guard.py`, `select.py`, `write.py`, `verify.py` | 방어 지시문, 단계별 프롬프트 |
| security | `hidden_text.py`, `patterns.py`, `audit_log.py` | 숨김 텍스트·지시문 탐지, 보안 로그 |
| nodes | `collect.py`, `select.py`, `report.py`, `verify.py`, `publish.py` | 5단계 |
| publishers | `discord.py`, `base.py` | embed, 한도, 전송 |
| cards | `template.py`, `renderer.py` | 카드 8종 HTML, Chrome 헤드리스 PNG |
| storage | `result_store.py` | `result/` 저장 |
| delivery | `output.py` | 렌더 → 저장 → 발행 묶음 |
| graph | `builder.py` | 조립, 분기, Send, 의존성 주입 |
