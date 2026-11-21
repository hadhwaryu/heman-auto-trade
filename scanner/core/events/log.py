"""`/log TICKER` timeline filter (SPEC §15)."""

from __future__ import annotations

from collections.abc import Sequence

from scanner.core.events.schema import Event


def timeline_for_ticker(events: Sequence[Event], ticker: str) -> tuple[Event, ...]:
    return tuple(e for e in events if e.ticker == ticker)
