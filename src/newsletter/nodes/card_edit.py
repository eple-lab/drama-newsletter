"""⑤ 카드 편집 노드: 검수를 통과한 브리핑을 카드에 들어갈 짧은 글로 줄인다.

하는 일
1. 검수 통과 브리핑 전체를 LLM 한 번 호출로 줄인다(표지 제목·해시태그·기사별 헤드라인/요약/why). 본문(verified)은 고치지 않는다.
2. 코드로 검사한다: 글자 수, 한글 비율, 카드의 숫자가 검수 통과 본문에 있는지. 어긋나면 전체를 한 번 재요청한다.
   어느 시도에서든 검사를 통과한 기사는 그대로 쓴다(뒤 시도가 망가뜨리지 않게).
3. 그래도 어긋난 기사는 그 기사만 한 번 더 요청한다. 그래도 안 되면 LLM 없이 대체한다:
   완결된 문장만 쓰고(중간에서 자르지 않음), 해요체로 바꾸고, 왜 중요한가가 길면 비운다. 이유는 note와 로그에 남긴다.
4. 기사가 0건이면 LLM을 부르지 않고 "오늘은 새 소식이 없어요" 표지만 만든다.
5. 로그 둘째 줄에 "카드 번호: 선별 #1→#01, …"을 남기고 CardItem.pick에 선별 번호를 담는다(run-report용).

근거: docs/01-prd.md 5절 · D-0012

이력
2026-12-18  eple  처음 작성 — 카드 편집 노드
2026-12-18  eple  통과 기사 보존, 기사별 재요청, 문장 단위·해요체 대체, 대체 이유 기록 (실제 발행 #04 카드 문제, D-0012)
2026-12-20  eple  인증 실패(LLMAuthError)는 건너뛰지 않고 그대로 올림
2026-12-21  eple  제목이 '요'로 끝나면 재요청, TOP 5 목차용 short 검사·대체 (D-0012)
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  라벨 전달, 보도 표현 검사, 드라마 문구, 건너뛴 기사 수 (D-0015, D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

import re
from collections.abc import Sequence

from newsletter.config.settings import CardsConfig
from newsletter.domain.models import Briefing, CardEdit, CardEditItem, CardItem, CardNews
from newsletter.domain.state import BriefState
from newsletter.llm.base import LLMClient, LLMAuthError, LLMError
from newsletter.llm.korean import is_korean
from newsletter.prompts.card_edit import editor_system, editor_user, item_note, retry_note

EMPTY_TITLE = "오늘은 새 소식이 없어요"
FALLBACK_TAGS = ["드라마", "캐스팅", "eple-lab"]
REPORT_PREFIX = "보도에 따르면 "
_REPORT_WORDS = ("알려", "전해", "보도", "검토", "물망", "예정인 것으로", "가능성")   # 보도 기사에 남아야 할 표현
_DIGITS = re.compile(r"\d+")
_TAG = re.compile(r"[\w\-]+")
_SENT_END = re.compile(r"(?<=[.!?。])\s+")


def subtitle(n: int) -> str:
    return f"드라마 캐스팅·제작·시청률 소식 {n}가지"


def cut_sentences(text: str, limit: int) -> str:
    """완결된 문장만 limit 안으로 모은다. 첫 문장부터 길면 빈 문자열(중간에서 자르지 않는다)."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    out = ""
    for sent in _SENT_END.split(text):
        cand = f"{out} {sent}".strip()
        if len(cand) > limit:
            break
        out = cand
    return out


# 합니다체 → 해요체. 자주 쓰는 끝만 바꾸고, 모르는 끝은 그대로 둔다(틀린 활용을 만드느니 두는 편이 낫다)
_HAEYO = [("했습니다", "했어요"), ("였습니다", "였어요"), ("었습니다", "었어요"), ("았습니다", "았어요"),
          ("됐습니다", "됐어요"), ("됩니다", "돼요"), ("합니다", "해요"), ("있습니다", "있어요"), ("없습니다", "없어요")]


def _has_batchim(ch: str) -> bool:
    code = ord(ch) - 0xAC00
    return 0 <= code <= 11171 and code % 28 != 0


def to_haeyo(text: str) -> str:
    """문장 끝의 합니다체를 해요체로 바꾼다."""
    def fix(m: re.Match) -> str:
        word, end = m.group(1), m.group(2)
        for a, b in _HAEYO:
            if word.endswith(a):
                return word[: -len(a)] + b + end
        if word.endswith("입니다") and len(word) > 3:
            stem = word[:-3]
            return stem + ("이에요" if _has_batchim(stem[-1]) else "예요") + end
        return m.group(0)
    return re.sub(r"(\S+?니다)([.!?]|$)", fix, text)


def _source_text(b: Briefing) -> str:
    return f"{b.headline} {b.summary} {b.why} {b.given}"


def _bad_digits(text: str, source: str) -> list[str]:
    return [d for d in _DIGITS.findall(text) if d not in source]


def _ends_with_yo(text: str) -> bool:
    """제목이 해요체('…요')로 끝나는지. 끝의 문장부호는 무시한다."""
    return text.strip().rstrip(".!?…").endswith("요")


def short_title(text: str, limit: int) -> str:
    """목차용 한 줄 제목: 들어가면 그대로, 길면 띄어쓰기 단위로 limit 안까지(말줄임 없음)."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    out = ""
    for w in text.split():
        if len(f"{out} {w}".strip()) > limit:
            break
        out = f"{out} {w}".strip()
    return out or text[:limit]


def _check_item(it, b: Briefing, cfg: CardsConfig) -> list[str]:
    """기사 한 건의 문제 목록. 없으면 빈 목록."""
    probs = []
    for name, text, mx in (("headline", it.headline, cfg.headline_max), ("short", it.short, cfg.toc_max),
                           ("summary", it.summary, cfg.summary_max), ("why", it.why, cfg.why_max)):
        if not text.strip():
            probs.append(f"{name}이 비어 있습니다")
        elif len(text) > mx:
            probs.append(f"{name}이 {len(text)}자입니다. {mx}자 이내로 줄이세요")
    for name, text in (("headline", it.headline), ("short", it.short)):
        if text.strip() and _ends_with_yo(text):
            probs.append(f"{name}은 '요'로 끝내지 말고 명사형으로 끝내세요")
    joined = f"{it.headline} {it.short} {it.summary} {it.why}"
    if not is_korean(joined):
        probs.append("한국어로 쓰세요")
    if "unconfirmed" in b.labels and not any(w in it.summary for w in _REPORT_WORDS):
        probs.append("보도 기사인데 확정처럼 씀(~로 알려졌다처럼 쓰기)")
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
    elif _ends_with_yo(t):
        probs.append("cover_title은 '요'로 끝내지 말고 '~다' 또는 명사형으로 끝내세요")
    elif _bad_digits(t, " ".join(_source_text(b) for b in verified)):
        probs.append("cover_title에 본문에 없는 숫자가 있습니다")
    tags = _norm_tags(edit.hashtags)
    if len(tags) != cfg.hashtags or not all(_TAG.fullmatch(x) for x in tags):
        probs.append(f"hashtags는 공백 없는 단어 정확히 {cfg.hashtags}개여야 합니다")
    return probs


def _short_reason(probs: Sequence[str]) -> str:
    return "; ".join(p.split(". ")[0] for p in probs[:2]) or "응답 없음"


def _fallback_item(rank: int, b: Briefing, cfg: CardsConfig, reason: str) -> CardItem:
    """LLM 없이 검수 통과 문장으로 만든다. 문장 중간에서 자르지 않고, 왜 중요한가가 길면 비운다."""
    why = cut_sentences(to_haeyo(b.why), cfg.why_max)
    room = cfg.summary_max if why else cfg.summary_max + cfg.why_max   # why를 비우면 그 자리를 요약이 쓴다
    if "unconfirmed" in b.labels:
        room -= len(REPORT_PREFIX)   # 뒤에 붙일 수 있는 '보도에 따르면 ' 자리를 미리 비운다
    summary = cut_sentences(to_haeyo(b.summary), room)
    if not summary:   # 첫 문장부터 길면 마지막 수단: 띄어쓰기에서 끊고 '…'
        words, summary = to_haeyo(b.summary).split(), ""
        for w in words:
            if len(f"{summary} {w}".strip()) > room - 1:
                break
            summary = f"{summary} {w}".strip()
        summary += "…"
    if "unconfirmed" in b.labels and not any(w in summary for w in _REPORT_WORDS):
        summary = REPORT_PREFIX + summary   # 보도 기사를 확정처럼 읽히지 않게
    headline = b.headline if len(b.headline) <= cfg.headline_max else short_title(b.headline, cfg.headline_max)
    return CardItem(rank=rank, headline=headline, short=short_title(headline, cfg.toc_max), summary=summary, why=why, source=b.source, at=b.at,
                    url=b.url, note=f"대체: {reason}", labels=list(b.labels), pick=b.rank + 1)


def make_card_edit(llm: LLMClient, cfg: CardsConfig):
    """card_edit 노드를 만든다. 올리는 오류: LLMAuthError(그대로). 그 밖의 LLMError는 기사 단위로 건너뛰거나 대체한다."""
    def card_edit(state: BriefState) -> dict:
        verified = list(state["verified"])
        collected = len(state["collected"])
        skipped = len(state.get("skipped", []))
        if not verified:
            news = CardNews(cover_title=EMPTY_TITLE, cover_subtitle=f"검수를 넘은 소식이 없어 {skipped}건을 뺐어요" if skipped > 0 else "",
                            hashtags=FALLBACK_TAGS[: cfg.hashtags], items=[], collected_count=collected,
                            skipped_count=skipped)
            return {"card_news": news, "log": ["⑤ 카드 편집   새 소식 없음 (LLM 호출 없음)"]}

        system = editor_system(cfg)
        note, retries, log_extra = "", 0, []
        accepted: dict[int, CardEditItem] = {}
        last_probs: dict[int, list[str]] = {n: ["응답 없음"] for n in range(1, len(verified) + 1)}
        cover: tuple[str, list[str]] | None = None

        # 1) 전체 요청, 문제가 있으면 전체 재요청 한 번. 통과한 기사는 그때그때 확정한다
        for attempt in range(2):
            try:
                edit = llm.structured(system, editor_user(verified, note), CardEdit)
            except LLMAuthError:
                raise  # 키 문제는 건너뛰지 않고 바로 멈춘다
            except LLMError as e:
                problems = [f"응답을 받지 못했습니다 ({e})"]
            else:
                by_no = {it.no: it for it in edit.items}
                if cover is None and not _check_cover(edit, verified, cfg):
                    cover = (edit.cover_title.strip(), _norm_tags(edit.hashtags))
                problems = [] if cover else _check_cover(edit, verified, cfg)
                for n, b in enumerate(verified, 1):
                    if n in accepted:
                        continue
                    it = by_no.get(n)
                    ps = [f"기사 {n}이 빠졌습니다"] if it is None else _check_item(it, b, cfg)
                    if ps:
                        last_probs[n] = ps
                        problems += [f"기사 {n}: {p}" for p in ps]
                    else:
                        accepted[n] = it
            if not problems:
                break
            if attempt == 0:
                retries = 1
                note = retry_note(problems)
                log_extra.append(f"   재요청 이유: {_short_reason(problems)}")

        # 2) 아직 실패한 기사만 한 건씩 다시 요청
        for n, b in enumerate(verified, 1):
            if n in accepted:
                continue
            try:
                one = llm.structured(system, editor_user([b], item_note(last_probs[n])), CardEditItem)
            except LLMAuthError:
                raise  # 키 문제는 건너뛰지 않고 바로 멈춘다
            except LLMError:
                continue
            ps = _check_item(one, b, cfg)
            if ps:
                last_probs[n] = ps
            else:
                accepted[n] = one
                log_extra.append(f"   #{n:02d} 기사만 다시 요청해 통과")

        # 3) 그래도 실패한 기사는 대체
        items: list[CardItem] = []
        fallbacks = 0
        for n, b in enumerate(verified, 1):
            it = accepted.get(n)
            if it is None:
                reason = _short_reason(last_probs[n])
                items.append(_fallback_item(n, b, cfg, reason))
                fallbacks += 1
                log_extra.append(f"   #{n:02d} 대체: {reason}")
            else:
                items.append(CardItem(rank=n, headline=it.headline.strip(), short=it.short.strip(), summary=it.summary.strip(),
                                      why=it.why.strip(), source=b.source, at=b.at, url=b.url, labels=list(b.labels), pick=b.rank + 1))
        if cover is None:
            cover = (cut_sentences(items[0].headline, cfg.cover_title_max) or items[0].headline,
                     FALLBACK_TAGS[: cfg.hashtags])
            log_extra.append("   표지 제목·해시태그는 대체 문구를 썼습니다")
        news = CardNews(cover_title=cover[0], cover_subtitle=subtitle(len(items)), hashtags=cover[1], items=items,
                        collected_count=collected, skipped_count=skipped)
        mapping = ", ".join(f"{'선별 ' if i == 0 else ''}#{it.pick}→#{it.rank:02d}" for i, it in enumerate(items))   # 카드 번호는 검수 통과분만 다시 매긴다
        return {"card_news": news,
                "log": [f"⑤ 카드 편집   {len(items)}건 · 재요청 {retries} · 대체 {fallbacks}", f"   카드 번호: {mapping}"] + log_extra}

    return card_edit
