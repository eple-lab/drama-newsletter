"""② 선별 노드: 기사를 한 건씩 점수 매기고(LLM) 라벨·가산·감점(코드)으로 총점을 내 상위 건을 고른다.

하는 일
1. 기사를 묶음(BATCH건)으로 LLM에 보내 기사마다 0~10점과 범위·공식·미확정·사건 판단을 받는다. 없는 번호는 버리고, 중복 번호는 첫 번째만 쓰고, 점수는 0~10으로 자른다.
2. 코드가 라벨(확정·수치·보도)을 붙이고 가산·감점해 총점을 낸다. 제목의 '[단독]' 표기는 LLM이 놓쳐도 코드가 잡는다. 공식 소스는 '보도'가 되지 않는다.
3. 범위 밖 → 같은 사건 중복 → 하한 미달 → 건수 초과 순으로 떨어뜨리고 이유를 적는다. 모든 기사는 scored에 한 번씩 남는다.
4. 모은 기사가 0건이면 LLM을 부르지 않는다. 묶음이 실패하면 그 묶음만 '점수 실패'로 기록하고, 모든 묶음이 실패하면 오류로 끝낸다.

근거: docs/01-prd.md 5절 ② · D-0015

이력
2026-12-18  eple  처음 작성 — 선별 노드
2026-12-20  eple  인증 실패(LLMAuthError)는 건너뛰지 않고 그대로 올림
2026-12-20  eple  예선이 모두 실패하면 마지막 오류를 메시지에 붙임
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
2026-12-21  eple  비교 선별(예선·본선)을 한 건씩 점수 + 라벨 + 탈락 이유 기록으로 바꿈 (D-0015)
2026-12-21  eple  첫 dry-run 반영: 매체 기사 확정은 제목 공식 표현 + LLM 동의, 비슷한 사건 이름도 중복 (D-0015)
2026-12-21  eple  실행 로그에 제목·인용·주소 대신 소스·번호·사유 코드, run-report.md (D-0011, D-0016)
"""
from __future__ import annotations

import re

from newsletter.config.settings import SelectRules
from newsletter.domain.models import LABEL_KO, Article, Scored, ScoreItem, ScoreSheet
from newsletter.llm.base import LLMAuthError, LLMClient, LLMError
from newsletter.prompts.select import select_system, select_user

_NUMBER = re.compile(r"\d+(?:\.\d+)?\s*(?:%|퍼센트|위)")


def code_hits(article: Article, rules: SelectRules) -> dict[str, bool]:
    """제목·요약의 표현으로 코드가 먼저 붙이는 표시. 공식·미확정 표현은 제목만 본다."""
    text = f"{article.title} {article.summary}"
    return {
        "official_phrase": any(p in article.title for p in rules.official_phrases),
        "unconfirmed_phrase": any(p in article.title for p in rules.unconfirmed_phrases),
        "figure": any(w in text for w in rules.figure_words) and bool(_NUMBER.search(text)),
    }


def decide_labels(article: Article, item: ScoreItem, hits: dict[str, bool]) -> list[str]:
    """라벨을 정한다(순서: official, figure, unconfirmed). 공식 소스는 '보도'가 되지 않는다.

    매체 기사의 확정은 제목 공식 표현(코드)과 LLM 판단이 둘 다 있어야 한다(D-0015: 코드 → LLM 확인).
    LLM 판단만으로 붙이면 인터뷰·회차 줄거리까지 확정이 된다(첫 dry-run 2026-12-21). 미확정 표현은 코드가 단독으로 잡는다.
    """
    unconfirmed = article.kind != "official" and (hits["unconfirmed_phrase"] or item.unconfirmed)
    official = not unconfirmed and (article.kind == "official" or (hits["official_phrase"] and item.official))
    labels = []
    if official:
        labels.append("official")
    if hits["figure"]:
        labels.append("figure")
    if unconfirmed:
        labels.append("unconfirmed")
    return labels


_NOT_KEY = re.compile(r"[\s\W_]+")


def _bigrams(key: str) -> set[str]:
    return {key[i:i + 2] for i in range(len(key) - 1)} or {key}


def same_event(a: str, b: str) -> bool:
    """사건 이름이 같은 사건을 가리키는지. LLM이 묶음마다 이름을 조금 다르게 붙여서(첫 dry-run 2026-12-21)
    공백·기호를 지우고 두 글자 조각의 겹침(자카드 0.6 이상)이나 4글자 이상 포함 관계로 본다."""
    ka, kb = _NOT_KEY.sub("", a.lower()), _NOT_KEY.sub("", b.lower())
    if not ka or not kb:
        return False
    if ka == kb or (min(len(ka), len(kb)) >= 4 and (ka in kb or kb in ka)):
        return True
    ba, bb = _bigrams(ka), _bigrams(kb)
    return len(ba & bb) / len(ba | bb) >= 0.6


def total_score(item: ScoreItem, labels: list[str], rules: SelectRules) -> float:
    return (item.score + rules.official_bonus * ("official" in labels) + rules.figure_bonus * ("figure" in labels)
            + rules.unconfirmed_penalty * ("unconfirmed" in labels))


def _failed(a: Article, why: str, reason: str) -> Scored:
    return Scored(article=a, llm_score=None, score=None, labels=[], reason=reason, selected=False, drop=why)


def make_select(llm: LLMClient, criteria: str, batch: int, target: int, min_score: float, rules: SelectRules):
    """select 노드를 만든다. 올리는 오류: LLMAuthError(그대로), LLMError(모든 묶음이 실패)."""
    def select(state) -> dict:
        items = state["collected"]
        if not items:
            return {"picked": [], "scored": [], "log": ["② 선별   0건"]}

        ok: list[tuple[Article, ScoreItem, list[str], float]] = []  # 점수를 받은 기사
        out_scope: list[Scored] = []
        failures: list[Scored] = []
        log_fail: list[str] = []
        last_error: LLMError | None = None
        batches = 0
        for start in range(0, len(items), batch):
            chunk = items[start:start + batch]
            batches += 1
            hits = [code_hits(a, rules) for a in chunk]
            try:
                sheet = llm.structured(select_system(criteria), select_user(chunk, hits), ScoreSheet)
            except LLMAuthError:
                raise  # 키 문제는 건너뛰지 않고 바로 멈춘다
            except LLMError as e:
                last_error = e
                n = start // batch + 1
                failures += [_failed(a, f"점수 실패: 묶음 {n}", str(e)[:200]) for a in chunk]
                log_fail.append(f"   점수 묶음 {n} 실패 · {e}")
                continue
            got: dict[int, ScoreItem] = {}
            for s in sheet.scores:
                if 0 <= s.index < len(chunk) and s.index not in got:  # 목록에 없는 번호는 버리고 첫 번째만 쓴다
                    got[s.index] = s.model_copy(update={"score": max(0, min(10, s.score))})
            for i, a in enumerate(chunk):
                s = got.get(i)
                if s is None:
                    failures.append(_failed(a, "점수 없음: LLM 응답에 빠짐", "LLM 응답에 이 기사가 없음"))
                    continue
                labels = decide_labels(a, s, hits[i])
                if not s.in_scope:
                    out_scope.append(Scored(article=a, llm_score=s.score, score=total_score(s, labels, rules),
                                            labels=labels, event=s.event, reason=s.reason, selected=False,
                                            drop="범위 밖"))
                    continue
                ok.append((a, s, labels, total_score(s, labels, rules)))

        if last_error is not None and len(log_fail) == batches:
            raise LLMError(f"선별 점수 매기기가 모두 실패했습니다 (마지막 오류: {last_error})")

        ok.sort(key=lambda r: (-r[3], "official" not in r[2], "figure" not in r[2], -r[0].at.timestamp()))
        seen: dict[str, str] = {}
        scored: list[Scored] = []
        picked: list[Article] = []
        counts = {"중복": 0, "하한 미달": 0, "건수 초과": 0}
        for a, s, labels, score in ok:
            key = s.event.strip().lower()
            drop = ""
            first = next((t for k, t in seen.items() if key and same_event(k, key)), None)
            if first is not None:
                drop = f"중복: {first[:30]}"
                counts["중복"] += 1
            elif score < min_score:
                drop = "하한 미달"
                counts["하한 미달"] += 1
            elif len(picked) >= target:
                drop = "건수 초과"
                counts["건수 초과"] += 1
            if not drop:
                picked.append(a.model_copy(update={"labels": labels, "score": score}))
                if key:
                    seen[key] = a.title
            scored.append(Scored(article=a, llm_score=s.score, score=score, labels=labels, event=s.event,
                                 reason=s.reason, selected=not drop, drop=drop))
        # 범위 밖은 점수순 정렬 대상에서 빠졌으므로 정렬된 기록 뒤에 둔다
        scored += out_scope + failures
        missing = sum(1 for f in failures if f.drop.startswith("점수 없음"))
        lines = [f"② 선별   {len(items)}건 → {len(picked)}건 (범위 밖 {len(out_scope)} · 하한 미달 {counts['하한 미달']}"
                 f" · 중복 {counts['중복']} · 건수 초과 {counts['건수 초과']} · 점수 실패 {len(failures) - missing}"
                 f" · 점수 없음 {missing})"]
        lines += log_fail
        for n, p in enumerate(picked, 1):   # 선별 #n = 고른 순서(기사 rank + 1). 제목은 로그에 넣지 않는다(D-0011)
            names = "·".join(LABEL_KO[x] for x in p.labels) or "라벨 없음"
            lines.append(f"   ✓ {p.score:.0f}점 [{names}] {p.source} · 선별 #{n}")
        return {"picked": picked, "scored": scored, "log": lines}

    return select
