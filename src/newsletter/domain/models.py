"""기사·선별·브리핑·검수·보안 이벤트의 pydantic 모델.

하는 일
1. Article, RawArticle, ScoreItem, ScoreSheet, Scored, Draft, Briefing, Verdict, Finding, SecurityEvent, RunInfo를 정의한다.
2. 다른 계층을 가져오지 않는다(순수 모델). 네트워크·LLM 호출도 하지 않는다.

근거: docs/02-enterprise-architecture.md 3.1~3.2 · D-0002, D-0016

이력
2026-12-18  eple  처음 작성 — 도메인 모델
2026-12-18  eple  RunInfo에 security_details 추가 (D-0006 보완)
2026-12-18  eple  카드뉴스 모델(CardEdit, CardItem, CardNews, RenderedCard) 추가 (D-0011, D-0012)
2026-12-18  eple  CardItem에 대체 이유 note 추가 (D-0012)
2026-12-21  eple  카드 제목 명사형, TOP 5 목차용 short 추가 (D-0012)
2026-12-21  eple  RawArticle·Article에 kind 추가 (D-0014)
2026-12-21  eple  Pick·Shortlist 삭제, Article에 labels·score, ScoreItem·ScoreSheet·Scored·LABELS 추가 (D-0015)
2026-12-21  eple  Draft에 evidence·facts, Briefing에 evidence·facts·rewrites 추가, why 설명을 드라마로 (D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class RawArticle(BaseModel):
    """소스가 돌려준 가공 전 기사. html은 태그를 지우기 전의 원본이다."""

    title: str
    url: str
    source: str
    at: datetime
    html: str = ""
    kind: str = "press"  # official(공식) / press(매체) (D-0015)


class Article(BaseModel):
    """검사·정리를 마친 기사 한 건. at은 UTC aware."""

    title: str
    url: str
    source: str
    at: datetime
    summary: str
    kind: str = "press"  # official / press
    labels: list[str] = Field(default_factory=list)  # LABELS 중 선별에서 붙인 것 (D-0015)
    score: float | None = None  # 선별 총점(LLM 점수 + 가산·감점)


LABELS = ("official", "figure", "unconfirmed")
LABEL_KO = {"official": "확정", "figure": "수치", "unconfirmed": "보도"}


class ScoreItem(BaseModel):
    """선별에서 기사 한 건에 대해 LLM이 채우는 칸."""

    index: int = Field(description="후보 목록에서의 번호")
    score: int = Field(description="기준 문장에 대한 관련성·화제성 0~10점")
    in_scope: bool = Field(description="사생활·열애·결혼·사건사고·논란이거나 드라마와 무관한 예능·음악·영화만의 소식이면 false")
    official: bool = Field(description="방송사·제작사·OTT·소속사가 공식 발표·확정한 내용이면 true")
    unconfirmed: bool = Field(description="단독 보도·검토 중·물망·~설·~로 알려졌다처럼 확정되지 않은 보도면 true")
    event: str = Field(description="같은 작품·사건이면 같은 짧은 이름. 예: '작품명 캐스팅'")
    reason: str = Field(description="점수를 그렇게 준 이유 한 줄")


class ScoreSheet(BaseModel):
    """기사 묶음 하나에 대한 점수표."""

    scores: list[ScoreItem]


class Scored(BaseModel):
    """선별 기록 한 건: 점수·라벨·고름/탈락과 그 이유 (selection-log의 한 줄)."""

    article: Article
    llm_score: int | None
    score: float | None
    labels: list[str] = Field(default_factory=list)
    event: str = ""
    reason: str  # LLM의 이유 또는 실패 이유
    selected: bool
    drop: str = ""  # 탈락 이유. 골랐으면 빈 문자열


class Draft(BaseModel):
    """작성 단계에서 LLM이 채우는 칸: 세 칸(headline·summary·why) + 근거(evidence)·수치와 이름(facts)."""

    headline: str = Field(description="20자 내외의 한국어 헤드라인")
    summary: str = Field(description="받은 요약의 내용을 한국어 한두 문장으로. ~합니다체, 과장 없이 건조하게")
    why: str = Field(description="드라마 기획자·마케터·시청자에게 어떤 의미인지 한국어 한 문장")
    evidence: list[str] = Field(description="요약과 의미에 쓴 내용의 근거가 되는 문장. 받은 요약에서 글자 그대로 옮긴 문장 1~3개")
    facts: list[str] = Field(description="헤드라인·요약·의미에 쓴 수치(시청률·순위·날짜·회차)와 고유명사(작품명, 인물명, 방송사·OTT 이름)만 하나씩. 받은 요약과 같은 표기로. 문구나 문장은 넣지 않는다")


class Briefing(Article):
    """기사 + 브리핑 세 칸. summary는 새로 쓴 한국어 요약으로 바뀌고 원본은 given에 남는다."""

    rank: int = 0
    given: str
    headline: str
    why: str
    evidence: list[str] = Field(default_factory=list)  # 받은 요약에서 옮긴 근거 문장 (D-0016)
    facts: list[str] = Field(default_factory=list)  # 세 칸에 쓴 수치·이름 (D-0016)
    rewrites: int = 0  # 다시 쓰기 회차 (D-0016)


VERDICT_KINDS = ("미확정 단정", "과장", "근거 없는 사실", "표기 변경", "기타")


class Verdict(BaseModel):
    """검수 결과."""

    ok: bool = Field(description="브리핑이 받은 요약에 근거하면 true")
    problems: list[str] = Field(description="받은 요약에 근거가 없는 부분. 없으면 빈 목록")
    kinds: list[Literal["미확정 단정", "과장", "근거 없는 사실", "표기 변경", "기타"]] = Field(
        default_factory=list, description="불합격이면 problems마다 해당하는 분류를 고른다. 합격이면 빈 목록")


class Finding(BaseModel):
    """보안 탐지 결과 한 건(방식 + 발견한 문장)."""

    method: str
    snippet: str


class SecurityEvent(BaseModel):
    """보안 로그 한 줄."""

    url: str
    time: str
    snippet: str
    method: str
    source: str


class RunInfo(BaseModel):
    """발행 카드 머리말에 보여 줄 실행 정보."""

    provider: str
    model: str
    security_warnings: int = 0
    security_details: list[str] = Field(default_factory=list)  # "[소스] 방식 · 문장 일부"


class CardEditItem(BaseModel):
    """카드 편집에서 LLM이 기사 한 건에 대해 채우는 칸. no는 검수를 통과한 목록에서의 번호(1부터)."""

    no: int = Field(description="기사 번호(1부터). 입력에 적힌 번호 그대로")
    headline: str = Field(description="카드 헤드라인. 2줄 이내, 명사형으로 끝냄(예: 구글, 코딩 토큰 절감 기술 공개)")
    short: str = Field(description="TOP 5 목차용 짧은 제목. 한 줄, 명사형")
    summary: str = Field(description="한두 문장 요약. 해요체")
    why: str = Field(description="왜 중요한지 한 문장. 해요체")


class CardEdit(BaseModel):
    """카드 편집 한 번의 LLM 응답: 표지 제목, 해시태그, 기사별 카드 문구."""

    cover_title: str = Field(description="오늘의 발견을 한 줄로. 최대 3줄. '~다' 또는 명사형으로 끝냄")
    hashtags: list[str] = Field(description="해시태그 3개. # 없이, 공백 없는 단어")
    items: list[CardEditItem]


class CardItem(BaseModel):
    """카드 한 장(기사)의 최종 문구. source·at·url은 브리핑에서 그대로 옮긴다."""

    rank: int
    headline: str
    short: str = ""   # TOP 5 목차용 짧은 제목 (비면 headline)
    summary: str
    why: str
    source: str
    at: datetime
    url: str
    note: str = ""   # 대체 문구를 썼다면 그 이유 (card-news.md·로그에 남긴다)
    labels: list[str] = Field(default_factory=list)  # 브리핑의 라벨(확정·수치·보도), 카드 칩으로 그린다 (D-0015)
    pick: int = 0   # 선별 번호(선별 #n). 0이면 모름. run-report에서 카드와 선별을 잇는다


class CardNews(BaseModel):
    """카드뉴스 전체 문구. 본문(Briefing)은 건드리지 않고 카드에 쓸 줄인 글만 담는다."""

    cover_title: str
    cover_subtitle: str
    hashtags: list[str]
    items: list[CardItem] = Field(default_factory=list)
    collected_count: int = 0
    skipped_count: int = 0   # 검수에서 뺀 기사 수 (D-0016)


class RenderedCard(BaseModel):
    """그려진 카드 이미지 한 장."""

    filename: str
    path: Path
