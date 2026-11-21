"""scanner.app.telegram_send: thin sendMessage helper for job notices."""

from __future__ import annotations

import pytest
import requests
import responses

from scanner.app.telegram_send import send_message


@responses.activate
def test_send_message_posts_json() -> None:
    responses.add(
        responses.POST,
        "https://api.telegram.org/botTOKEN/sendMessage",
        json={"ok": True, "result": {}},
        status=200,
    )
    send_message(
        requests.Session(),
        token="TOKEN",
        chat_id="42",
        text="hello",
        timeout=5.0,
    )
    assert len(responses.calls) == 1
    body = responses.calls[0].request.body
    assert body is not None
    assert b"hello" in body
    assert b"42" in body


@responses.activate
def test_send_message_fails_closed_on_http_error() -> None:
    responses.add(
        responses.POST,
        "https://api.telegram.org/botTOKEN/sendMessage",
        json={"ok": False},
        status=500,
    )
    with pytest.raises(RuntimeError, match="HTTP 500"):
        send_message(
            requests.Session(),
            token="TOKEN",
            chat_id="42",
            text="x",
            timeout=5.0,
        )


@responses.activate
def test_send_message_fails_closed_on_ok_false() -> None:
    responses.add(
        responses.POST,
        "https://api.telegram.org/botTOKEN/sendMessage",
        json={"ok": False},
        status=200,
    )
    with pytest.raises(RuntimeError, match="ok=false"):
        send_message(
            requests.Session(),
            token="TOKEN",
            chat_id="42",
            text="x",
            timeout=5.0,
        )
