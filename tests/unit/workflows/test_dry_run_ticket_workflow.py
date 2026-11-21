"""Lint dry-run-ticket.yml and fail-closed CLI (R8)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from scanner.app import dry_run_ticket as mod

ROOT = Path(__file__).resolve().parents[3]
WF = ROOT / ".github" / "workflows" / "dry-run-ticket.yml"


def test_workflow_requires_secrets_and_is_manual_dispatch() -> None:
    assert WF.is_file()
    text = WF.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    # PyYAML may parse the bare key `on` as boolean True.
    on = data["on"] if "on" in data else data.get(True)
    if isinstance(on, str):
        triggers = {on}
    elif isinstance(on, dict):
        triggers = set(on)
    else:
        triggers = set(on)
    assert "workflow_dispatch" in triggers
    for name in (
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_TEST_CHAT_ID",
        "APPROVAL_HMAC_SECRET",
        "DRY_RUN_STATE_ROOT",
    ):
        assert name in text
    assert "ALPACA_API_KEY_ID" not in text
    assert "ALPACA_API_SECRET_KEY" not in text
    assert "python -m scanner.app.dry_run_ticket" in text
    assert "state-writer" in text


def test_main_fails_closed_when_secrets_missing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in (
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_TEST_CHAT_ID",
        "APPROVAL_HMAC_SECRET",
        "DRY_RUN_STATE_ROOT",
    ):
        monkeypatch.delenv(name, raising=False)
    assert mod.main() == 1
    err = capsys.readouterr().err
    assert "TELEGRAM_BOT_TOKEN" in err
    assert "APPROVAL_HMAC_SECRET" in err
