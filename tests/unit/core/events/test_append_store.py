"""SPEC §15: append-only event store helpers (pure path + append semantics)."""

from __future__ import annotations

from datetime import UTC, datetime

from scanner.core.events.schema import Actor, Event, EventType, event_log_path, to_jsonl_line
from scanner.core.events.store import append_line, read_lines


def _e(eid: str) -> Event:
    return Event(
        event_id=eid,
        ts=datetime(2026, 9, 25, 22, 0, tzinfo=UTC),
        actor=Actor.SYSTEM,
        type=EventType.TICKET,
        ticker="QBRK",
    )


def test_append_line_is_append_only_and_never_rewrites_prior() -> None:
    buf: list[str] = []
    append_line(buf, to_jsonl_line(_e("a")))
    append_line(buf, to_jsonl_line(_e("b")))
    assert len(buf) == 2
    assert "a" in buf[0]
    assert "b" in buf[1]
    # Prior line unchanged.
    first = buf[0]
    append_line(buf, to_jsonl_line(_e("c")))
    assert buf[0] == first


def test_read_lines_returns_in_append_order() -> None:
    buf: list[str] = []
    for eid in ("a", "b", "c"):
        append_line(buf, to_jsonl_line(_e(eid)))
    assert [line.split('"event_id":"')[1][:1] for line in read_lines(buf)] == ["a", "b", "c"]


def test_event_log_path_matches_store_convention() -> None:
    ts = datetime(2026, 9, 25, 22, 0, tzinfo=UTC)
    assert event_log_path(ts) == "state/events/2026/09/25.jsonl"
