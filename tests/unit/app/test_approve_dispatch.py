"""approve.yml answers Telegram and does not call the broker while no ticket is stored."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import requests
import responses

from scanner.app.approve_dispatch import (
    DRY_RUN_APPROVED,
    DRY_RUN_SKIPPED,
    approval_id_from_event,
    main,
    notify_rejected,
)
from scanner.app.dry_run_pending_store import load_pending, save_pending
from scanner.app.dry_run_ticket_message import DryRunTicket

TOKEN = "test-telegram-token"
CHAT = "-100555"
APPROVAL_ID = "dry-qbrk-1"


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


def _seed_pending(root: Path) -> None:
    save_pending(
        root,
        DryRunTicket(
            approval_id=APPROVAL_ID,
            ticker="QBRK",
            strategy="BRK",
            buy="52.50",
            stop="47.50",
            target="55.00",
            shares=100,
        ),
    )


@responses.activate
def test_dry_run_approve_notifies_and_skips_broker(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    state_root = tmp_path / "state"
    _seed_pending(state_root)
    event = tmp_path / "event.json"
    event.write_text(
        json.dumps(
            {
                "client_payload": {
                    "approval_id": APPROVAL_ID,
                    "action": "approve",
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("DRY_RUN_STATE_ROOT", str(state_root))
    monkeypatch.delenv("ALPACA_API_KEY_ID", raising=False)
    monkeypatch.delenv("ALPACA_API_SECRET_KEY", raising=False)
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"ok": True},
    )
    assert main() == 0
    assert capsys.readouterr().out.strip() == DRY_RUN_APPROVED
    body = json.loads(responses.calls[0].request.body or b"")
    assert body["text"] == DRY_RUN_APPROVED
    assert "alpaca" not in body["text"].lower()
    assert load_pending(state_root, APPROVAL_ID) is not None
    assert load_pending(state_root, APPROVAL_ID).state == "APPROVED"  # type: ignore[union-attr]
    assert not any("alpaca" in (c.request.url or "") for c in responses.calls)


@responses.activate
def test_dry_run_skip_notifies_and_skips_broker(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    state_root = tmp_path / "state"
    _seed_pending(state_root)
    event = tmp_path / "event.json"
    event.write_text(
        json.dumps(
            {"client_payload": {"approval_id": APPROVAL_ID, "action": "skip"}}
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("DRY_RUN_STATE_ROOT", str(state_root))
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"ok": True},
    )
    assert main() == 0
    assert capsys.readouterr().out.strip() == DRY_RUN_SKIPPED
    assert load_pending(state_root, APPROVAL_ID).state == "SKIPPED"  # type: ignore[union-attr]
    assert not any("alpaca" in (c.request.url or "") for c in responses.calls)


@responses.activate
def test_reply_uses_tapped_chat_id_from_payload(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Worker sends chat_id so test-chat taps get the reply in the same chat."""
    state_root = tmp_path / "state"
    _seed_pending(state_root)
    tapped = "-100777"
    event = tmp_path / "event.json"
    event.write_text(
        json.dumps(
            {
                "client_payload": {
                    "approval_id": APPROVAL_ID,
                    "action": "approve",
                    "chat_id": tapped,
                }
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", CHAT)
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event))
    monkeypatch.setenv("DRY_RUN_STATE_ROOT", str(state_root))
    responses.add(
        responses.POST,
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        json={"ok": True},
    )
    assert main() == 0
    body = json.loads(responses.calls[0].request.body or b"")
    assert body["chat_id"] == tapped
    assert body["text"] == DRY_RUN_APPROVED
