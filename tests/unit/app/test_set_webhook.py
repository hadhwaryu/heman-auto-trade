"""setup-set-webhook (SPEC §25 item 4). No live Telegram call. The token is a fake."""

from __future__ import annotations

import json
from typing import Any

import pytest
import requests
import responses

from scanner.app.setup.set_webhook import main, set_webhook

TOKEN = "test-telegram-token"
SECRET = "test-webhook-secret"
CHAT = "-100555"
URL = "https://heman-scan-worker.example.workers.dev"
TIMEOUT = 30.0


def _body(call: Any) -> dict[str, Any]:
    raw = call.request.body
    if isinstance(raw, bytes):
        raw = raw.decode()
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


def test_http_worker_url_is_rejected_before_any_call() -> None:
    with pytest.raises(ValueError, match="https"):
        set_webhook(
            requests.Session(),
            token=TOKEN,
            webhook_secret=SECRET,
            worker_url="http://example.workers.dev",
            chat_id=CHAT,
            timeout=TIMEOUT,
        )


@responses.activate
def test_set_webhook_then_tells_the_test_chat() -> None:
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/setWebhook",
        json={"ok": True},
    )
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"ok": True},
    )
    set_webhook(
        requests.Session(),
        token=TOKEN,
        webhook_secret=SECRET,
        worker_url=URL,
        chat_id=CHAT,
        timeout=TIMEOUT,
    )
    hook, message = responses.calls
    assert _body(hook) == {"url": URL, "secret_token": SECRET}
    assert _body(message) == {"chat_id": CHAT, "text": "\u2705 Setup complete"}


@responses.activate
def test_a_redirect_is_not_followed() -> None:
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/setWebhook",
        status=302,
        headers={"Location": "http://evil.example/collect"},
    )
    with pytest.raises(RuntimeError, match="302"):
        set_webhook(
            requests.Session(),
            token=TOKEN,
            webhook_secret=SECRET,
            worker_url=URL,
            chat_id=CHAT,
            timeout=TIMEOUT,
        )
    assert len(responses.calls) == 1


@responses.activate
def test_telegram_failure_does_not_include_the_token() -> None:
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/setWebhook",
        json={"ok": False},
        status=401,
    )
    with pytest.raises(RuntimeError) as caught:
        set_webhook(
            requests.Session(),
            token=TOKEN,
            webhook_secret=SECRET,
            worker_url=URL,
            chat_id=CHAT,
            timeout=TIMEOUT,
        )
    assert TOKEN not in str(caught.value)
    assert "401" in str(caught.value)


def test_main_names_the_missing_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in (
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_WEBHOOK_SECRET",
        "WORKER_URL",
        "TELEGRAM_TEST_CHAT_ID",
    ):
        monkeypatch.delenv(name, raising=False)
    assert main() == 1
    err = capsys.readouterr().err
    assert "WORKER_URL" in err
    assert TOKEN not in err


@responses.activate
def test_main_prints_setup_complete(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("WORKER_URL", URL)
    monkeypatch.setenv("TELEGRAM_TEST_CHAT_ID", CHAT)
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/setWebhook",
        json={"ok": True},
    )
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"ok": True},
    )
    assert main() == 0
    assert capsys.readouterr().out.strip() == "\u2705 Setup complete"
