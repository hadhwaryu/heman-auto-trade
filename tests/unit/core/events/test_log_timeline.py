"""SPEC §15: `/log TICKER` returns the trade's timeline (ordered events)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from scanner.core.events.log import timeline_for_ticker
from scanner.core.events.schema import Actor, Event, EventType

BASE = datetime(2026, 9, 25, 20, 0, tzinfo=UTC)


def _e(
    eid: str,
    minutes: int,
    ticker: str | None,
    etype: EventType = EventType.FILLED,
) -> Event:
    return Event(
        event_id=eid,
        ts=BASE + timedelta(minutes=minutes),
        actor=Actor.BROKER,
        type=etype,
        ticker=ticker,
    )


def test_timeline_filters_to_ticker_preserving_order() -> None:
    events = (
        _e("1", 0, "QBRK", EventType.APPROVED),
        _e("2", 1, "QNEG", EventType.APPROVED),
        _e("3", 2, "QBRK", EventType.FILLED),
        _e("4", 3, None, EventType.RECONCILE_OK),
        _e("5", 4, "QBRK", EventType.CLOSED),
    )
    got = timeline_for_ticker(events, "QBRK")
    assert [e.event_id for e in got] == ["1", "3", "5"]


def test_timeline_is_case_sensitive_on_ticker() -> None:
    events = (_e("1", 0, "QBRK"), _e("2", 1, "qbrk"))
    assert [e.event_id for e in timeline_for_ticker(events, "QBRK")] == ["1"]
