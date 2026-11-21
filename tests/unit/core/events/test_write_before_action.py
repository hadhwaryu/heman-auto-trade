"""SPEC §15: no action executes unless its event is written first; write failure aborts."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from scanner.core.events.guard import EventWriteError, run_with_event
from scanner.core.events.schema import Actor, Event, EventType

TS = datetime(2026, 9, 25, 22, 0, tzinfo=UTC)


def _event() -> Event:
    return Event(
        event_id="evt-submit-1",
        ts=TS,
        actor=Actor.SYSTEM,
        type=EventType.SUBMIT,
        ticker="QBRK",
        approval_id="apr-1",
    )


def test_action_runs_only_after_successful_write() -> None:
    order: list[str] = []

    def write(e: Event) -> None:
        assert e.event_id == "evt-submit-1"
        order.append("write")

    def action() -> str:
        order.append("action")
        return "ok"

    assert run_with_event(write=write, event=_event(), action=action) == "ok"
    assert order == ["write", "action"]


def test_event_write_failure_aborts_action() -> None:
    ran = {"action": False}

    def write(_e: Event) -> None:
        raise EventWriteError("disk full")

    def action() -> None:
        ran["action"] = True

    with pytest.raises(EventWriteError, match="disk full"):
        run_with_event(write=write, event=_event(), action=action)
    assert ran["action"] is False


def test_write_returning_false_aborts_action() -> None:
    """A write callable may signal failure by returning False."""
    ran = {"action": False}

    def write(_e: Event) -> bool:
        return False

    def action() -> None:
        ran["action"] = True

    with pytest.raises(EventWriteError):
        run_with_event(write=write, event=_event(), action=action)
    assert ran["action"] is False
