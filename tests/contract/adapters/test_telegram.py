"""Contract: Telegram sendMessage (SPEC §16, §20.2, §21, §22).

Expected import:
    scanner.adapters.telegram.TelegramMessenger

``TelegramMessenger(session, token, *, policy, sleep, rng, timeout)``
POSTs ``https://api.telegram.org/bot{token}/sendMessage`` through
``scanner.adapters.http.request_with_retry``. The token is in the URL because
that is the Bot API. It must not appear in the JSON body or in an exception
string. Every call passes ``timeout`` and ``allow_redirects=False``.
``send(chat_id, text, *, parse_mode, reply_markup=None) -> int`` returns
``result.message_id``. A missing reply markup omits the key. HTTP 400 and a
200 body with ``ok: false`` raise HttpError and are not retried. 429 and 5xx
follow the retry policy, then fail closed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
import requests
import responses

from scanner.adapters.http import HttpError, RetryPolicy
from scanner.adapters.telegram import TelegramMessenger
from tests.fakes.retry import CapRng, SleepRecorder

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "contract" / "telegram"
TOKEN = "test-telegram-token"
URL = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
POLICY = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=60.0)
TIMEOUT = 30.0


def _body(name: str) -> dict[str, object]:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


def _bot(sleep: SleepRecorder, timeout: float = TIMEOUT) -> TelegramMessenger:
    return TelegramMessenger(
        requests.Session(),
        TOKEN,
        policy=POLICY,
        sleep=sleep,
        rng=CapRng(),
        timeout=timeout,
    )


def _json(call: object) -> dict[str, object]:
    raw = call.request.body  # type: ignore[attr-defined]
    if isinstance(raw, bytes):
        raw = raw.decode()
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    # Keep the mock active through asserts (same fixture pattern as Alpaca contracts).
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def test_send_posts_html_and_returns_the_message_id(rsps: responses.RequestsMock) -> None:
    sleep = SleepRecorder()
    rsps.add(responses.POST, URL, json=_body("send_ok.json"))
    message_id = _bot(sleep).send("-100555", "<b>nightly</b>", parse_mode="HTML")
    assert message_id == 42
    call = rsps.calls[0]
    assert call.request.method == "POST"
    assert call.request.req_kwargs["timeout"] == TIMEOUT
    assert call.request.req_kwargs["allow_redirects"] is False
    body = _json(call)
    assert body["chat_id"] == "-100555"
    assert body["text"] == "<b>nightly</b>"
    assert body["parse_mode"] == "HTML"
    assert "reply_markup" not in body
    assert TOKEN not in json.dumps(body)
    assert sleep.delays == []


def test_reply_markup_is_sent_when_given(rsps: responses.RequestsMock) -> None:
    markup = {"inline_keyboard": [[{"text": "OK", "callback_data": "x"}]]}
    rsps.add(responses.POST, URL, json=_body("send_ok.json"))
    TelegramMessenger(
        requests.Session(),
        TOKEN,
        policy=POLICY,
        sleep=SleepRecorder(),
        rng=CapRng(),
        timeout=TIMEOUT,
    ).send("1", "hi", parse_mode="HTML", reply_markup=markup)
    assert _json(rsps.calls[0])["reply_markup"] == markup


def test_bad_request_is_not_retried_and_hides_the_token(rsps: responses.RequestsMock) -> None:
    sleep = SleepRecorder()
    rsps.add(responses.POST, URL, json=_body("send_bad_request.json"), status=400)
    with pytest.raises(HttpError) as caught:
        _bot(sleep).send("1", "hi", parse_mode="HTML")
    assert len(rsps.calls) == 1
    assert "HTTP 400" in str(caught.value)
    assert TOKEN not in str(caught.value)
    assert sleep.delays == []


def test_ok_false_on_http_200_is_not_retried(rsps: responses.RequestsMock) -> None:
    rsps.add(responses.POST, URL, json=_body("send_bad_request.json"), status=200)
    with pytest.raises(HttpError) as caught:
        _bot(SleepRecorder()).send("1", "hi", parse_mode="HTML")
    assert len(rsps.calls) == 1
    assert TOKEN not in str(caught.value)


def test_429_retries_once_using_retry_after(rsps: responses.RequestsMock) -> None:
    sleep = SleepRecorder()
    rsps.add(
        responses.POST,
        URL,
        json=_body("send_429.json"),
        status=429,
        headers={"Retry-After": "2"},
    )
    rsps.add(responses.POST, URL, json=_body("send_ok.json"))
    assert _bot(sleep).send("1", "hi", parse_mode="HTML") == 42
    assert len(rsps.calls) == 2
    assert sleep.delays == [2.0]


def test_500_stops_at_the_retry_ceiling(rsps: responses.RequestsMock) -> None:
    rsps.add(responses.POST, URL, json=_body("send_500.json"), status=500)
    with pytest.raises(HttpError) as caught:
        _bot(SleepRecorder()).send("1", "hi", parse_mode="HTML")
    assert len(rsps.calls) == POLICY.max_attempts
    assert TOKEN not in str(caught.value)


def test_connection_errors_stop_at_the_retry_ceiling(rsps: responses.RequestsMock) -> None:
    rsps.add(responses.POST, URL, body=requests.ConnectionError("reset"))
    with pytest.raises(HttpError) as caught:
        _bot(SleepRecorder()).send("1", "hi", parse_mode="HTML")
    assert len(rsps.calls) == POLICY.max_attempts
    assert "no response" in str(caught.value)
    assert TOKEN not in str(caught.value)
