"""Property tests for the §15 event schema: round-trip, single-line JSONL, Decimal-as-string."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from hypothesis import given
from hypothesis import strategies as st

from scanner.core.events.schema import (
    Actor,
    Event,
    EventType,
    event_from_dict,
    event_log_path,
    event_to_dict,
    to_jsonl_line,
)

_scalar = st.one_of(
    st.text(),
    st.integers(min_value=-(2**53), max_value=2**53),
    st.booleans(),
    st.none(),
    st.lists(st.text(), max_size=4),
)
_map = st.dictionaries(st.text(max_size=12), _scalar, max_size=5)
_opt_text = st.one_of(st.none(), st.text(min_size=1, max_size=12))
_utc_dt = st.datetimes(
    min_value=datetime(2000, 1, 1),  # noqa: DTZ001 - hypothesis bounds must be naive
    max_value=datetime(2100, 1, 1),  # noqa: DTZ001
    timezones=st.just(UTC),
)

events = st.builds(
    Event,
    event_id=st.text(min_size=1, max_size=24),
    ts=_utc_dt,
    actor=st.sampled_from(list(Actor)),
    type=st.sampled_from(list(EventType)),
    ticker=_opt_text,
    strategy=_opt_text,
    approval_id=_opt_text,
    order_ids=st.lists(st.text(min_size=1, max_size=10), max_size=4).map(tuple),
    inputs=_map,
    computed=_map,
    payload=_map,
    response=_map,
)


@given(events)
def test_round_trip(e: Event) -> None:
    assert event_from_dict(event_to_dict(e)) == e


@given(events)
def test_round_trip_through_json_line(e: Event) -> None:
    line = to_jsonl_line(e)
    assert event_from_dict(json.loads(line)) == e


@given(events)
def test_jsonl_line_never_contains_a_newline(e: Event) -> None:
    line = to_jsonl_line(e)
    assert "\n" not in line
    assert "\r" not in line


@given(events)
def test_ts_is_iso_utc_with_z(e: Event) -> None:
    ts = event_to_dict(e)["ts"]
    assert isinstance(ts, str)
    assert ts.endswith("Z")
    assert "+00:00" not in ts


@given(events)
def test_log_path_matches_utc_date(e: Event) -> None:
    d = e.ts.astimezone(UTC)
    assert event_log_path(e.ts) == f"state/events/{d:%Y}/{d:%m}/{d:%d}.jsonl"


_decimals = st.decimals(allow_nan=False, allow_infinity=False)


def _walk(value: Any) -> list[Any]:
    if isinstance(value, dict):
        return [x for v in value.values() for x in _walk(v)]
    if isinstance(value, list):
        return [x for v in value for x in _walk(v)]
    return [value]


@given(_decimals, _decimals, _decimals, _decimals)
def test_decimals_become_exact_strings_never_floats(
    a: Decimal, b: Decimal, c: Decimal, d: Decimal
) -> None:
    e = Event(
        event_id="e",
        ts=datetime(2026, 9, 25, 22, 0, tzinfo=UTC),
        actor=Actor.SYSTEM,
        type=EventType.SUBMIT,
        inputs={"a": a},
        computed={"nested": {"b": b}},
        payload={"list": [c]},
        response={"d": d},
    )
    out = event_to_dict(e)
    assert out["inputs"]["a"] == str(a)
    assert out["computed"]["nested"]["b"] == str(b)
    assert out["payload"]["list"] == [str(c)]
    assert out["response"]["d"] == str(d)
    parsed = json.loads(to_jsonl_line(e))
    assert not any(isinstance(v, float) for v in _walk(parsed))
    assert Decimal(parsed["inputs"]["a"]) == a
