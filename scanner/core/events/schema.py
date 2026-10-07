"""Event schema for the append-only event log (SPEC §15).

T0 stub: types, fields, JSON serialization and the log path. Writing, redaction and
`/log` arrive in T9.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

SCHEMA_VERSION: int = 1


class Actor(StrEnum):
    SYSTEM = "SYSTEM"
    TRADER = "TRADER"
    BROKER = "BROKER"
    WORKER = "WORKER"


class EventType(StrEnum):
    SIGNAL = "SIGNAL"
    TICKET = "TICKET"
    WATCH = "WATCH"
    APPROVAL_CREATED = "APPROVAL_CREATED"
    APPROVED = "APPROVED"
    SKIPPED = "SKIPPED"
    EXPIRED = "EXPIRED"
    RENEWED = "RENEWED"
    RECHECK = "RECHECK"
    SUBMIT = "SUBMIT"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    FILLED = "FILLED"
    PARTIAL_FILL = "PARTIAL_FILL"
    REPLACED = "REPLACED"
    CANCELLED = "CANCELLED"
    PROTECTION_SPLIT = "PROTECTION_SPLIT"
    PROTECTION_RESTORED = "PROTECTION_RESTORED"
    UNPROTECTED = "UNPROTECTED"
    ACTION_CREATED = "ACTION_CREATED"
    CLOSED = "CLOSED"
    RECONCILE_OK = "RECONCILE_OK"
    RECONCILE_MISMATCH = "RECONCILE_MISMATCH"
    HALT = "HALT"
    RESUME = "RESUME"
    SCAN_FAILED = "SCAN_FAILED"
    DEADMAN = "DEADMAN"


_REQUIRED = ("event_id", "ts", "actor", "type")


def _require_utc(ts: datetime) -> None:
    offset = ts.utcoffset()
    if offset is None:
        raise ValueError("event ts must be timezone-aware")
    if offset != timedelta(0):
        raise ValueError("event ts must be UTC")


@dataclass(frozen=True)
class Event:
    event_id: str
    ts: datetime
    actor: Actor
    type: EventType
    ticker: str | None = None
    strategy: str | None = None
    approval_id: str | None = None
    order_ids: tuple[str, ...] = ()
    inputs: Mapping[str, Any] = field(default_factory=dict)
    computed: Mapping[str, Any] = field(default_factory=dict)
    payload: Mapping[str, Any] = field(default_factory=dict)
    response: Mapping[str, Any] = field(default_factory=dict)
    schema_version: int = SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not self.event_id:
            raise ValueError("event_id must not be empty")
        _require_utc(self.ts)


def _plain(value: Any) -> Any:
    """Make a value JSON-serializable; Decimal becomes its exact string, never a float."""
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


def _format_ts(ts: datetime) -> str:
    return ts.astimezone(UTC).replace(tzinfo=None).isoformat() + "Z"


def event_to_dict(e: Event) -> dict[str, Any]:
    return {
        "event_id": e.event_id,
        "ts": _format_ts(e.ts),
        "actor": e.actor.value,
        "type": e.type.value,
        "ticker": e.ticker,
        "strategy": e.strategy,
        "approval_id": e.approval_id,
        "order_ids": list(e.order_ids),
        "inputs": _plain(e.inputs),
        "computed": _plain(e.computed),
        "payload": _plain(e.payload),
        "response": _plain(e.response),
        "schema_version": e.schema_version,
    }


def event_from_dict(d: Mapping[str, Any]) -> Event:
    missing = [name for name in _REQUIRED if name not in d]
    if missing:
        raise ValueError(f"event is missing required fields: {missing}")
    version = int(d.get("schema_version", SCHEMA_VERSION))
    if version > SCHEMA_VERSION:
        raise ValueError(f"event schema_version {version} is newer than {SCHEMA_VERSION}")
    ts = datetime.fromisoformat(str(d["ts"]))
    return Event(
        event_id=str(d["event_id"]),
        ts=ts,
        actor=Actor(d["actor"]),
        type=EventType(d["type"]),
        ticker=d.get("ticker"),
        strategy=d.get("strategy"),
        approval_id=d.get("approval_id"),
        order_ids=tuple(d.get("order_ids") or ()),
        inputs=dict(d.get("inputs") or {}),
        computed=dict(d.get("computed") or {}),
        payload=dict(d.get("payload") or {}),
        response=dict(d.get("response") or {}),
        schema_version=version,
    )


def to_jsonl_line(e: Event) -> str:
    return json.dumps(event_to_dict(e), sort_keys=True, separators=(",", ":"))


def event_log_path(ts: datetime) -> str:
    """state/events/YYYY/MM/DD.jsonl for the UTC date of ts (pure; no filesystem)."""
    day = ts.astimezone(UTC)
    return f"state/events/{day:%Y/%m/%d}.jsonl"
