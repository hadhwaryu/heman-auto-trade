"""FrozenClock: the only source of time in tests (SPEC §20.3)."""

from __future__ import annotations

from datetime import datetime, timedelta


class FrozenClock:
    """A Clock that returns a fixed, timezone-aware UTC instant until advanced."""

    def __init__(self, dt: datetime) -> None:
        offset = dt.utcoffset()
        if offset is None:
            raise ValueError("FrozenClock needs a timezone-aware datetime")
        if offset != timedelta(0):
            raise ValueError("FrozenClock needs a UTC datetime")
        self._now = dt

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        if delta < timedelta(0):
            raise ValueError("time only moves forward")
        self._now = self._now + delta
