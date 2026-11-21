"""Filesystem store for dry-run pending approvals (app layer, not core)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scanner.app.dry_run_ticket_message import DryRunTicket

_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
SCHEMA_VERSION = 1


@dataclass(frozen=True)
class DryRunPending:
    approval_id: str
    kind: str
    state: str
    ticker: str
    strategy: str
    buy: str
    stop: str
    target: str
    shares: int


def _validate_id(approval_id: str) -> str:
    if not _SAFE_ID.fullmatch(approval_id):
        raise ValueError("approval id must be a safe filename token")
    return approval_id


def pending_path(state_root: Path, approval_id: str) -> Path:
    return state_root / "dry_run" / "pending" / f"{_validate_id(approval_id)}.json"


def save_pending(state_root: Path, ticket: DryRunTicket) -> Path:
    path = pending_path(state_root, ticket.approval_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": "dry_run",
        "state": "PENDING",
        "approval_id": ticket.approval_id,
        "ticker": ticket.ticker,
        "strategy": ticket.strategy,
        "buy": ticket.buy,
        "stop": ticket.stop,
        "target": ticket.target,
        "shares": ticket.shares,
    }
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def load_pending(state_root: Path, approval_id: str) -> DryRunPending | None:
    try:
        path = pending_path(state_root, approval_id)
    except ValueError:
        return None
    if not path.is_file():
        return None
    raw = json.loads(path.read_text(encoding="utf-8"))
    return DryRunPending(
        approval_id=str(raw["approval_id"]),
        kind=str(raw["kind"]),
        state=str(raw["state"]),
        ticker=str(raw["ticker"]),
        strategy=str(raw["strategy"]),
        buy=str(raw["buy"]),
        stop=str(raw["stop"]),
        target=str(raw["target"]),
        shares=int(raw["shares"]),
    )


def update_pending_state(state_root: Path, approval_id: str, state: str) -> DryRunPending:
    pending = load_pending(state_root, approval_id)
    if pending is None:
        raise FileNotFoundError(f"no dry-run pending for {approval_id}")
    path = pending_path(state_root, approval_id)
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["state"] = state
    path.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    return DryRunPending(
        approval_id=pending.approval_id,
        kind=pending.kind,
        state=state,
        ticker=pending.ticker,
        strategy=pending.strategy,
        buy=pending.buy,
        stop=pending.stop,
        target=pending.target,
        shares=pending.shares,
    )
