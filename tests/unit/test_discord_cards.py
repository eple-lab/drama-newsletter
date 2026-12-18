"""카드 이미지 발행기 단위 테스트.

하는 일
1. 멀티파트 한 통의 구성(payload_json, 파일 최대 10장, 멘션 차단, 2000자 이하, 프로바이더·모델)을 확인한다.
2. DRY_RUN에서는 보내지 않고, 실패 메시지에 웹훅 주소가 없는지 확인한다.

근거: docs/04-security.md 2.2 · D-0011

이력
2026-12-18  eple  처음 작성 — 카드 발행기 테스트
"""
import json

import pytest
import requests

from newsletter.domain.models import RenderedCard, RunInfo
from newsletter.publishers.base import PublishError
from newsletter.publishers.discord_cards import DiscordCardsPublisher, build_content
from tests.fakes import FakeResponse, briefing, tiny_png

URL = "https://discord.example/api/webhooks/SECRET-ID/SECRET-TOKEN"
INFO = RunInfo(provider="anthropic", model="claude-sonnet-5-5")


class Sink:
    def __init__(self, status=200, exc=None):
        self.calls, self.status, self.exc = [], status, exc

    def post(self, url, data, files, timeout):
        if self.exc:
            raise self.exc
        self.calls.append((url, data, files, timeout))
        return FakeResponse(status_code=self.status)


def images(tmp_path, n):
    out = []
    for i in range(n):
        p = tmp_path / f"{i}.png"
        p.write_bytes(tiny_png())
        out.append(RenderedCard(filename=f"{i + 1:02d}-c.png", path=p))
    return out


def test_multipart_payload(tmp_path):
    sink = Sink()
    sec = RunInfo(provider="anthropic", model="m", security_warnings=7, security_details=[f"[S] 방식 · 문장{i}" for i in range(7)])
    ok = DiscordCardsPublisher(URL, False, sink.post).publish("2026-12-18", [briefing(1), briefing(2)], sec, images(tmp_path, 12))
    url, data, files, timeout = sink.calls[0]
    payload = json.loads(data["payload_json"])
    assert ok is True and url == URL and len(files) == 10 and files[0][0] == "files[0]" and files[0][1][2] == "image/png"
    assert payload["username"] == "eple-lab" and payload["allowed_mentions"] == {"parse": []}
    assert payload["attachments"][3] == {"id": 3, "filename": "04-c.png"} and len(payload["attachments"]) == 10
    c = payload["content"]
    assert "anthropic / m" in c and "1. 헤드라인 1 — <https://example.com/1>" in c and "보안 경고 7건" in c
    assert c.count("\n- [S]") == 5 and "외 2건" in c and len(c) <= 2000


def test_content_truncates_article_lines_from_the_end():
    many = [briefing(i, headline="길" * 150, url="https://example.com/" + "u" * 200) for i in range(12)]
    c = build_content("2026-12-18", many, INFO)
    assert len(c) <= 2000 and "1. " in c and "12. " not in c and "anthropic / claude-sonnet-5-5" in c


def test_empty_day_content():
    assert "새 소식이 없어요" in build_content("2026-12-18", [], INFO)


def test_dry_run_sends_nothing(tmp_path):
    sink, out = Sink(), []
    assert DiscordCardsPublisher(URL, True, sink.post, out.append).publish("d", [briefing(0)], INFO, images(tmp_path, 2)) is False
    assert sink.calls == [] and any("2장" in o for o in out)


@pytest.mark.parametrize("sink", [Sink(status=429), Sink(exc=requests.ConnectionError(URL))])
def test_errors_never_contain_webhook_url(sink, tmp_path):
    with pytest.raises(PublishError) as ei:
        DiscordCardsPublisher(URL, False, sink.post).publish("d", [briefing(0)], INFO, images(tmp_path, 1))
    assert "SECRET" not in str(ei.value)


def test_real_send_without_images_fails():
    with pytest.raises(PublishError):
        DiscordCardsPublisher(URL, False, Sink().post).publish("d", [briefing(0)], INFO, [])
