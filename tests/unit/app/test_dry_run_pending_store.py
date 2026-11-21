"""Dry-run pending approval store on a local state root (R3)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scanner.app.dry_run_pending_store import (
    DryRunPending,
    load_pending,
    save_pending,
)
from scanner.app.dry_run_ticket_message import DryRunTicket

APPROVAL_ID = "dry-qbrk-1"


def _ticket() -> DryRunTicket:
    return DryRunTicket(
        approval_id=APPROVAL_ID,
        ticker="QBRK",
        strategy="BRK",
        buy="52.50",
        stop="47.50",
        target="55.00",
        shares=100,
    )


def test_post_persists_pending_dry_run_approval(tmp_path: Path) -> None:
    root = tmp_path / "state"
    path = save_pending(root, _ticket())
    assert path == root / "dry_run" / "pending" / f"{APPROVAL_ID}.json"
    assert path.is_file()
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1
    assert raw["kind"] == "dry_run"
    assert raw["state"] == "PENDING"
    assert raw["approval_id"] == APPROVAL_ID
    assert raw["ticker"] == "QBRK"
    assert "APPROVAL_HMAC_SECRET" not in path.read_text(encoding="utf-8")

    loaded = load_pending(root, APPROVAL_ID)
    assert isinstance(loaded, DryRunPending)
    assert loaded.approval_id == APPROVAL_ID
    assert loaded.kind == "dry_run"
    assert loaded.state == "PENDING"
    assert loaded.ticker == "QBRK"


def test_load_missing_pending_returns_none(tmp_path: Path) -> None:
    assert load_pending(tmp_path / "state", "missing") is None


def test_save_rejects_path_traversal(tmp_path: Path) -> None:
    ticket = DryRunTicket(
        approval_id="../escape",
        ticker="QBRK",
        strategy="BRK",
        buy="1",
        stop="1",
        target="1",
        shares=1,
    )
    with pytest.raises(ValueError, match="approval id"):
        save_pending(tmp_path / "state", ticket)
