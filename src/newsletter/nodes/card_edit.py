"""⑤ 카드 편집 노드: 검수를 통과한 브리핑을 카드에 들어갈 짧은 글로 줄인다.

하는 일
1. 검수 통과 브리핑 전체를 LLM 한 번 호출로 줄인다(표지 제목·해시태그·기사별 헤드라인/요약/why). 본문(verified)은 고치지 않는다.
2. 코드로 검사한다: 글자 수, 한글 비율, 카드의 숫자가 검수 통과 본문에 있는지. 어긋나면 한 번 재요청한다.
3. 재요청 뒤에도 어긋난 기사는 LLM 없이 본문을 문장 경계에서 잘라 쓴다. 표지 제목은 첫 기사 헤드라인으로 대체한다.
4. 기사가 0건이면 LLM을 부르지 않고 "오늘은 새 소식이 없어요" 표지만 만든다.

근거: docs/01-prd.md 5절 · D-0012

이력
2026-12-18  eple  처음 작성 — 카드 편집 노드
"""
from __future__ import annotations

import re
from collections.abc import Sequence

from newsletter.config.settings import CardsConfig
from newsletter.domain.models import Briefing, CardEdit, CardItem, CardNews
from newsletter.domain.state import BriefState
from newsletter.llm.base import LLMClient, LLMError
from newsletter.llm.korean import is_korean
from newsletter.prompts.card_edit import editor_system, editor_user, retry_note

EMPTY_TITLE = "오늘은 새 소식이 없어요"
FALLBACK_TAGS = ["AI뉴스", "개발팀", "eple-lab"]
_DIGITS = re.compile(r"\d+")
_TAG = re.compile(r"[\w\-]+")
_SENT_END = re.compile(r"(?<=[.!?。])\s+")


def subtitle(n: int) -> str:
    return f"오늘 개발팀이 알아야 할 AI 뉴스 {n}가지"


def cut_sentences(text: str, limit: int) -> str:
    """문장 경계에서 limit 안으로 자른다. 첫 문장도 길면 limit-1자 + '…'."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    out = ""
    for sent in _SENT_END.split(text):
        cand = f"{out} {sent}".strip()
        if len(cand) > limit:
            break
        out = cand
    return out or text[: limit - 1].rstrip() + "…"


def _source_text(b: Briefing) -> str:
    return f"{b.headline} {b.summary} {b.why} {b.given}"


def _bad_digits(text: str, source: str) -> list[str]:
    return [d for d in _DIGITS.findall(text) if d not in source]


def _check_item(it, b: Briefing, cfg: CardsConfig) -> list[str]:
    """기사 한 건의 문제 목록. 없으면 빈 목록."""
    probs = []
    for name, text, mx in (("headline", it.headline, cfg.headline_max), ("summary", it.summary, cfg.summary_max),
                           ("why", it.why, cfg.why_max)):
        if not text.strip():
            probs.append(f"{name}이 비어 있습니다")
        elif len(text) > mx:
            probs.append(f"{name}이 {len(text)}자입니다. {mx}자 이내로 줄이세요")
    joined = f"{it.headline} {it.summary} {it.why}"
    if not is_korean(joined):
        probs.append("한국어로 쓰세요")
    bad = _bad_digits(joined, _source_text(b))
    if bad:
        probs.append(f"본문에 없는 숫자 {', '.join(bad)}는 쓰지 마세요")
    return probs


def _norm_tags(tags: Sequence[str]) -> list[str]:
    return [t.strip().lstrip("#").strip() for t in tags]


def _check_cover(edit: CardEdit, verified: Sequence[Briefing], cfg: CardsConfig) -> list[str]:
    probs = []
    t = edit.cover_title.strip()
    if not t or len(t) > cfg.cover_title_max:
        probs.append(f"cover_title은 1~{cfg.cover_title_max}자여야 합니다")
    elif not is_korean(t):
        probs.append("cover_title은 한국어로 쓰세요")
    elif _bad_digits(t, " ".join(_source_text(b) for b in verified)):
        probs.append("cover_title에 본문에 없는 숫자가 있습니다")
    tags = _norm_tags(edit.hashtags)
    if len(tags) != cfg.hashtags or not all(_TAG.fullmatch(x) for x in tags):
        probs.append(f"hashtags는 공백 없는 단어 정확히 {cfg.hashtags}개여야 합니다")
    return probs


def _fallback_item(rank: int, b: Briefing, cfg: CardsConfig) -> CardItem:
    return CardItem(rank=rank, headline=cut_sentences(b.headline, cfg.headline_max),
                    summary=cut_sentences(b.summary, cfg.summary_max), why=cut_sentences(b.why, cfg.why_max),
                    source=b.source, at=b.at, url=b.url)


def make_card_edit(llm: LLMClient, cfg: CardsConfig):
    def card_edit(state: BriefState) -> dict:
        verified = list(state["verified"])
        collected = len(state["collected"])
        if not verified:
            news = CardNews(cover_title=EMPTY_TITLE, cover_subtitle="", hashtags=FALLBACK_TAGS[: cfg.hashtags],
                            items=[], collected_count=collected)
            return {"card_news": news, "log": ["⑤ 카드 편집   새 소식 없음 (LLM 호출 없음)"]}

        system = editor_system(cfg)
        note, retries = "", 0
        edit: CardEdit | None = None
        cover_probs: list[str] = []
        item_probs: dict[int, list[str]] = {}
        by_no: dict[int, object] = {}
        for attempt in range(2):
            try:
                edit = llm.structured(system, editor_user(verified, note), CardEdit)
            except LLMError as e:
                edit = None
                problems = [f"응답을 받지 못했습니다 ({e})"]
            else:
                by_no = {it.no: it for it in edit.items}
                cover_probs = _check_cover(edit, verified, cfg)
                item_probs = {}
                for n, b in enumerate(verified, 1):
                    it = by_no.get(n)
                    item_probs[n] = [f"기사 {n}이 빠졌습니다"] if it is None else _check_item(it, b, cfg)
                problems = list(cover_probs) + [f"기사 {n}: {p}" for n, ps in item_probs.items() for p in ps]
            if not problems:
                break
            if attempt == 0:
                retries = 1
                note = retry_note(problems)

        items: list[CardItem] = []
        fallbacks = 0
        for n, b in enumerate(verified, 1):
            if edit is None or item_probs.get(n):
                items.append(_fallback_item(n, b, cfg))
                fallbacks += 1
            else:
                it = by_no[n]
                items.append(CardItem(rank=n, headline=it.headline.strip(), summary=it.summary.strip(),
                                      why=it.why.strip(), source=b.source, at=b.at, url=b.url))
        if edit is None or cover_probs:
            cover = cut_sentences(items[0].headline, cfg.cover_title_max)
            tags = FALLBACK_TAGS[: cfg.hashtags]
        else:
            cover, tags = edit.cover_title.strip(), _norm_tags(edit.hashtags)
        news = CardNews(cover_title=cover, cover_subtitle=subtitle(len(items)), hashtags=tags, items=items,
                        collected_count=collected)
        log = [f"⑤ 카드 편집   {len(items)}건 · 재요청 {retries} · 대체 {fallbacks}"]
        if edit is None or cover_probs:
            log.append("   표지 제목·해시태그는 대체 문구를 썼습니다")
        return {"card_news": news, "log": log}

    return card_edit
