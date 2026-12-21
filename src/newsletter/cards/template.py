"""카드뉴스 HTML 템플릿: 표지·Top5·기사·마무리 카드를 HTML 문자열로 만든다.

하는 일
1. CardNews와 날짜로 카드 HTML(300x375 CSS px, 1080x1350으로 그린다)을 만든다: 표지, Top5, 기사 N장, 마무리.
2. 들어가는 모든 동적 값은 html.escape를 거친다. HTML에는 JavaScript를 넣지 않고, CSP(script-src 'none')로 스크립트를 막는다.
3. 긴 글은 설정의 글자 수 한도로 먼저 자른다(넘치면 .c의 overflow:hidden이 마지막 방어선). 기사가 0건이면 표지와 마무리만 만든다.

근거: docs/01-prd.md 5절 · D-0011

이력
2026-12-18  eple  처음 작성 — 카드 8종 HTML 템플릿
2026-12-18  eple  표지 제목 줄바꿈을 브라우저에 맡김("AI"만 한 줄 남던 문제) (D-0011)
2026-12-18  eple  왜 중요한가가 빈 대체 카드는 그 칸을 뺌 (D-0012)
2026-12-21  eple  마무리 문구에서 '7시 30분' 뺌 (예약 실행 시각이 바뀌고 늦게 시작할 수 있어서, D-0013)
2026-12-21  eple  TOP 5 목차는 짧은 제목(short) 사용 (D-0012)
2026-12-21  eple  기사 카드에 라벨 칩·보도 안내, TOP 5 아래 줄을 점수 선별과 검수 제외 건수로 (D-0015, D-0016)
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta, timezone
from html import escape

from newsletter.config.settings import CardsConfig
from newsletter.domain.models import LABEL_KO, CardNews

KST = timezone(timedelta(hours=9))

HEAD = (
    '<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">'
    '<meta http-equiv="Content-Security-Policy" content="script-src \'none\'">'
    '<link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css">'
    "<style>"
    "html,body{margin:0;background:#f8f7f3}"
    ".c{width:300px;height:375px;background:#f8f7f3;color:#111;padding:26px 26px 22px;box-sizing:border-box;"
    "position:relative;display:flex;flex-direction:column;overflow:hidden;word-break:keep-all;"
    'font-family:Pretendard,"Noto Sans CJK KR","Noto Sans KR","Malgun Gothic",sans-serif}'
    ".c p{margin:0}"
    ".tag{position:absolute;right:24px;top:22px;text-align:right;color:#4f7a4a;font-size:14px;line-height:1.35}"
    ".q{position:absolute;right:18px;bottom:14px}"
    ".t{font-weight:700;letter-spacing:-0.02em}"
    ".b{font-size:14px;line-height:1.75;color:#222}"
    ".one{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}"
    "</style></head><body>"
)
TAIL = "</body></html>"

QUILL = (
    '<svg class="q" viewBox="0 0 40 40" width="34" height="34" aria-hidden="true">'
    '<path d="M33 4c-9 1-17 7-21 16-2 4-3 8-3 12l3-3c3 0 7-1 10-4l-5 0 7-3c3-3 5-7 6-11l-5 1 6-4c1-1 2-3 2-4z" fill="#4f7a4a"/>'
    '<path d="M31 6 C22 13 14 22 8 34" fill="none" stroke="#f8f7f3" stroke-width="1.2" stroke-linecap="round"/>'
    '<path d="M8 34 L5 37" stroke="#4f7a4a" stroke-width="1.6" stroke-linecap="round"/>'
    '<path d="M3 38 q2 -2 4 -1 q2 1 4 -1" fill="none" stroke="#4f7a4a" stroke-width="1" stroke-linecap="round"/></svg>'
)


@dataclass(frozen=True)
class CardHtml:
    name: str       # 파일 이름(확장자 제외). 예: 03-article-01
    html: str


def _e(text: object) -> str:
    return escape(str(text), quote=True)


def clamp(text: str, limit: int) -> str:
    """limit자를 넘으면 limit-1자 + …로 자른다."""
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: max(limit - 1, 0)].rstrip() + "…"




def _mmdd(day: str) -> str:
    m = re.fullmatch(r"\d{4}-(\d{2})-(\d{2})", day)
    return f"{m.group(1)}.{m.group(2)}" if m else day


def _card(tag: str, body: str) -> str:
    return f'{HEAD}<div class="c"><p class="tag">eple-lab<br>{_e(tag)}</p>{body}{QUILL}</div>{TAIL}'


def cover(news: CardNews, day: str) -> str:
    # 줄바꿈은 브라우저(word-break:keep-all)에 맡긴다. 글자 수로 자르면 "AI"만 한 줄에 남는다 (2026-12-18 실제 렌더)
    lines = _e(" ".join(news.cover_title.split()))
    tags = " &nbsp;".join(f"#{_e(t)}" for t in news.hashtags)
    sub = f'<p class="b" style="margin-top:16px;color:#444">{_e(news.cover_subtitle)}</p>' if news.cover_subtitle else ""
    body = (f'<div style="margin-top:auto;margin-bottom:auto"><p class="t" style="font-size:34px;line-height:1.3">{lines}</p>'
            f'{sub}</div><p style="font-size:14px;color:#222">{tags}</p>')
    return _card(_mmdd(day), body)


def top5(news: CardNews, day: str, cfg: CardsConfig) -> str:
    rows = "".join(
        f'<p class="one" style="font-size:14px;line-height:1.5;color:#222;padding:3px 0">'
        f'<span style="color:#4f7a4a;font-weight:700">{it.rank:02d}</span>&ensp;{_e(clamp(it.short or it.headline, cfg.toc_max))}</p>'
        for it in news.items)
    foot = _e(f"{news.collected_count}건 중 점수로 골랐어요")
    if news.skipped_count > 0:
        foot += "<br>" + _e(f"검수에서 {news.skipped_count}건 뺐어요")   # 한 줄이면 깃펜 그림과 겹친다 (2026-12-21 렌더)
    body = (f'<p class="t" style="font-size:22px;line-height:1.4;margin-top:56px">오늘 고른<br>{len(news.items)}가지 소식</p>'
            f'<div style="margin-top:24px">{rows}</div>'
            f'<p style="font-size:13px;color:#888;margin-top:18px">{foot}</p>')
    return _card(_mmdd(day), body)


# 라벨 칩 모양. LABEL_KO에 없는 값은 칩을 그리지 않는다(글자도 HTML에 넣지 않음)
_CHIP_STYLE = {
    "official": "background:#4f7a4a;border:1px solid #4f7a4a;color:#fff",
    "figure": "background:transparent;border:1px solid #4f7a4a;color:#4f7a4a",
    "unconfirmed": "background:transparent;border:1px solid #b26a00;color:#b26a00",
}


def _chips(labels: list[str]) -> str:
    chips = "".join(
        f'<span style="display:inline-block;font-size:12px;padding:2px 8px;border-radius:10px;margin-right:6px;{_CHIP_STYLE[k]}">'
        f'{_e(LABEL_KO[k])}</span>' for k in labels if k in LABEL_KO and k in _CHIP_STYLE)
    return f'<p style="margin-top:56px;line-height:1.4">{chips}</p>' if chips else ""


def article(news: CardNews, index: int, cfg: CardsConfig) -> str:
    it = news.items[index]
    when = it.at.astimezone(KST)
    # 왜 중요한가가 비면(대체 카드) 그 칸을 빼고 요약이 자리를 쓴다
    room = cfg.summary_max if it.why else cfg.summary_max + cfg.why_max
    why = f'<p class="b" style="margin-top:12px">{_e(clamp(it.why, cfg.why_max))}</p>' if it.why else ""
    chips = _chips(it.labels)
    head_top = "8px" if chips else "64px"
    # 보도 안내는 따로 한 줄. 출처 줄과 한 줄이면 두 줄로 넘어가 깃펜 그림과 겹친다 (2026-12-21 렌더)
    unconf = ('<p style="font-size:12px;color:#b26a00;margin-top:auto">보도 단계 · 확정 아님</p>'
              if "unconfirmed" in it.labels else "")
    src_top = "4px" if unconf else "auto"   
    body = (f'{chips}<p class="t" style="font-size:22px;line-height:1.45;margin-top:{head_top}">{_e(clamp(it.headline, cfg.headline_max))}</p>'
            f'<p class="b" style="margin-top:28px">{_e(clamp(it.summary, room))}</p>'
            f'{why}'
            f'{unconf}<p style="font-size:13px;color:#888;margin-top:{src_top};padding-right:40px">{_e(it.source)} · {when.month}월 {when.day}일</p>')
    return _card(f"#{it.rank:02d}", body)


def outro(day: str) -> str:
    body = ('<p class="t" style="font-size:22px;line-height:1.45;margin-top:auto;margin-bottom:auto">원문은 카드마다<br>링크로 이어져 있어요.</p>'
            '<p style="font-size:14px;color:#222;line-height:1.7">내일 아침에<br>다시 만나요</p>')
    return _card(_mmdd(day), body)


def build_cards(news: CardNews, day: str, cfg: CardsConfig) -> list[CardHtml]:
    """카드 순서대로 (이름, HTML) 목록. 이름의 번호는 실제 장수에 맞춰 이어진다."""
    cards = [CardHtml("cover", cover(news, day))]
    if news.items:
        cards.append(CardHtml("top5", top5(news, day, cfg)))
        cards += [CardHtml(f"article-{it.rank:02d}", article(news, i, cfg)) for i, it in enumerate(news.items)]
    cards.append(CardHtml("outro", outro(day)))
    return [CardHtml(f"{n:02d}-{c.name}", c.html) for n, c in enumerate(cards, 1)]
