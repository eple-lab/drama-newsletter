"""카드 HTML을 Chrome(headless)으로 1080x1350 PNG로 그린다.

하는 일
1. CardRenderer Protocol(render(html, out_png))과 Chrome 실행 파일 찾기(CHROME_PATH → 기본 위치 → PATH)를 정의한다.
2. ChromeRenderer: HTML을 임시 폴더에 쓰고 chrome --headless 스크린샷 명령을 subprocess로 실행한다(제한 시간 60초).
3. 결과 PNG의 머리글을 읽어 1080x1350인지 확인한다(Pillow 없음). 실패는 한국어 RenderError(경로·사용자 이름 없음).
이 파일 밖에서는 subprocess를 쓰지 않는다.

근거: docs/02-enterprise-architecture.md 2.3 · D-0011

이력
2026-12-18  eple  처음 작성 — Chrome 렌더러
2026-12-21  eple  공개 함수 설명에 올리는 오류 표기
"""
from __future__ import annotations

import shutil
import struct
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

from newsletter.config.settings import ConfigError

CARD_W, CARD_H, SCALE = 300, 375, 3.6
PNG_W, PNG_H = 1080, 1350
TIMEOUT_SECONDS = 60
_WIN_DEFAULTS = (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                 r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe")
_CANDIDATES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser")


class RenderError(Exception):
    """카드를 그리지 못했을 때. 메시지에 경로를 넣지 않는다."""


class CardRenderer(Protocol):
    def render(self, html: str, out_png: Path) -> None:
        """HTML 한 장을 PNG로 그린다. 올리는 오류: RenderError(실행 실패, 시간 초과, 크기가 1080×1350이 아님)."""
        ...


def find_chrome(env: Mapping[str, str], which: Callable[[str], str | None] = shutil.which,
                exists: Callable[[str], bool] = lambda p: Path(p).is_file()) -> str | None:
    """Chrome 실행 파일 경로. CHROME_PATH → Windows 기본 위치 → PATH 후보 순서. 없으면 None."""
    override = (env.get("CHROME_PATH") or "").strip()
    if override:
        return override if exists(override) else None
    if sys.platform == "win32":
        for p in _WIN_DEFAULTS:
            if exists(p):
                return p
    for name in _CANDIDATES:
        found = which(name)
        if found:
            return found
    return None


def require_chrome(env: Mapping[str, str], **kw: Any) -> str:
    """시작할 때 Chrome이 있는지 확인한다. 없으면 한국어 ConfigError."""
    path = find_chrome(env, **kw)
    if path is None:
        raise ConfigError("카드뉴스를 그리려면 Chrome이 필요합니다. 환경변수 CHROME_PATH에 chrome 실행 파일 경로를 적어 주세요 "
                          "(또는 PUBLISH_STYLE=embed와 SAVE_RESULTS=0으로 카드 없이 실행)")
    return path


def png_size(path: Path) -> tuple[int, int]:
    """PNG 머리글(IHDR)에서 (가로, 세로)를 읽는다. PNG가 아니면 RenderError."""
    with open(path, "rb") as f:
        head = f.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise RenderError("Chrome이 만든 파일이 PNG가 아닙니다")
    return struct.unpack(">II", head[16:24])


class ChromeRenderer:
    def __init__(self, chrome_path: str, run: Callable[..., Any] = subprocess.run) -> None:
        self._chrome = chrome_path
        self._run = run

    def _args(self, out_png: Path, page: Path, profile: Path) -> list[str]:
        args = [self._chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                f"--force-device-scale-factor={SCALE}", f"--window-size={CARD_W},{CARD_H}",
                "--virtual-time-budget=5000",
                f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check"]
        if sys.platform != "win32":
            args.append("--no-sandbox")     # 리눅스 러너에서 샌드박스 권한이 없을 수 있다. 우리가 만든 정적 HTML만 연다
        args += [f"--screenshot={out_png}", page.as_uri()]
        return args

    def render(self, html: str, out_png: Path) -> None:
        """Chrome 헤드리스로 그린다. 올리는 오류: RenderError(실행 실패, 시간 초과, 크기가 1080×1350이 아님)."""
        out_png = Path(out_png).resolve()
        with tempfile.TemporaryDirectory(prefix="card-") as tmp:
            page = Path(tmp) / "card.html"
            page.write_text(html, encoding="utf-8")
            try:
                proc = self._run(self._args(out_png, page, Path(tmp) / "profile"),
                                 capture_output=True, timeout=TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                raise RenderError(f"카드 그리기가 {TIMEOUT_SECONDS}초 안에 끝나지 않았습니다") from None
            except OSError as e:
                raise RenderError(f"Chrome을 실행하지 못했습니다 ({type(e).__name__})") from None
        if proc.returncode != 0:
            raise RenderError(f"Chrome이 오류로 끝났습니다 (종료 코드 {proc.returncode})")
        if not out_png.is_file():
            raise RenderError("Chrome이 카드 이미지를 만들지 않았습니다")
        size = png_size(out_png)
        if size != (PNG_W, PNG_H):
            raise RenderError(f"카드 이미지 크기가 {size[0]}x{size[1]}입니다 ({PNG_W}x{PNG_H}이어야 함)")
