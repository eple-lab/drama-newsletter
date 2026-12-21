"""실행 결과를 result/<날짜-시각>/ 폴더에 저장한다(contents.md, card-news.md, 카드 PNG).

하는 일
1. KST 발행 시각으로 폴더 이름을 정한다(YYYY-MM-DD-HHMM). 이미 있으면 -초(SS)를 붙이고, 그래도 겹치면 숫자를 더 붙인다.
2. contents.md에는 검수를 통과한 본문 전체(줄이지 않음)와 실행 로그·보안 경고를, card-news.md에는 카드에 쓴 줄인 글을 쓴다.
3. selection-log.jsonl에 기사마다 한 줄(점수·라벨·고름/탈락 이유)을 쓴다. 선별 기록(scored)을 안 주면 빈 파일이다.
4. 카드 PNG를 폴더로 복사한다. 저장 여부(SAVE_RESULTS, GitHub Actions)의 판단은 설정이 하고, 여기서는 하지 않는다.

근거: docs/02-enterprise-architecture.md 2.3 · D-0011

이력
2026-12-18  eple  처음 작성 — 결과 저장
2026-12-18  eple  card-news.md에 대체 이유 표시 (D-0012)
2026-12-21  eple  마무리 문구에서 '7시 30분' 뺌 (D-0013)
2026-12-21  eple  TOP 5 목차에 짧은 제목 기록
2026-12-21  eple  selection-log.jsonl 저장 추가 (D-0015)
2026-12-21  eple  contents.md에 라벨·'검수에서 뺀 기사' 절, 제목 '드라마 브리핑', card-news.md 점수 선별 문구 (D-0015, D-0016)
"""
from __future__ import annotations

import json
import shutil
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path

from newsletter.domain.models import LABEL_KO, Briefing, CardNews, RenderedCard, RunInfo, Scored

KST = timezone(timedelta(hours=9))


def contents_md(day: str, info: RunInfo, log: Sequence[str], verified: Sequence[Briefing],
                skipped: Sequence[str] = ()) -> str:
    out = [f"# {day} 드라마 브리핑 · 생성: {info.provider} / {info.model}", "", "## 실행 로그", "", "```", *log, "```", ""]
    if not verified:
        out += ["오늘은 새 소식이 없어요.", ""]
    for i, b in enumerate(verified, 1):
        tag = "·".join(LABEL_KO[k] for k in b.labels if k in LABEL_KO)
        out += [f"## {i}. {'[' + tag + '] ' if tag else ''}{b.headline}", "", b.summary, "", f"**왜 중요한가** {b.why}", "",
                f"{b.source} · {b.at.astimezone(KST).strftime('%Y-%m-%d %H:%M')} KST · [원문]({b.url})", ""]
    if skipped:
        out += ["## 검수에서 뺀 기사", ""] + [f"- {' '.join(x.split())}" for x in skipped] + [""]
    if info.security_warnings:
        out += [f"## 보안 경고 {info.security_warnings}건", ""] + [f"- {d}" for d in info.security_details] + [""]
    return "\n".join(out)


def card_news_md(day: str, news: CardNews, cards: Sequence[RenderedCard]) -> str:
    names = [c.filename for c in cards]
    out = [f"# {day} 카드뉴스 (카드에 쓴 줄인 글)", "", f"- 표지 제목: {' '.join(news.cover_title.split())}",
           f"- 부제: {news.cover_subtitle}" if news.cover_subtitle else "- 부제: (없음)",
           f"- 해시태그: {' '.join('#' + t for t in news.hashtags)}", ""]
    if news.items:
        out += ["## Top5 카드", ""] + [f"{it.rank:02d}. {it.short or it.headline}" for it in news.items]
        foot = f"{news.collected_count}건 중 점수로 골랐어요"
        if news.skipped_count > 0:
            foot += f" · 검수에서 {news.skipped_count}건 뺐어요"
        out += ["", foot, ""]
    for it in news.items:
        out += [f"## 기사 카드 #{it.rank:02d}", ""] + ([f"> {it.note}", ""] if it.note else []) + [
                f"**{it.headline}**", "", it.summary, "", it.why or "(왜 중요한가: 대체 카드라 비움)", "",
                f"{it.source} · {it.at.astimezone(KST).strftime('%m-%d %H:%M')} KST", f"링크: {it.url}", ""]
    out += ["## 마무리 카드", "", "원문은 카드마다 링크로 이어져 있어요. 내일 아침에 다시 만나요", ""]
    if names:
        out += ["## 이미지 파일", ""] + [f"- {n}" for n in names] + [""]
    return "\n".join(out)


def selection_log_lines(scored: Sequence[Scored]) -> str:
    """선별 기록을 한 줄 JSON(한글 그대로)으로 만든다."""
    rows = []
    for s in scored:
        a = s.article
        rows.append(json.dumps({
            "title": a.title, "url": a.url, "source": a.source, "kind": a.kind, "at": a.at.isoformat(),
            "llm_score": s.llm_score, "score": s.score, "labels": s.labels, "event": s.event,
            "reason": s.reason, "selected": s.selected, "drop": s.drop,
        }, ensure_ascii=False))
    return "".join(r + "\n" for r in rows)


class ResultStore:
    def __init__(self, root: Path) -> None:
        self._root = Path(root)

    def _new_dir(self, now: datetime) -> Path:
        kst = now.astimezone(KST)
        base = kst.strftime("%Y-%m-%d-%H%M")
        candidates = [base, f"{base}-{kst:%S}"] + [f"{base}-{kst:%S}-{n}" for n in range(2, 100)]
        self._root.mkdir(parents=True, exist_ok=True)
        for name in candidates:
            path = self._root / name
            try:
                path.mkdir()
            except FileExistsError:
                continue
            return path
        raise OSError("결과 폴더 이름을 정하지 못했습니다")

    def save(self, now: datetime, day: str, info: RunInfo, log: Sequence[str], verified: Sequence[Briefing],
             news: CardNews, cards: Sequence[RenderedCard], scored: Sequence[Scored] = (), skipped: Sequence[str] = ()) -> Path:
        folder = self._new_dir(now)
        (folder / "contents.md").write_text(contents_md(day, info, log, verified, skipped), encoding="utf-8")
        (folder / "card-news.md").write_text(card_news_md(day, news, cards), encoding="utf-8")
        (folder / "selection-log.jsonl").write_text(selection_log_lines(scored), encoding="utf-8")
        for c in cards:
            shutil.copyfile(c.path, folder / c.filename)
        return folder
