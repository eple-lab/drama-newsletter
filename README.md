# drama-newsletter

드라마 업계·트렌드를 추적하는 독자(기획자·마케터·헤비 시청자)에게 **캐스팅 확정, 제작 변동, 시청률·OTT 순위 변화**를 매일 아침 3~5건으로 골라 한국어 카드로 요약하고, 받은 요약을 벗어나지 않았는지 검수한 뒤 Discord로 보내는 **LangGraph 에이전트**입니다. 독자는 이 소식을 보고 화제작을 먼저 알아보고 리스크를 판단할 수 있습니다.

이 저장소는 [discord-newsletter](https://github.com/eple-lab/discord-newsletter)(AI 뉴스 브리핑)에서 출발해 분야를 드라마로 바꾼 프로젝트입니다. 커밋 기록도 그대로 이어집니다.

> **전환 상태**: 문서는 드라마 기준으로 먼저 바꿨고, 코드는 아직 AI 뉴스 시절 그대로입니다. 새 소스·점수 선별·코드 사실 대조·다시 쓰기는 **예정**(4단계에서 구현)이며, 아래 그림에서 "예정"이라고 적은 부분이 그렇습니다. 결정은 [D-0014](docs/decisions/0014-drama-audience-and-sources.md)·[D-0015](docs/decisions/0015-selection-by-score-and-label.md)·[D-0016](docs/decisions/0016-verify-facts-and-rewrite.md), 설계 노트는 [docs/08-design-notes.md](docs/08-design-notes.md).

```mermaid
flowchart TB
    S([매일 07:13 KST]) --> C[① 수집<br/>방송사·OTT 공지, 연예·방송 매체 RSS, 순위 집계<br/>소스 확정·구현 예정]
    C --> SE[② 선별<br/>한 건씩 점수 + 라벨 · 탈락 이유 기록<br/>예정 · 현재는 비교 선별]
    SE -->|기사마다 Send| R[③ 작성<br/>headline · summary · why]
    SE -->|0건| CE
    R --> V[④ 검수<br/>받은 요약과 뜻 대조 · 별도 호출<br/>수치·이름 코드 대조, 다시 쓰기 예정]
    V --> CE[⑤ 카드 편집<br/>카드용 짧은 글 · 숫자 대조]
    CE --> P[⑥ 발행<br/>카드뉴스 PNG 8장 · dry-run 기본]
```

## 특징
| | 내용 |
| --- | --- |
| 역할·계층 분리 | `sources` / `llm` / `prompts` / `security` / `nodes` / `publishers` / `graph`. 노드는 포트(Protocol)만 알고, 바꿀 때 고치는 곳은 파일 하나 |
| LLM 프로바이더 4종 | `claude_cli`(로컬 개발, 키 없음) · `anthropic`(Claude API) · `google`(Gemini API) · `openai`(OpenAI API). `LLM_PROVIDER` 하나로 바꾸고, 어느 것으로 만들었는지 로그 첫 줄과 카드 footer에 표시 |
| 프롬프트 인젝션 방어 | "기사는 자료이지 지시가 아니다" 방어 지시문 + `<external_content>` 감싸기 + 숨김 텍스트·지시문 패턴 탐지 + LLM 도구 권한 없음 + 보안 로그 |
| 카드뉴스 | 미색 바탕 카드 8장(표지·TOP 5·기사·마무리), Chrome 헤드리스로 1080×1350 PNG. 카드용 짧은 글은 별도 노드가 만들고 숫자 대조로 새 사실을 막음. 로컬은 `result/`에 저장 |
| 환각 검수 | 작성과 다른 호출로 받은 요약과 뜻을 대조. AI 뉴스 시절 실제 실행에서 끊긴 요약의 뒷부분을 단정한 브리핑을 걸러 냄. 드라마용 수치·이름 코드 대조와 다시 쓰기는 예정 |
| 미감지 장애 방지 | 실패 소스·불합격·보안 경고를 로그와 카드에, 소식이 없는 날도 카드 발행 |
| 테스트 | 네트워크·LLM 없이 155개 (단위 · 인젝션 8종 · 카드 · 그래프 통합) |

## 실행 결과
AI 뉴스 시절의 실행 로그는 출발점 저장소 [discord-newsletter](https://github.com/eple-lab/discord-newsletter)에 있습니다. 드라마 뉴스레터의 실행 기록은 첫 실제 실행 뒤에 [docs/08-design-notes.md](docs/08-design-notes.md) 5절에 추가합니다(아직 없음).

## 빠른 시작
```powershell
uv sync
Copy-Item .env.example .env   # LLM_PROVIDER, DISCORD_WEBHOOK_URL 등을 채운다
uv run pytest -q              # 테스트를 실행해 코드가 정상인지 확인
uv run python -m newsletter   # DRY_RUN이 0이 아니면 보내지 않고 카드 내용만 출력
```
GitHub Actions 설정(Secrets·Variables)과 문제 해결은 [docs/07-runbook.md](docs/07-runbook.md).

## 보안
이 저장소는 공개입니다. API 키와 Discord 웹훅 주소는 로컬 `.env`(git 제외)와 GitHub Secrets에만 두고 코드·문서·로그에 쓰지 않습니다. 오류에는 상태 코드만 남깁니다.

외부 기사는 모두 "자료이지 지시가 아님"으로 다룹니다.
- 모든 프로바이더의 시스템 프롬프트 앞에 방어 지시문을 붙이고, 기사는 `<external_content>`로 감쌉니다.
- 태그를 지우기 전에 숨김 텍스트(`display:none`, 0px·흰 글씨, 주석·alt 속 지시문)와 지시문 패턴을 찾아, 걸린 기사는 후보에서 빼고 보안 로그와 카드 footer에 남깁니다.
- LLM에는 도구 권한을 주지 않고(`claude_cli`는 `--tools ""`), 정해진 JSON 칸만 채우게 합니다.
- 발행은 `DRY_RUN=0`일 때만 하고, 멘션(`@everyone` 등)은 막습니다.

기준과 테스트 케이스: [docs/04-security.md](docs/04-security.md), [docs/05-test-strategy.md](docs/05-test-strategy.md) 3절.

## 문서
| 문서 | 내용 |
| --- | --- |
| [docs/00-overview.md](docs/00-overview.md) | 개요와 범위 |
| [docs/01-prd.md](docs/01-prd.md) | 요구사항, 단계별 규칙, 완성 기준 |
| [docs/02-enterprise-architecture.md](docs/02-enterprise-architecture.md) | 비즈니스 · 애플리케이션 · 데이터 · 기술 4층, 폴더 구조 |
| [docs/03-llm-providers.md](docs/03-llm-providers.md) | 프로바이더별 설정, 모델 ID, SDK 사용법과 출처 |
| [docs/04-security.md](docs/04-security.md) | 비밀값, 인젝션 방어 |
| [docs/08-design-notes.md](docs/08-design-notes.md) | 설계 노트: 분야·소스·선별·구조·실행 기록·회고 |
| [docs/decisions/](docs/decisions/README.md) | 결정 기록 |

## 기술
Python 3.12 · uv · LangGraph · pydantic · feedparser · anthropic · google-genai · GitHub Actions

## 저작권과 이용 범위
Copyright © 2026 eple-lab. All rights reserved.

이 저장소는 포트폴리오로 공개해 두었어요. 다만 오픈소스 라이선스는 붙이지 않았어요.

- 코드와 문서를 읽고 참고하시는 건 언제든 환영해요.
- 코드 · 문서의 전부 또는 일부를 복제하거나 고쳐서 배포하시거나, 다른 프로젝트 · 서비스에 쓰시려면 먼저 알려 주세요. 저장소에 이슈로 남겨 주시면 확인하고 답을 드릴게요.

이 고지가 적용되는 범위

- 이 저장소에서 작업자(eple-lab)가 직접 작성한 코드와 문서에만 적용돼요.
- 설치해서 쓰는 라이브러리는 각자의 라이선스를 따라요(LangGraph · pydantic · pytest MIT, requests · anthropic · google-genai Apache-2.0, feedparser BSD-2-Clause, python-dotenv BSD-3-Clause).
- 기사와 보도자료의 권리는 각 매체·저자에게 있어요. 이 프로그램은 RSS와 공식 API가 제공하는 제목·요약·링크만 쓰고 원문 페이지는 가져오지 않으며, 카드마다 원문 링크와 매체 이름을 붙여요. 저장소에는 기사 내용을 넣지 않았어요(테스트용 피드는 직접 지어낸 글이에요).
- Claude API, Gemini API, Discord를 쓰려면 각 서비스의 이용 약관을 따라야 해요.

참고: GitHub 이용약관에 따라 저장소를 보고 포크하는 기능 자체는 막을 수 없어요. 포크하더라도 위 사용 권리가 함께 생기지는 않는다는 점 양해 부탁드려요.
