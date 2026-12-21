"""실행 결과를 result/<날짜-시각>/ 폴더에 저장한다(contents.md, card-news.md, run-report.md, 카드 PNG).

하는 일
1. KST 발행 시각으로 폴더 이름을 정한다(YYYY-MM-DD-HHMM). 이미 있으면 -초(SS)를 붙이고, 그래도 겹치면 숫자를 더 붙인다.
2. contents.md에는 검수를 통과한 본문 전체(줄이지 않음)와 실행 로그·보안 경고를, card-news.md에는 카드에 쓴 줄인 글을 쓴다.
3. selection-log.jsonl에 기사마다 한 줄(점수·라벨·고름/탈락 이유)을 쓴다. 선별 기록(scored)을 안 주면 빈 파일이다.
4. run-report.md에 선별·검수·보안 경고 근거를 한 문서로 모은다(제목·주소·이유 문장은 로그가 아니라 여기에만).
5. 카드 PNG를 폴더로 복사한다. 저장 여부(SAVE_RESULTS, GitHub Actions)의 판단은 설정이 하고, 여기서는 하지 않는다.

근거: docs/02-enterprise-architecture.md 2.3 · D-0011

이력
2026-12-18  eple  처음 작성 — 결과 저장
2026-12-18  eple  card-news.md에 대체 이유 표시 (D-0012)
2026-12-21  eple  마무리 문구에서 '7시 30분' 뺌 (D-0013)
2026-12-21  eple  TOP 5 목차에 짧은 제목 기록
2026-12-21  eple  selection-log.jsonl 저장 추가 (D-0015)
2026-12-21  eple  contents.md에 라벨·'검수에서 뺀 기사' 절, 제목 '드라마 브리핑', card-news.md 점수 선별 문구 (D-0015, D-0016)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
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


def _cell(text: object) -> str:
    """표 칸에 넣을 글: 줄바꿈을 공백으로, 세로줄은 막는다."""
    return " ".join(str(text).split()).replace("|", "\\|")


def _drop_kind(drop: str) -> str:
    return drop.split(":")[0].strip() or "기타"


def _score_text(s: Scored) -> str:
    if s.score is None:
        return "-"
    bonus = s.score - (s.llm_score or 0)
    return f"{s.score:.0f} (LLM {s.llm_score}{bonus:+.0f})" if bonus else f"{s.score:.0f} (LLM {s.llm_score})"


def run_report_md(now: datetime, day: str, info: RunInfo, log: Sequence[str], scored: Sequence[Scored],
                  verified: Sequence[Briefing], skipped: Sequence[str], verify_details: Sequence[dict],
                  security_events: Sequence[dict], news: CardNews | None, card_files: Sequence[str] = (),
                  dry_run: bool | None = None) -> str:
    """한 번의 실행을 한 문서로 모은 보고서. 흩어진 근거 파일(선별 기록·본문·보안 로그)을 한 번에 검토하게 한다.

    건수는 로그 줄에서 뽑지 않고 받은 데이터로 센다. 기사 제목·주소·이유 문장은 여기(로컬)에만 있다.
    """
    kst = now.astimezone(KST)
    mode = " · dry-run" if dry_run is True else (" · 발송" if dry_run is False else "")
    out = [f"# 실행 보고 {kst:%Y-%m-%d %H:%M} · {info.provider}/{info.model}{mode}", ""]

    selected = [s for s in scored if s.selected]
    dropped = [s for s in scored if not s.selected]
    rewrites = sum(1 for d in verify_details if d.get("result") == "rewrite")
    cards = len(news.items) if news else 0
    out += ["## 한눈에", "", "| 단계 | 건수 |", "| --- | --- |",
            f"| 수집(보안 검사 통과) | {len(scored)} |", f"| 선별 | {len(selected)} |",
            f"| 검수 통과 | {len(verified)} |", f"| 검수 다시 쓰기(회) | {rewrites} |", f"| 검수 건너뜀 | {len(skipped)} |",
            f"| 카드 | {cards} |", f"| 보안 경고 | {len(security_events)} |", ""]

    by_rank: dict[int, list[dict]] = {}
    for d in verify_details:
        by_rank.setdefault(d.get("rank", 0), []).append(d)
    card_no = {b.url: i for i, b in enumerate(verified, 1)}
    ver_by_url = {b.url: b for b in verified}
    out += ["## 고른 기사", ""]
    if selected:
        out += ["| 선별 # | 카드 # | 점수 | 라벨 | 소스 | 제목 | 원문 링크 | 검수 |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    else:
        out += ["고른 기사가 없어요."]
    for n, s in enumerate(selected, 1):
        a = s.article
        b = ver_by_url.get(a.url)
        if b is not None:
            result = "1차 통과" if b.rewrites == 0 else f"다시 쓰기 {b.rewrites}회 뒤 통과"
        elif any(d.get("result") in ("skip", "call_error") for d in by_rank.get(n - 1, [])):
            result = "건너뜀"
        else:
            result = "작성 제외"
        label = "·".join(LABEL_KO[x] for x in s.labels if x in LABEL_KO) or "-"
        out.append(f"| {n} | {card_no.get(a.url, '건너뜀')} | {_score_text(s)} | {label} | {_cell(a.source)} | "
                   f"{_cell(a.title)} | {a.url} | {result} |")
    out.append("")

    out += ["## 탈락 기사", ""]
    if dropped:
        kinds: dict[str, list[Scored]] = {}
        for s in dropped:
            kinds.setdefault(_drop_kind(s.drop), []).append(s)
        out += ["| 사유 | 건수 |", "| --- | --- |"] + [f"| {_cell(k)} | {len(v)} |" for k, v in kinds.items()] + [""]
        for k, v in kinds.items():
            top = sorted(v, key=lambda s: -(s.score if s.score is not None else -1))[:5]
            out += [f"### {k} (점수 높은 순 최대 5건)", ""]
            out += [f"- {_cell(s.article.title)} · {_cell(s.article.source)} · {_cell(s.reason)}" for s in top] + [""]
    else:
        out += ["탈락한 기사가 없어요.", ""]
    out += ["전체 기록은 [selection-log.jsonl](selection-log.jsonl)에 있어요.", ""]

    out += ["## 검수 상세", ""]
    if by_rank:
        names = {"pass": "통과", "rewrite": "다시 쓰기", "skip": "건너뜀", "call_error": "호출 오류"}
        layers = {"code": "코드 대조", "meaning": "뜻 대조", "": "-"}
        for rank in sorted(by_rank):
            first = by_rank[rank][0]
            out += [f"### 선별 #{rank + 1} · {_cell(first.get('source', ''))} · {_cell(first.get('title', ''))}", ""]
            for d in sorted(by_rank[rank], key=lambda d: d.get("round", 0)):
                out.append(f"- {d.get('round')}차: {names.get(d.get('result'), d.get('result'))} · "
                           f"{layers.get(d.get('layer', ''), d.get('layer'))} · 사유 코드 {', '.join(d.get('codes') or []) or '-'}")
                out += [f"  - {_cell(p)}" for p in d.get("problems") or []]
            out.append("")
    else:
        out += ["검수한 기사가 없어요.", ""]

    out += ["## 보안 경고", ""]
    if security_events:
        for e in security_events:
            out += [f"- {_cell(e.get('source', ''))} · 방식 {_cell(e.get('method', ''))} · {e.get('url', '')}",
                    f"  - 걸린 문장: {_cell(str(e.get('snippet', ''))[:80])}"]
        out.append("")
    else:
        out += ["없음", ""]

    day_log = kst.strftime("%Y%m%d")
    out += ["## 파일", "", "같은 폴더:", ""]
    out += [f"- {n}" for n in card_files]
    out += ["- contents.md (본문 전체와 실행 로그)", "- card-news.md (카드에 쓴 줄인 글)", "- selection-log.jsonl (기사별 점수·탈락 이유)", "",
            f"저장소의 `logs/security-{day_log}.jsonl`에 보안 경고의 주소·문장·방식이 있어요(git 제외).", ""]
    return "\n".join(out)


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
             news: CardNews, cards: Sequence[RenderedCard], scored: Sequence[Scored] = (), skipped: Sequence[str] = (),
             verify_details: Sequence[dict] = (), security_events: Sequence[dict] = (), dry_run: bool | None = None) -> Path:
        folder = self._new_dir(now)
        (folder / "contents.md").write_text(contents_md(day, info, log, verified, skipped), encoding="utf-8")
        (folder / "card-news.md").write_text(card_news_md(day, news, cards), encoding="utf-8")
        (folder / "selection-log.jsonl").write_text(selection_log_lines(scored), encoding="utf-8")
        (folder / "run-report.md").write_text(
            run_report_md(now, day, info, log, scored, verified, skipped, verify_details, security_events, news,
                          [c.filename for c in cards], dry_run), encoding="utf-8")
        for c in cards:
            shutil.copyfile(c.path, folder / c.filename)
        return folder
