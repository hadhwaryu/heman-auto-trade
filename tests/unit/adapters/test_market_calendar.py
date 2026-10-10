"""scanner/adapters/market_calendar.py: XNYS sessions (SPEC §2.1 market calendar, §3 holiday guard).

Hand-checked against the 2026 NYSE holiday schedule.
"""

from __future__ import annotations

from datetime import date

import pytest

from scanner.adapters.market_calendar import XnysCalendar
from scanner.ports import Calendar


@pytest.fixture(scope="module")
def cal() -> XnysCalendar:
    return XnysCalendar()


def test_implements_calendar_port(cal: XnysCalendar) -> None:
    assert isinstance(cal, Calendar)


@pytest.mark.parametrize(
    ("d", "expected"),
    [
        (date(2026, 11, 26), False),  # Thanksgiving
        (date(2026, 11, 27), True),  # day after Thanksgiving: early close, still a session
        (date(2026, 12, 24), True),  # Christmas Eve: early close
        (date(2026, 12, 25), False),  # Christmas
        (date(2026, 7, 3), False),  # Independence Day (Sat 07-04) observed Friday
        (date(2026, 9, 7), False),  # Labor Day
        (date(2026, 4, 3), False),  # Good Friday
        (date(2026, 9, 26), False),  # Saturday
        (date(2026, 9, 27), False),  # Sunday
        (date(2026, 9, 25), True),  # ordinary Friday
        (date(2026, 3, 9), True),  # Monday after DST start
        (date(2026, 11, 2), True),  # Monday after DST end
    ],
)
def test_is_session(cal: XnysCalendar, d: date, expected: bool) -> None:
    assert cal.is_session(d) is expected


def test_previous_session_skips_holiday(cal: XnysCalendar) -> None:
    assert cal.previous_session(date(2026, 11, 27)) == date(2026, 11, 25)


def test_previous_session_is_strictly_before(cal: XnysCalendar) -> None:
    assert cal.previous_session(date(2026, 9, 25)) == date(2026, 9, 24)


def test_previous_session_of_monday_is_friday(cal: XnysCalendar) -> None:
    assert cal.previous_session(date(2026, 9, 28)) == date(2026, 9, 25)


def test_previous_session_of_weekend_and_holiday(cal: XnysCalendar) -> None:
    assert cal.previous_session(date(2026, 9, 27)) == date(2026, 9, 25)
    assert cal.previous_session(date(2026, 11, 26)) == date(2026, 11, 25)
    assert cal.previous_session(date(2026, 7, 6)) == date(2026, 7, 2)  # skips Fri 07-03


def test_sessions_inclusive_ascending(cal: XnysCalendar) -> None:
    assert cal.sessions(date(2026, 11, 25), date(2026, 11, 30)) == [
        date(2026, 11, 25),
        date(2026, 11, 27),
        date(2026, 11, 30),
    ]


def test_sessions_single_day_and_empty(cal: XnysCalendar) -> None:
    assert cal.sessions(date(2026, 9, 25), date(2026, 9, 25)) == [date(2026, 9, 25)]
    assert cal.sessions(date(2026, 9, 26), date(2026, 9, 27)) == []


def test_sessions_returns_plain_dates(cal: XnysCalendar) -> None:
    out = cal.sessions(date(2026, 9, 21), date(2026, 9, 25))
    assert all(type(d) is date for d in out)
    assert len(out) == 5


def test_sessions_before_hand_checked(cal: XnysCalendar) -> None:
    assert cal.sessions_before(date(2026, 9, 28), 3) == [
        date(2026, 9, 23),
        date(2026, 9, 24),
        date(2026, 9, 25),
    ]


def test_sessions_before_excludes_d_itself(cal: XnysCalendar) -> None:
    assert cal.sessions_before(date(2026, 9, 25), 2) == [date(2026, 9, 23), date(2026, 9, 24)]


def test_sessions_before_from_a_holiday(cal: XnysCalendar) -> None:
    assert cal.sessions_before(date(2026, 11, 26), 2) == [date(2026, 11, 24), date(2026, 11, 25)]


def test_sessions_before_zero(cal: XnysCalendar) -> None:
    assert cal.sessions_before(date(2026, 9, 25), 0) == []


def test_sessions_before_long_window(cal: XnysCalendar) -> None:
    out = cal.sessions_before(date(2026, 9, 28), 600)  # bootstrap_sessions
    assert len(out) == 600
    assert out == sorted(out)
    assert out[-1] == date(2026, 9, 25)
    assert all(cal.is_session(d) for d in out[:5])


def test_next_sessions_skip_christmas(cal: XnysCalendar) -> None:
    assert cal.next_sessions(date(2026, 12, 24), 2) == [date(2026, 12, 28), date(2026, 12, 29)]


def test_next_sessions_strictly_after(cal: XnysCalendar) -> None:
    assert cal.next_sessions(date(2026, 9, 24), 1) == [date(2026, 9, 25)]
    assert cal.next_sessions(date(2026, 11, 25), 1) == [date(2026, 11, 27)]
