# 엔터프라이즈 아키텍처

이 문서는 비즈니스 / 애플리케이션 / 데이터 / 기술 4층으로 구조를 설명합니다. 바탕이 되는 결정은 [D-0002](decisions/0002-enterprise-layered-structure.md)입니다.

## 1. 비즈니스 층
| 항목 | 내용 |
| --- | --- |
| 가치 | 독자가 아침에 카드 몇 장으로 드라마 업계 변화(캐스팅·제작·순위)를 파악한다 |
| 이해관계자 | 독자(드라마 업계·트렌드를 추적하는 기획자·마케터·헤비 시청자), 운영자(eple), 콘텐츠 발행자(RSS·API 제공처) |
| 업무 흐름 | 수집 → 선별 → 작성 → 검수(불합격은 작성으로 되돌려 2회까지 다시 쓰기) → 카드 편집 → 발행 (매일 1회) |
| 지켜야 할 것 | 발행자가 열어 둔 통로(RSS·공식 API)만 쓴다. 원문은 가져오지 않는다. 받은 요약을 벗어나지 않는다 |
| 도메인 전환 | discord-newsletter(AI 뉴스)에서 드라마로 바꿨다. 소스는 RSS 3곳(넷플릭스 코리아 뉴스룸·마이데일리 연예·SBS 연예뉴스 방송) + 네이버 뉴스 검색(키가 있을 때만), 선별은 한 건씩 점수 + 라벨, 검수는 코드 대조 + 뜻 대조 + 다시 쓰기다. (D-0014/15/16) |
| 운영 지표 | 단계별 건수(수집 n → 선별 5 → 작성 m → 검수 통과 k / 다시 쓰기 / 건너뜀 → 발행 k), 실패 소스 수, 보안 경고 수 |

## 2. 애플리케이션 층

### 2.1 구성도
```mermaid
flowchart TB
    subgraph Entry[진입점]
        CLI[__main__.py<br/>python -m newsletter]
    end
    subgraph Graph[graph: 조립]
        B[builder.py<br/>StateGraph]
    end
    subgraph Nodes[nodes: 6단계]
        N1[collect] --> N2[select] --> N3[report] --> N4[verify] --> N5[card_edit] --> N6[publish]
        N4 -.->|불합격 · 2회까지| N3
    end
    subgraph Ports[바꿔 끼우는 부품]
        SRC[sources<br/>RSS · 네이버 뉴스]
        LLM[llm<br/>claude_cli · anthropic · google · openai]
        PUB[publishers<br/>discord]
        SEC[security<br/>숨김 텍스트 · 패턴 탐지]
        PR[prompts<br/>방어 지시문 · 단계별 프롬프트]
    end
    CFG[config<br/>settings · newsletter.toml]
    DOM[domain<br/>Article · Draft · Verdict · State]

    CLI --> B --> Nodes
    N1 --> SRC
    N1 --> SEC
    N2 --> LLM
    N3 --> LLM
    N4 --> LLM
    N4 --> FC[nodes/fact_check<br/>코드 대조]
    N5 --> LLM
    N2 --> PR
    N3 --> PR
    N4 --> PR
    N6 --> PUB
    Nodes -.-> DOM
    Ports -.-> CFG
```

### 2.2 요청이 지나는 길
1. `python -m newsletter`가 `config.settings`로 환경변수와 `newsletter.toml`을 읽고 검증한다(키 없음 → 바로 실패).
2. `llm.factory`가 `LLM_PROVIDER`로 클라이언트 하나를 만들어 로그 첫 줄에 `프로바이더 · 모델`을 적는다.
3. `graph.builder`가 노드에 의존성(소스 목록, LLM 클라이언트, 발행기)을 넣어 그래프를 만든다.
4. 노드는 State에서 읽고, 자기가 바꾼 칸만 돌려준다.
5. `verify`는 코드 대조(`fact_check`) 뒤 뜻 대조를 하고, 불합격 기사는 이유(`feedback`)를 붙여 `report`로 되돌린다(`route_after_verify`). `max_rewrites`(기본 2)를 넘으면 `skipped`에 남기고 건너뛴다.
6. `card_edit`이 카드용 짧은 글을 만들고, `publish`가 렌더·저장·전송을 맡긴다(`DRY_RUN`이면 출력만).

### 2.3 계층 규칙 (의존 방향)
```mermaid
flowchart TB
    entry[진입점 __main__] --> graph
    graph --> nodes
    nodes --> ports[sources · llm · publishers · security · prompts]
    nodes --> domain
    ports --> domain
    ports --> config
    domain
```
- `domain`은 아무것도 가져오지 않는다(순수 모델).
- `nodes`는 구체 클래스가 아니라 **포트(Protocol)**에 의존한다. 예: `LLMClient.structured(system, user, schema) -> BaseModel`.
- 구체 구현(Anthropic SDK, google-genai, requests, feedparser)은 포트 구현 파일 안에서만 import한다.
- 그래서 바꿀 때 고치는 곳이 하나다: 새 LLM은 `llm/` 파일 하나 + 팩토리 한 줄, 새 발행처는 `publishers/` 파일 하나, 새 소스는 `sources/` 파일 하나 + 설정 한 줄(네이버 검색은 `[naver]` 설정 + 환경변수 키).

### 2.4 폴더 구조
```
drama-newsletter/
├── pyproject.toml              # uv 프로젝트, 의존성 버전 고정
├── uv.lock
├── .env.example                # 변수 이름만 (값 없음)
├── .gitignore                  # .env, logs/, .venv/
├── config/
│   └── newsletter.toml         # 소스 목록, 선별 기준, 숫자 설정 (비밀값 없음)
├── src/newsletter/
│   ├── __main__.py             # 진입점: 설정 검증 → 그래프 실행 → 로그 출력
│   ├── config/
│   │   └── settings.py         # 환경변수 + toml 읽기, 검증
│   ├── domain/
│   │   ├── models.py           # Article, ScoreSheet, Scored, Draft, Briefing, Verdict, CardEdit, CardNews (pydantic)
│   │   └── state.py            # BriefState (TypedDict + 리듀서)
│   ├── sources/
│   │   ├── base.py             # Source 포트
│   │   ├── rss.py              # RSS 어댑터 (intro_text, 시간대 처리, 한국어 날짜, 소스 kind)
│   │   ├── naver_news.py       # 네이버 뉴스 검색 API 어댑터 (키가 있을 때만)
│   │   └── dedup.py            # link_key, drop_duplicates
│   ├── llm/
│   │   ├── base.py             # LLMClient 포트, 공통 오류
│   │   ├── claude_cli.py       # claude -p (로컬 개발용)
│   │   ├── anthropic_api.py    # Claude API (anthropic SDK)
│   │   ├── google_api.py       # Gemini API (google-genai SDK)
│   │   ├── openai_api.py       # OpenAI API (openai SDK, 2026-12-20 추가)
│   │   ├── korean.py           # 한글 비율 검사
│   │   └── factory.py          # LLM_PROVIDER → 클라이언트
│   ├── prompts/
│   │   ├── guard.py            # 방어 지시문, <external_content> 감싸기
│   │   ├── select.py
│   │   ├── write.py
│   │   └── verify.py
│   ├── security/
│   │   ├── hidden_text.py      # 숨김 텍스트 탐지 (HTML 스타일·주석·alt 등)
│   │   ├── patterns.py         # 지시문 패턴 탐지
│   │   └── audit_log.py        # 보안 로그 (URL, 시간, 일부 문장, 숨김 방식)
│   ├── nodes/
│   │   ├── collect.py
│   │   ├── select.py           # ② 한 건씩 점수 + 라벨, 탈락 이유 기록
│   │   ├── report.py           # ③ 작성 (evidence·facts, 다시 쓰기 이유 전달)
│   │   ├── fact_check.py       # ④ 코드 대조 (순수 함수)
│   │   ├── verify.py           # ④ 코드 대조 + 뜻 대조, 다시 쓰기·건너뛰기
│   │   ├── card_edit.py        # ⑤ 카드용 짧은 글, 보도 표현 검사 (D-0012)
│   │   └── publish.py          # ⑥ 발행 (렌더·저장·전송은 delivery에 맡김)
│   ├── cards/                  # 카드뉴스 (D-0011)
│   │   ├── template.py         # 카드 8종 HTML (모든 값 escape, 스크립트 없음, 라벨 칩·미확정 안내)
│   │   └── renderer.py         # CardRenderer 포트, Chrome 헤드리스 → 1080×1350 PNG
│   ├── storage/
│   │   └── result_store.py     # result/<YYYY-MM-DD-HHMM>/ contents.md · card-news.md · selection-log.jsonl · PNG
│   ├── delivery/
│   │   └── output.py           # 렌더 → 저장 → 발행을 묶는 OutputPipeline
│   ├── publishers/
│   │   ├── base.py             # Publisher 포트
│   │   ├── discord.py          # embed 만들기, 한도, 전송 (PUBLISH_STYLE=embed)
│   │   └── discord_cards.py    # 카드 이미지 첨부 전송 (PUBLISH_STYLE=cards, 기본)
│   └── graph/
│       └── builder.py          # StateGraph 조립, 조건 분기, Send, 다시 쓰기 고리(route_after_verify)
├── tests/
│   ├── unit/                   # 계층별 단위 테스트 (네트워크·LLM 없음)
│   ├── fixtures/               # RSS 샘플(가상 드라마 피드 3곳 포함), 인젝션 테스트 피드
│   └── integration/            # 가짜 LLM으로 그래프 끝까지 (다시 쓰기 고리 포함)
├── .github/workflows/daily.yml
└── docs/
```
- 폴더 이름은 역할 이름이다. "utils", "helpers", "misc" 같은 모호한 폴더를 만들지 않는다.
- 한 파일은 한 역할. 노드 파일은 단계 하나.
- 새 코드 파일에는 머리말(무엇 / 하는 일 / 근거 / 이력)을 단다.
- 함수 설명은 한 줄 요약으로 쓴다(Google 스타일 Args/Returns는 쓰지 않음, 2026-12-21 eple 결정). 다만 **다른 곳에서 알아야 하는 오류를 올리는 공개 함수**는 요약 끝에 `올리는 오류: LLMAuthError(…), LLMError(…)`처럼 적는다. 401이 "선별 통과 0건"으로 가려졌던 일에서 나온 규칙.

### 2.5 설계 원칙과 지키는 방법
| 원칙 | 지키는 방법 |
| --- | --- |
| 단일 책임 | 노드 = 단계 하나, 어댑터 = 외부 시스템 하나 |
| 의존성 역전 | 노드는 Protocol에 의존, 구체 객체는 builder에서 주입 |
| 설정과 코드 분리 | 비밀값은 환경변수, 나머지 설정은 `newsletter.toml` |
| 실패 격리 | 소스 하나 실패해도 계속, 기사 하나 실패해도 계속 |
| 미감지 장애 방지 | 실패 소스·불합격·보안 경고를 로그에, 빈 날도 카드 |
| 외부 입력 불신 | 길이 제한, 태그 제거, 숨김 텍스트 탐지, `<external_content>` |
| 테스트 가능성 | 네트워크·LLM은 가짜로 바꿔 끼워 단위 테스트 |

## 3. 데이터 층

### 3.1 기사 (Article)
| 칸 | 형 | 설명 |
| --- | --- | --- |
| `title` | str | 제목 (태그 제거) |
| `url` | str | 원문 주소 (http/https만) |
| `source` | str | 소스 이름 |
| `at` | datetime(UTC) | 게시 시각 |
| `summary` | str | 받은 소개 글, 1000자까지 |
| `kind` | str | 소스 종류: `official`(방송사·OTT 공식) / `press`(매체) |
| `labels` | list[str] | 선별에서 붙인 라벨: `official`(확정) · `figure`(수치) · `unconfirmed`(보도) |
| `score` | float \| None | 선별 총점(LLM 점수 + 가산·감점) |

### 3.2 브리핑 (Briefing = Article + 작성 칸)
| 칸 | 설명 |
| --- | --- |
| `given` | 검수용 받은 요약 원본 |
| `headline` | 20자 안팎 한국어 제목 |
| `summary` | 받은 요약을 옮긴 한국어 한두 문장 |
| `why` | 드라마 기획자·마케터·시청자에게 어떤 의미인지 한 문장 |
| `evidence` | 받은 요약에서 글자 그대로 옮긴 근거 문장 1~3개 (코드 대조용) |
| `facts` | 세 칸에 쓴 수치·작품명·인물명·방송사/OTT 이름 (코드 대조용) |
| `rank`, `rewrites` | 선별 순위, 다시 쓰기 회차 |

선별 기록은 `Scored`(기사 + `llm_score`·`score`·`labels`·`event`·`reason`·`selected`·`drop`)로 남고, `selection-log.jsonl`에 기사마다 한 줄씩 저장된다.

### 3.3 State
| 칸 | 리듀서 | 쓰는 노드 |
| --- | --- | --- |
| `hours` | 덮어쓰기 | 입력 |
| `collected` | 덮어쓰기 | collect |
| `picked` | 덮어쓰기 | select |
| `scored` | 덮어쓰기 | select (모든 기사의 점수·라벨·탈락 이유) |
| `drafted` | 이어 붙이기 (`operator.add`) | report (여러 개가 동시에, 다시 쓰면 회차(`rewrites`)만 늘려 또 붙음) |
| `verified` | 덮어쓰기 | verify (통과한 기사를 이전 것에 더함) |
| `round` | 덮어쓰기 | verify (지금 몇 번째 검수인지, 처음 0) |
| `rewrite` | 덮어쓰기 | verify (다음에 다시 쓸 기사: url, rank, feedback, rewrites) |
| `skipped` | 이어 붙이기 | verify (건너뛴 기사 한 줄 요약) |
| `card_news` | 덮어쓰기 | card_edit |
| `log` | 이어 붙이기 | 모든 노드 |
| `security_events` | 이어 붙이기 | collect

- 저장소(DB)는 쓰지 않는다. 매 실행은 독립적이다.
- 보안 로그는 `logs/security-YYYYMMDD.jsonl`(로컬, git 제외)과 콘솔에 남는다. Actions에서는 실행 로그에 남는다.

## 4. 기술 층
| 항목 | 선택 | 근거 |
| --- | --- | --- |
| 언어 | Python 3.12 | Actions와 로컬을 같은 버전으로. 로컬에 uv가 관리하는 3.12.15가 있다 ([D-0007](decisions/0007-python-uv.md)) |
| 패키지·가상환경 | uv 0.13.5 | 이 PC의 `python`은 WindowsApps 가짜 실행 파일이라 uv로 부른다 |
| 그래프 | LangGraph | 참고 설계와 같음. `Send`로 기사별 병렬 |
| 모델 형식 | pydantic v2 | 구조화된 출력 스키마 |
| 수집 | requests, feedparser | RSS · 네이버 뉴스 검색 API |
| LLM | `claude` CLI / anthropic SDK / google-genai SDK / openai SDK | [03-llm-providers.md](03-llm-providers.md) |
| 테스트 | pytest | |
| 예약 실행 | GitHub Actions cron `13 22 * * *` (UTC) = 07:13 KST | 정각·반각은 예약 실행이 몰려 피함 ([D-0013](decisions/0013-schedule-time.md)) |
| 버전 | `pyproject.toml`에 고정, `uv.lock`으로 잠금 | 3번 레이어: 버전 고정 |

## 5. 비기능 요구
| 항목 | 목표 |
| --- | --- |
| 실행 시간 | API 프로바이더 5분 안팎, CLI 프로바이더는 느려도 된다(개발용). Actions 타임아웃 20분 |
| 비용 | 실행 한 번에 LLM 호출 약 17번 이상 (점수 매기기 20건당 1번(113건이면 6번) + 작성 5(+재요청·다시 쓰기) + 뜻 대조 5(+다시 쓰기마다) + 카드 편집 1(+재요청)) (추측: 기사 수·다시 쓰기 횟수에 따라. 코드 대조는 LLM을 부르지 않는다) |
| 관찰 가능성 | 단계별 건수·시간, 프로바이더·모델, 실패·경고 |
| 이식성 | Windows(로컬)와 Linux(Actions) 모두 |

## 6. 이후를 위한 자리
- `publishers/`에 Slack·이메일 추가
- 사람 승인 단계(발행 전 미리보기 채널)
- 평가 데이터셋으로 프롬프트 변경 효과 측정
- 실패 소스 알림을 별도 채널로
