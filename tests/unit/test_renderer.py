"""Chrome 렌더러 단위 테스트(실제 Chrome 없이 가짜 subprocess).

하는 일
1. Chrome 찾기(CHROME_PATH, PATH 후보)와, 없을 때 CHROME_PATH를 알려 주는 시작 오류를 확인한다.
2. 실행 인자(헤드리스, 배율 3.6, 창 300x375), PNG 크기 검사(1080x1350), 시간 초과·종료 코드 오류가 한국어로 나오는지 확인한다.

근거: docs/02-enterprise-architecture.md 2.3 · D-0011

이력
2026-12-18  eple  처음 작성 — 렌더러 테스트
"""
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from newsletter.cards.renderer import ChromeRenderer, RenderError, find_chrome, png_size, require_chrome
from newsletter.config.settings import ConfigError
from tests.fakes import tiny_png


def test_chrome_path_env_wins_and_must_exist():
    assert find_chrome({"CHROME_PATH": "/x/chrome"}, which=lambda n: None, exists=lambda p: True) == "/x/chrome"
    assert find_chrome({"CHROME_PATH": "/x/chrome"}, which=lambda n: "/usr/bin/chromium", exists=lambda p: False) is None


def test_finds_on_path_candidates():
    found = find_chrome({}, which=lambda n: "/usr/bin/chromium" if n == "chromium" else None, exists=lambda p: False)
    assert found == "/usr/bin/chromium"


def test_missing_chrome_is_startup_error_naming_chrome_path():
    with pytest.raises(ConfigError) as ei:
        require_chrome({}, which=lambda n: None, exists=lambda p: False)
    assert "CHROME_PATH" in str(ei.value)


def test_png_size_reads_header(tmp_path):
    p = tmp_path / "a.png"
    p.write_bytes(tiny_png(1080, 1350))
    assert png_size(p) == (1080, 1350)
    p.write_bytes(b"not a png at all, just text")
    with pytest.raises(RenderError):
        png_size(p)


def _runner(width=1080, height=1350, code=0, seen=None, write=True):
    def run(args, **kw):
        if seen is not None:
            seen.append((args, kw))
        out = next(a for a in args if a.startswith("--screenshot=")).split("=", 1)[1]
        if write:
            Path(out).write_bytes(tiny_png(width, height))
        return SimpleNamespace(returncode=code)
    return run


def test_renders_with_expected_flags(tmp_path):
    seen = []
    out = tmp_path / "o.png"
    ChromeRenderer("chrome", _runner(seen=seen)).render("<p>x</p>", out)
    args, kw = seen[0]
    assert "--headless=new" in args and "--force-device-scale-factor=3.6" in args and "--window-size=300,375" in args
    assert any(a.startswith("--user-data-dir=") for a in args) and args[-1].startswith("file:///")
    assert kw["timeout"] == 60 and kw["capture_output"] is True and out.is_file()


@pytest.mark.parametrize("kwargs,word", [({"width": 800}, "800x1350"), ({"code": 1}, "종료 코드"), ({"write": False}, "만들지 않았")])
def test_bad_results_raise_korean_error(tmp_path, kwargs, word):
    with pytest.raises(RenderError) as ei:
        ChromeRenderer("chrome", _runner(**kwargs)).render("<p/>", tmp_path / "o.png")
    assert word in str(ei.value) and str(tmp_path) not in str(ei.value)


def test_timeout_and_missing_binary(tmp_path):
    def slow(args, **kw):
        raise subprocess.TimeoutExpired(args, 60)

    def gone(args, **kw):
        raise FileNotFoundError("C:/Users/someone/chrome.exe")

    with pytest.raises(RenderError, match="60초"):
        ChromeRenderer("chrome", slow).render("<p/>", tmp_path / "o.png")
    with pytest.raises(RenderError) as ei:
        ChromeRenderer("chrome", gone).render("<p/>", tmp_path / "o.png")
    assert "someone" not in str(ei.value)
