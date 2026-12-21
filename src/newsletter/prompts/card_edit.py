"""카드 편집 단계의 프롬프트를 만든다.

하는 일
1. 카드뉴스 편집자 역할 시스템 프롬프트(길이 규칙은 설정값으로 채움)를 만든다.
2. 검수를 통과한 브리핑 전체를 <external_content>로 감싼 사용자 프롬프트와 재요청 문구를 만든다.
3. LLM은 부르지 않는다.

근거: docs/01-prd.md 5절 · D-0012

이력
2026-12-18  eple  처음 작성 — 카드 편집 프롬프트
2026-12-18  eple  기사 한 건 재요청 문구 추가 (D-0012)
2026-12-21  eple  드라마 카드뉴스 편집자로, 기사별 [라벨] 줄, 보도 표현 지시 (D-0015, D-0016)
2026-12-21  eple  제목은 명사형·'요' 금지, TOP 5 목차용 short 지시 (eple: '타이틀이 왜 요로 나오지?')
"""
from __future__ import annotations

from collections.abc import Sequence

from newsletter.config.settings import CardsConfig
from newsletter.domain.models import LABEL_KO, Briefing
from newsletter.prompts.guard import wrap_external


def editor_system(cfg: CardsConfig) -> str:
    return (
        "당신은 드라마 기획자·마케터·헤비 시청자를 위한 드라마 카드뉴스 편집자입니다.\n"
        "검수를 통과한 브리핑 본문을 카드에 들어갈 짧은 글로 줄이세요. 모든 글은 한국어로 씁니다.\n"
        "말투: 제목(cover_title, headline, short)은 '요'로 끝내지 마세요. headline·short는 명사형으로 끝냅니다"
        "(예: 넷플릭스, '크로스 2' 12월 25일 공개 확정). cover_title은 '~다' 또는 명사형(예: 편성 확정이 몰린 하루였다). "
        "summary·why만 해요체로 씁니다.\n"
        f"- cover_title: 오늘 소식 전체에서 발견한 한 가지를 한 줄로. {cfg.cover_title_max}자 이내, 한 줄에 10자 안팎으로 끊어 읽히게. "
        "예: 편성 확정이 몰린 하루였다\n"
        "cover_title은 오늘 고른 드라마 소식에서 찾은 한 가지여야 하고, '연예 소식' 같은 막연한 말로 쓰지 마세요.\n"
        f"- hashtags: 정확히 {cfg.hashtags}개. # 없이, 공백 없는 한국어 또는 영어 단어\n"
        f"- items: 기사마다 no(입력의 번호), headline({cfg.headline_max}자 이내, 2줄 이내, 명사형), "
        f"short(TOP 5 목차에 한 줄로 들어갈 짧은 제목, {cfg.toc_max}자 이내, 명사형), "
        f"summary(1~2문장, {cfg.summary_max}자 이내), why(1문장, {cfg.why_max}자 이내)\n"
        "검수를 통과한 본문에 없는 숫자, 이름, 날짜는 쓰지 마세요. 본문을 줄이기만 하고 새 사실을 더하지 마세요.\n"
        "라벨이 보도인 기사는 summary에 '~로 알려졌다', '~할 것으로 전해졌다'처럼 보도임을 남기세요.\n"
        "과장하거나 '주목된다' 같은 기자체 표현은 쓰지 마세요. 기사 순서와 번호를 바꾸지 마세요."
    )


def editor_user(verified: Sequence[Briefing], note: str = "") -> str:
    parts = [f"검수를 통과한 브리핑 {len(verified)}건입니다."]
    for i, b in enumerate(verified, 1):
        labels = "·".join(LABEL_KO[k] for k in b.labels if k in LABEL_KO) or "없음"
        body = f"[헤드라인]\n{b.headline}\n\n[요약]\n{b.summary}\n\n[왜 중요한가]\n{b.why}"
        parts.append(f"### 기사 {i}\n[라벨] {labels}\n{wrap_external(body, b.source)}")
    return "\n\n".join(parts) + note


def item_note(problems: Sequence[str]) -> str:
    """기사 한 건만 다시 쓰게 할 때 붙이는 문구. no는 1로 답한다."""
    return ("\n\n[기사 한 건 재요청] 이 기사 하나만 다시 쓰세요. no는 1입니다. 아래 문제를 고치세요.\n"
            + "\n".join(f"- {p}" for p in problems))


def retry_note(problems: Sequence[str]) -> str:
    return "\n\n[재요청] 이전 답에 문제가 있었습니다. 아래를 고쳐 전체를 다시 쓰세요.\n" + "\n".join(f"- {p}" for p in problems)
