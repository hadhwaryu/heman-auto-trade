"""CLI entry for posting a dry-run ticket (R1, R3, R7, R8)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import responses

from scanner.app.dry_run_pending_store import load_pending
from scanner.app.dry_run_ticket import DEFAULT_TICKET, main, required_env

TOKEN = "test-telegram-token"
CHAT = "-100555"
HMAC = "test-hmac-secret-for-dry-run"


def test_required_env_lists_missing_names(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in required_env():
        monkeypatch.delenv(name, raising=False)
    assert set(required_env()) == {
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_TEST_CHAT_ID",
        "APPROVAL_HMAC_SECRET",
    }


@responses.activate
def test_main_fails_closed_without_secrets(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_TEST_CHAT_ID", "APPROVAL_HMAC_SECRET"):
        monkeypatch.delenv(name, raising=False)
    assert main() == 1
    err = capsys.readouterr().err
    assert "TELEGRAM_BOT_TOKEN" in err
    assert not responses.calls


@responses.activate
def test_main_posts_ticket_and_persists_pending(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    state_root = tmp_path / "state"
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_TEST_CHAT_ID", CHAT)
    monkeypatch.setenv("APPROVAL_HMAC_SECRET", HMAC)
    monkeypatch.setenv("DRY_RUN_STATE_ROOT", str(state_root))
    monkeypatch.delenv("ALPACA_API_KEY_ID", raising=False)
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"ok": True, "result": {"message_id": 1}},
    )
    assert main() == 0
    body = json.loads(responses.calls[0].request.body or b"")
    assert body["chat_id"] == CHAT
    assert body["parse_mode"] == "HTML"
    assert DEFAULT_TICKET.ticker in body["text"]
    assert HMAC not in body["text"]
    assert TOKEN not in body["text"]
    markup = body["reply_markup"]
    labels = [b["text"] for row in markup["inline_keyboard"] for b in row]
    assert labels == ["✅ Approve", "⏭ Skip", "📈 Chart"]
    pending = load_pending(state_root, DEFAULT_TICKET.approval_id)
    assert pending is not None
    assert pending.kind == "dry_run"
    assert pending.state == "PENDING"
    assert "alpaca" not in capsys.readouterr().out.lower()
    assert not any("alpaca" in (c.request.url or "") for c in responses.calls)
