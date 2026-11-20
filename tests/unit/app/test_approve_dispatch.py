"""approve.yml answers Telegram and does not call the broker while no ticket is stored."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import requests
import responses

from scanner.app.approve_dispatch import approval_id_from_event, main, notify_rejected

TOKEN = "test-telegram-token"
CHAT = "-100555"


def test_missing_approval_id_is_rejected() -> None:
    with pytest.raises(ValueError, match="approval id"):
        approval_id_from_event({"client_payload": {"action": "approve"}})


@responses.activate
def test_reject_notice_does_not_include_the_token() -> None:
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"ok": True},
    )
    notify_rejected(requests.Session(), token=TOKEN, chat_id=CHAT, timeout=30.0)
    body = json.loads(responses.calls[0].request.body or b"")
    assert body["chat_id"] == CHAT
    assert body["text"] == "\u274c REJECTED: no pending approval"
    assert "api.alpaca.markets" not in body["text"]


def test_main_names_missing_values(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GITHUB_EVENT_PATH"):
        monkeypatch.delenv(name, raising=False)
    assert main() == 1
    assert "GITHUB_EVENT_PATH" in capsys.readouterr().err


@responses.activate
def test_main_rejects_a_dispatch(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    event = tmp_path / "event.json"
    event.write_text(
        json.dumps({"client_payload": {"approval_id": "ap-1", "action": "approve"}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"ok": True},
    )
    assert main() == 0
    assert capsys.readouterr().out.strip() == "\u274c REJECTED: no pending approval"
