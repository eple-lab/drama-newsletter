"""네이버 뉴스 검색 소스 단위 테스트 (4-2).

하는 일
1. 제목 태그·엔티티 정리, originallink 없을 때 link 사용, 이상한 날짜·오래된 글 거르기를 확인한다.
2. 검색어 일부 실패는 계속하고 전부 실패는 예외로 올리는지 확인한다.
3. 키 값이 예외 메시지·repr에 새지 않고, 키가 없으면 소스를 만들지 않는지 확인한다.

근거: docs/03-decisions.md D-0014 · docs/01-prd.md 5절 ①

이력
2026-12-21  eple  처음 작성 — 네이버 소스 테스트
"""
import logging
from datetime import datetime, timedelta, timezone

import pytest

from newsletter.config.settings import NaverConfig
from newsletter.sources.naver_news import NaverNewsSource, make_naver_source
from tests.fakes import FakeResponse

KST = timezone(timedelta(hours=9))
SECRET = "SECRET-123"


def _pub(hours_ago: float) -> str:
    t = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).astimezone(KST)
    return t.strftime("%a, %d %b %Y %H:%M:%S +0900")


def _item(title="제목", original="https://news.example/a", link="https://n.naver.com/a", pub=None, desc="설명"):
    return {"title": title, "originallink": original, "link": link, "description": desc,
            "pubDate": pub if pub is not None else _pub(1)}


class FakeGet:
    def __init__(self, by_query: dict):
        self.by_query = by_query
        self.calls: list[tuple] = []

    def __call__(self, url, params=None, headers=None):
        self.calls.append((url, params, headers))
        v = self.by_query[params["query"]]
        if isinstance(v, Exception):
            raise v
        if isinstance(v, int):
            return FakeResponse(status_code=v)
        return FakeResponse(data={"items": v})


def _src(get, queries=("q1",)):
    return NaverNewsSource(list(queries), 20, "ID-1", SECRET, get)


def test_title_cleaned_and_fields_mapped():
    get = FakeGet({"q1": [_item(title="<b>김</b>씨 &quot;확정&quot;", desc="<b>설명</b> &amp; 더")]})
    [a] = _src(get).fetch(24)
    assert a.title == '김씨 "확정"' and a.kind == "press" and a.source == "네이버 뉴스"
    assert a.url == "https://news.example/a" and a.html == "<b>설명</b> &amp; 더"
    assert a.at.tzinfo is not None


def test_request_params_and_headers():
    get = FakeGet({"q1": []})
    _src(get).fetch(24)
    url, params, headers = get.calls[0]
    assert url == "https://openapi.naver.com/v1/search/news.json"
    assert params == {"query": "q1", "display": 20, "sort": "date"}
    assert headers["X-Naver-Client-Id"] == "ID-1" and headers["X-Naver-Client-Secret"] == SECRET


def test_empty_originallink_uses_link():
    [a] = _src(FakeGet({"q1": [_item(original="")]})).fetch(24)
    assert a.url == "https://n.naver.com/a"


def test_bad_date_old_and_missing_fields_skipped():
    items = [_item(pub="어제쯤"), _item(pub=_pub(30), original="https://o/1"), _item(title="", original="https://o/2"),
             _item(original="", link=""), _item(original="https://o/ok")]
    assert [a.url for a in _src(FakeGet({"q1": items})).fetch(24)] == ["https://o/ok"]


def test_same_url_across_queries_deduped():
    get = FakeGet({"q1": [_item()], "q2": [_item()]})
    assert len(_src(get, ("q1", "q2")).fetch(24)) == 1


def test_partial_failure_returns_rest_and_warns_with_query_only(caplog):
    get = FakeGet({"q1": 500, "q2": [_item()]})
    with caplog.at_level(logging.WARNING):
        assert len(_src(get, ("q1", "q2")).fetch(24)) == 1
    assert "q1" in caplog.text and SECRET not in caplog.text


def test_bad_json_counts_as_failure():
    class G(FakeGet):
        def __call__(self, url, params=None, headers=None):
            r = FakeResponse(data=None)
            r.json = lambda: (_ for _ in ()).throw(ValueError("bad json"))
            return r
    with pytest.raises(Exception):
        _src(G({}), ("q1",)).fetch(24)


def test_all_queries_fail_raises_without_secret():
    get = FakeGet({"q1": 500, "q2": RuntimeError(f"boom {SECRET}")})
    with pytest.raises(Exception) as ei:
        _src(get, ("q1", "q2")).fetch(24)
    assert SECRET not in str(ei.value) and "ID-1" not in str(ei.value)


def test_repr_hides_secrets():
    s = repr(_src(FakeGet({}), ("q1", "q2")))
    assert SECRET not in s and "ID-1" not in s and "q1" in s


@pytest.mark.parametrize("env", [{}, {"NAVER_CLIENT_ID": "a"}, {"NAVER_CLIENT_SECRET": "b"},
                                 {"NAVER_CLIENT_ID": "  ", "NAVER_CLIENT_SECRET": "b"},
                                 {"NAVER_CLIENT_ID": "a", "NAVER_CLIENT_SECRET": ""}])
def test_make_naver_source_none_without_keys(env):
    assert make_naver_source(env, NaverConfig(("q",), 20), lambda *a, **k: None) is None


def test_make_naver_source_with_keys():
    s = make_naver_source({"NAVER_CLIENT_ID": " a ", "NAVER_CLIENT_SECRET": "b"}, NaverConfig(("q",), 20), lambda *a, **k: None)
    assert isinstance(s, NaverNewsSource) and s.name == "네이버 뉴스"
