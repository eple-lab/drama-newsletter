# drama-newsletter 문서

드라마 업계·트렌드 소식(캐스팅 확정, 제작 변동, 시청률·OTT 순위)을 매일 아침 3~5건으로 골라 요약하고, 검수를 거쳐 Discord로 보내는 LangGraph 뉴스레터 에이전트의 문서입니다. [discord-newsletter](https://github.com/eple-lab/discord-newsletter)(AI 뉴스)에서 출발했습니다.

## 읽는 순서

| 문서 | 내용 | 주로 읽는 사람 |
| --- | --- | --- |
| [00-overview.md](00-overview.md) | 한 문장 소개, 사용자와 문제, 범위, 성공 기준 | 처음 보는 사람 |
| [01-prd.md](01-prd.md) | 요구사항, 단계별 규칙, 예외, 완성 기준과 확인 항목 | 개발자, 검토자 |
| [02-enterprise-architecture.md](02-enterprise-architecture.md) | 비즈니스 / 애플리케이션 / 데이터 / 기술 4층, 폴더 구조, 설계 원칙 | 개발자, 유지보수 담당 |
| [03-llm-providers.md](03-llm-providers.md) | Claude CLI / Claude API / Gemini API 설정, 모델 ID, SDK 사용법과 출처 | 실행하는 사람 |
| [04-security.md](04-security.md) | 비밀값, 프롬프트 인젝션 방어, 공개 저장소 점검 | 개발자, 검토자 |
| [05-test-strategy.md](05-test-strategy.md) | 테스트 층, 인젝션 테스트 케이스, 완료 판정 | 개발자 |
| [06-open-questions.md](06-open-questions.md) | 아직 정하지 않은 것과 추천 | eple |
| [07-runbook.md](07-runbook.md) | 설치, 실행, GitHub Actions 설정, 문제 해결, 실행 기록 | 실행하는 사람 |
| [programs.md](programs.md) | 프로그램과 모듈 목록 | 개발자 |
| [08-design-notes.md](08-design-notes.md) | 설계 노트: 분야·소스·선별·구조·실행 기록·회고 | 처음 보는 사람, 검토자 |
| [handoff.md](handoff.md) | 이어받기 노트: 지금 상태, 다음 할 일, 읽을 순서 | 이어받는 세션 |
| [decisions/README.md](decisions/README.md) | 결정 기록 목록 (D-번호) | 모두 |
| [worklog.md](worklog.md) | 작업 일지 | 이어받는 세션 |

## 표기
- **D-0001**: 결정 기록 번호. `decisions/0001-*.md` 파일과 같습니다.
- **F-번호**: 기능 번호(PRD 4절).
- **[가정]**: 아직 확정하지 않은 값. 확정되면 표시를 지우고 결정 기록을 남깁니다.
- **(추측)**: 직접 확인하지 않은 판단. **확인 못 한 것**: 확인하려 했지만 못 한 것.

## 이 문서들을 쓴 방법
- 기획 인터뷰(2026-12-18)에서 정한 내용을 바로 옮겼습니다. 사람의 말을 인용할 때는 맞춤법·띄어쓰기만 다듬고 뜻은 그대로 둡니다.
- 설계는 LangGraph 뉴스레터 실습 노트북(수집부터 발행까지 5단계)을 참고 설계로 삼고, 계층 분리·프로바이더 교체·인젝션 방어를 더했습니다.
- 외부 문서(모델 ID, SDK 사용법)는 출처 주소와 확인 날짜를 함께 적습니다.
