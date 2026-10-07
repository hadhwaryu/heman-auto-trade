"""scanner/core/events/schema.py: event schema stub (SPEC §15)."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest

from scanner.core.events.schema import (
    SCHEMA_VERSION,
    Actor,
    Event,
    EventType,
    event_from_dict,
    event_log_path,
    event_to_dict,
    to_jsonl_line,
)

# SPEC §15 "Event types (minimum)"
SPEC_EVENT_TYPES = {
    "SIGNAL", "TICKET", "WATCH",
    "APPROVAL_CREATED", "APPROVED", "SKIPPED", "EXPIRED", "RENEWED",
    "RECHECK", "SUBMIT", "ACCEPTED", "REJECTED", "FILLED", "PARTIAL_FILL", "REPLACED",
    "CANCELLED",
    "PROTECTION_SPLIT", "PROTECTION_RESTORED", "UNPROTECTED",
    "ACTION_CREATED", "CLOSED",
    "RECONCILE_OK", "RECONCILE_MISMATCH",
    "HALT", "RESUME", "SCAN_FAILED", "DEADMAN",
}  # fmt: skip

# SPEC §15 "Event fields"
SPEC_FIELDS = {
    "event_id", "ts", "actor", "type", "ticker", "strategy", "approval_id", "order_ids",
    "inputs", "computed", "payload", "response", "schema_version",
}  # fmt: skip

TS = datetime(2026, 9, 25, 22, 0, tzinfo=UTC)


def _event(**kw: Any) -> Event:
    base: dict[str, Any] = {
        "event_id": "evt-1",
        "ts": TS,
        "actor": Actor.SYSTEM,
        "type": EventType.TICKET,
    }
    base.update(kw)
    return Event(**base)


# --------------------------------------------------------------------------- enums


def test_schema_version_is_1() -> None:
    assert SCHEMA_VERSION == 1
    assert isinstance(SCHEMA_VERSION, int)


def test_event_types_cover_spec_minimum() -> None:
    values = {t.value for t in EventType}
    missing = SPEC_EVENT_TYPES - values
    assert not missing, f"missing §15 event types: {sorted(missing)}"


@pytest.mark.parametrize("name", sorted(SPEC_EVENT_TYPES))
def test_event_type_value_is_its_name(name: str) -> None:
    assert EventType(name).value == name
    assert EventType[name] == name  # StrEnum compares equal to its string


def test_actor_is_exactly_the_four_spec_actors() -> None:
    assert {a.value for a in Actor} == {"SYSTEM", "TRADER", "BROKER", "WORKER"}
    assert Actor("BROKER") == "BROKER"


# --------------------------------------------------------------------------- Event


def test_event_defaults() -> None:
    e = _event()
    assert e.ticker is None
    assert e.strategy is None
    assert e.approval_id is None
    assert e.order_ids == ()
    assert dict(e.inputs) == {}
    assert dict(e.computed) == {}
    assert dict(e.payload) == {}
    assert dict(e.response) == {}
    assert e.schema_version == SCHEMA_VERSION


def test_event_is_frozen() -> None:
    e = _event()
    with pytest.raises(dataclasses.FrozenInstanceError):
        e.ticker = "QBRK"  # type: ignore[misc]


def test_empty_event_id_rejected() -> None:
    with pytest.raises(ValueError):
        _event(event_id="")


def test_naive_ts_rejected() -> None:
    with pytest.raises(ValueError):
        _event(ts=datetime(2026, 9, 25, 22, 0))  # noqa: DTZ001


@pytest.mark.parametrize("hours", [-4, -5, 1, 9])
def test_non_utc_ts_rejected(hours: int) -> None:
    with pytest.raises(ValueError):
        _event(ts=datetime(2026, 9, 25, 18, 0, tzinfo=timezone(timedelta(hours=hours))))


def test_utc_offset_zero_fixed_zone_is_accepted() -> None:
    e = _event(ts=datetime(2026, 9, 25, 22, 0, tzinfo=timezone(timedelta(0))))
    assert e.ts == TS


# --------------------------------------------------------------------------- to dict


def _full_event() -> Event:
    return Event(
        event_id="evt-42",
        ts=TS,
        actor=Actor.BROKER,
        type=EventType.FILLED,
        ticker="QBRK",
        strategy="breakout.brk",
        approval_id="apr-7",
        order_ids=("o-1", "o-2"),
        inputs={"pivot": Decimal("58.18"), "levels": {"stop": Decimal("55.52")}},
        computed={"shares": 125, "list": [Decimal("1.10"), "x"], "binding": "risk"},
        payload={"limit_price": Decimal("59.52"), "qty": "125"},
        response={"status": "filled", "filled_avg_price": "58.20", "ok": True, "n": None},
    )


def test_event_to_dict_exact() -> None:
    assert event_to_dict(_full_event()) == {
        "event_id": "evt-42",
        "ts": "2026-09-25T22:00:00Z",
        "actor": "BROKER",
        "type": "FILLED",
        "ticker": "QBRK",
        "strategy": "breakout.brk",
        "approval_id": "apr-7",
        "order_ids": ["o-1", "o-2"],
        # Decimal -> exact string, never float; trailing zeros kept ("1.10").
        "inputs": {"pivot": "58.18", "levels": {"stop": "55.52"}},
        "computed": {"shares": 125, "list": ["1.10", "x"], "binding": "risk"},
        "payload": {"limit_price": "59.52", "qty": "125"},
        "response": {"status": "filled", "filled_avg_price": "58.20", "ok": True, "n": None},
        "schema_version": 1,
    }


def test_event_to_dict_has_every_spec_field_and_is_json_serializable() -> None:
    d = event_to_dict(_event())
    assert set(d) == SPEC_FIELDS
    json.dumps(d)  # must not raise
    assert d["ticker"] is None
    assert d["order_ids"] == []


def test_ts_keeps_microseconds() -> None:
    e = _event(ts=datetime(2026, 9, 25, 22, 0, 0, 123456, tzinfo=UTC))
    assert event_to_dict(e)["ts"] == "2026-09-25T22:00:00.123456Z"


def test_decimal_never_becomes_float_in_json() -> None:
    e = _event(payload={"stop_price": Decimal("0.1")})
    line = to_jsonl_line(e)
    assert '"stop_price":"0.1"' in line
    assert isinstance(json.loads(line)["payload"]["stop_price"], str)


# --------------------------------------------------------------------------- from dict


def test_round_trip_full_event_with_decimals_as_strings() -> None:
    d = event_to_dict(_full_event())
    back = event_from_dict(d)
    assert back.event_id == "evt-42"
    assert back.ts == TS
    assert back.ts.utcoffset() == timedelta(0)
    assert back.actor is Actor.BROKER
    assert back.type is EventType.FILLED
    assert back.order_ids == ("o-1", "o-2")
    # Decimal strings stay strings on the way back.
    assert back.inputs["pivot"] == "58.18"
    assert event_to_dict(back) == d


def test_round_trip_simple_event_is_equal() -> None:
    e = _event(ticker="QNEG", inputs={"a": 1, "b": "x", "c": None, "d": ["p", "q"]})
    assert event_from_dict(event_to_dict(e)) == e


def test_from_dict_parses_z_timestamp_with_microseconds() -> None:
    d = event_to_dict(_event())
    d["ts"] = "2026-09-25T22:00:00.000001Z"
    assert event_from_dict(d).ts == datetime(2026, 9, 25, 22, 0, 0, 1, tzinfo=UTC)


@pytest.mark.parametrize("field", ["type", "actor"])
def test_from_dict_unknown_enum_rejected(field: str) -> None:
    d = event_to_dict(_event())
    d[field] = "NOT_A_THING"
    with pytest.raises(ValueError):
        event_from_dict(d)


@pytest.mark.parametrize("field", ["event_id", "ts", "actor", "type"])
def test_from_dict_missing_required_field_rejected(field: str) -> None:
    d = event_to_dict(_event())
    del d[field]
    with pytest.raises(ValueError):
        event_from_dict(d)


def test_from_dict_future_schema_version_rejected() -> None:
    d = event_to_dict(_event())
    d["schema_version"] = SCHEMA_VERSION + 1
    with pytest.raises(ValueError):
        event_from_dict(d)


def test_from_dict_current_schema_version_accepted() -> None:
    d = event_to_dict(_event())
    d["schema_version"] = SCHEMA_VERSION
    assert event_from_dict(d).schema_version == SCHEMA_VERSION


def test_from_dict_naive_ts_rejected() -> None:
    d = event_to_dict(_event())
    d["ts"] = "2026-09-25T22:00:00"
    with pytest.raises(ValueError):
        event_from_dict(d)


def test_from_dict_empty_event_id_rejected() -> None:
    d = event_to_dict(_event())
    d["event_id"] = ""
    with pytest.raises(ValueError):
        event_from_dict(d)


# --------------------------------------------------------------------------- jsonl + path


def test_to_jsonl_line_is_compact_sorted_single_line() -> None:
    e = _full_event()
    line = to_jsonl_line(e)
    assert line == json.dumps(event_to_dict(e), sort_keys=True, separators=(",", ":"))
    assert "\n" not in line
    assert not line.endswith("\n")
    assert line.startswith('{"actor":"BROKER","approval_id":"apr-7",')


def test_to_jsonl_line_escapes_embedded_newlines() -> None:
    e = _event(response={"message": "line1\nline2\r\n"})
    line = to_jsonl_line(e)
    assert "\n" not in line
    assert "\r" not in line
    assert json.loads(line)["response"]["message"] == "line1\nline2\r\n"


@pytest.mark.parametrize(
    ("ts", "path"),
    [
        (datetime(2026, 9, 25, 22, 0, tzinfo=UTC), "state/events/2026/09/25.jsonl"),
        (datetime(2026, 1, 5, 3, 0, tzinfo=UTC), "state/events/2026/01/05.jsonl"),
        (datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC), "state/events/2026/12/31.jsonl"),
        # 23:30 at UTC-5 on Jan 4 is 04:30 UTC on Jan 5 -> the UTC date wins.
        (
            datetime(2026, 1, 4, 23, 30, tzinfo=timezone(timedelta(hours=-5))),
            "state/events/2026/01/05.jsonl",
        ),
    ],
)
def test_event_log_path_uses_utc_date(ts: datetime, path: str) -> None:
    assert event_log_path(ts) == path
