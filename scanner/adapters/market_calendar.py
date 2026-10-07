"""XNYS session calendar (SPEC §2.1) via pandas_market_calendars."""

from __future__ import annotations

from datetime import date, timedelta
from functools import cache

import pandas_market_calendars as mcal

# Generous search windows; the longest US market closure since 1900 is far shorter.
_LOOKAROUND_DAYS = 14


@cache
def _calendar() -> mcal.MarketCalendar:
    return mcal.get_calendar("XNYS")


class XnysCalendar:
    def sessions(self, start: date, end: date) -> list[date]:
        if end < start:
            return []
        schedule = _calendar().schedule(start_date=start, end_date=end)
        return [ts.date() for ts in schedule.index]

    def is_session(self, d: date) -> bool:
        return bool(self.sessions(d, d))

    def previous_session(self, d: date) -> date:
        return self.sessions_before(d, 1)[0]

    def sessions_before(self, d: date, n: int) -> list[date]:
        if n <= 0:
            return []
        span = _LOOKAROUND_DAYS + n * 2
        while True:
            found = self.sessions(d - timedelta(days=span), d - timedelta(days=1))
            if len(found) >= n:
                return found[-n:]
            span *= 2

    def next_sessions(self, d: date, n: int) -> list[date]:
        if n <= 0:
            return []
        span = _LOOKAROUND_DAYS + n * 2
        while True:
            found = self.sessions(d + timedelta(days=1), d + timedelta(days=span))
            if len(found) >= n:
                return found[:n]
            span *= 2
