"""Calendar port: exchange sessions (SPEC §2.1 market calendar)."""

from __future__ import annotations

from datetime import date
from typing import Protocol, runtime_checkable


@runtime_checkable
class Calendar(Protocol):
    def sessions(self, start: date, end: date) -> list[date]:
        """Sessions in [start, end], ascending."""
        ...

    def is_session(self, d: date) -> bool: ...

    def previous_session(self, d: date) -> date:
        """The last session strictly before d."""
        ...

    def sessions_before(self, d: date, n: int) -> list[date]:
        """The n sessions strictly before d, ascending."""
        ...

    def next_sessions(self, d: date, n: int) -> list[date]:
        """The n sessions strictly after d, ascending."""
        ...
