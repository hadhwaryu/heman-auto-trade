"""SPEC §16 dry-run posts the nightly message to the test chat and nowhere else.

Expected import:
    scanner.app.nightly_post.post_nightly
    scanner.core.reporting.render.RenderedMessage

``post_nightly(messages, *, dry_run, is_session, session) -> int``

Reads ``TELEGRAM_BOT_TOKEN``. ``dry_run=True`` sends to ``TELEGRAM_TEST_CHAT_ID``.
``dry_run=False`` sends to ``TELEGRAM_CHAT_ID``. A holiday (``is_session=False``)
returns 0 and performs no HTTP. A missing token or the selected chat id returns
1 and performs no HTTP. Timeout is ``data.http_timeout_seconds`` from config.
The call is POST ``https://api.telegram.org/bot{token}/sendMessage`` with
``allow_redirects=False``. A non-ok response returns 1. The token is not
written to stdout or stderr. No request URL contains ``alpaca``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
import requests
import responses

from scanner.app.config import load_config
from scanner.app.nightly_post import post_nightly
from scanner.core.reporting.render import RenderedMessage

TOKEN = "test-telegram-token"
TEST_CHAT = "-100555"
MAIN_CHAT = "-100777"
URL = f"https://api.telegram.org/bot{TOKEN}/sendMessage"


def _msg(text: str, markup: dict | None = None) -> RenderedMessage:
    return RenderedMessage(text=text, parse_mode="HTML", reply_markup=markup, title=None)


def _env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    token: str = TOKEN,
    test: str = TEST_CHAT,
    main: str = MAIN_CHAT,
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("TELEGRAM_TEST_CHAT_ID", test)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", main)


def _body(call: object) -> dict[str, object]:
    raw = call.request.body  # type: ignore[attr-defined]
    if isinstance(raw, bytes):
        raw = raw.decode()
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def test_dry_run_posts_to_the_test_chat(
    monkeypatch: pytest.MonkeyPatch, rsps: responses.RequestsMock
) -> None:
    _env(monkeypatch)
    rsps.add(responses.POST, URL, json={"ok": True, "result": {"message_id": 7}})
    markup = {"inline_keyboard": [[{"text": "✅ Approve", "callback_data": "approve:a:abcd"}]]}
    code = post_nightly(
        (_msg("<b>nightly</b>", markup),),
        dry_run=True,
        is_session=True,
        session=requests.Session(),
    )
    assert code == 0
    call = rsps.calls[0]
    body = _body(call)
    timeout = float(load_config()["data"]["http_timeout_seconds"])
    assert body["chat_id"] == TEST_CHAT
    assert body["chat_id"] != MAIN_CHAT
    assert body["parse_mode"] == "HTML"
    assert body["text"] == "<b>nightly</b>"
    assert body["reply_markup"] == markup
    assert call.request.req_kwargs["timeout"] == timeout
    assert call.request.req_kwargs["allow_redirects"] is False
    assert TOKEN not in body["text"]
    assert all("alpaca" not in (item.request.url or "") for item in rsps.calls)


def test_live_mode_posts_to_the_main_chat(
    monkeypatch: pytest.MonkeyPatch, rsps: responses.RequestsMock
) -> None:
    _env(monkeypatch)
    rsps.add(responses.POST, URL, json={"ok": True, "result": {"message_id": 8}})
    assert (
        post_nightly(
            (_msg("live"),),
            dry_run=False,
            is_session=True,
            session=requests.Session(),
        )
        == 0
    )
    assert _body(rsps.calls[0])["chat_id"] == MAIN_CHAT


def test_two_messages_post_in_order_to_the_test_chat(
    monkeypatch: pytest.MonkeyPatch, rsps: responses.RequestsMock
) -> None:
    _env(monkeypatch)
    rsps.add(responses.POST, URL, json={"ok": True, "result": {"message_id": 1}})
    rsps.add(responses.POST, URL, json={"ok": True, "result": {"message_id": 2}})
    code = post_nightly(
        (_msg("head"), _msg("More\nrest")),
        dry_run=True,
        is_session=True,
        session=requests.Session(),
    )
    assert code == 0
    assert len(rsps.calls) == 2
    assert _body(rsps.calls[0])["text"] == "head"
    assert _body(rsps.calls[1])["text"] == "More\nrest"
    assert _body(rsps.calls[1])["chat_id"] == TEST_CHAT


def test_holiday_posts_nothing(
    monkeypatch: pytest.MonkeyPatch, rsps: responses.RequestsMock
) -> None:
    _env(monkeypatch)
    code = post_nightly(
        (_msg("nightly"),),
        dry_run=True,
        is_session=False,
        session=requests.Session(),
    )
    assert code == 0
    assert rsps.calls == []


def test_dry_run_missing_test_chat_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    rsps: responses.RequestsMock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _env(monkeypatch, test="")
    code = post_nightly(
        (_msg("nightly"),),
        dry_run=True,
        is_session=True,
        session=requests.Session(),
    )
    assert code == 1
    assert rsps.calls == []
    captured = capsys.readouterr()
    assert TOKEN not in captured.out
    assert TOKEN not in captured.err


def test_missing_token_fails_closed(
    monkeypatch: pytest.MonkeyPatch, rsps: responses.RequestsMock
) -> None:
    _env(monkeypatch, token="")
    code = post_nightly(
        (_msg("nightly"),),
        dry_run=True,
        is_session=True,
        session=requests.Session(),
    )
    assert code == 1
    assert rsps.calls == []


def test_telegram_error_returns_1_and_hides_the_token(
    monkeypatch: pytest.MonkeyPatch,
    rsps: responses.RequestsMock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _env(monkeypatch)
    rsps.add(
        responses.POST,
        URL,
        json={"ok": False, "description": "Bad Request"},
        status=400,
    )
    code = post_nightly(
        (_msg("nightly"),),
        dry_run=True,
        is_session=True,
        session=requests.Session(),
    )
    assert code == 1
    captured = capsys.readouterr()
    assert TOKEN not in captured.out
    assert TOKEN not in captured.err
