"""Property tests for latest_completed_session (SPEC §3 DST/holiday guards)."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from hypothesis import given
from hypothesis import strategies as st

from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.data_update import latest_completed_session

CAL = XnysCalendar()
ET = ZoneInfo("America/New_York")
START = datetime(2026, 1, 2, tzinfo=UTC)

instants = st.integers(min_value=0, max_value=360 * 24 * 60).map(
    lambda m: START + timedelta(minutes=m)
)
ready_times = st.sampled_from([time(16, 0), time(17, 0), time(18, 30)])


@given(instants, ready_times)
def test_result_is_a_completed_session(now: datetime, ready: time) -> None:
    got = latest_completed_session(now, CAL, ready)
    local = now.astimezone(ET)
    today = local.date()
    assert CAL.is_session(got)
    assert got <= today
    if got == today:
        assert local.time() >= ready
    else:
        # never skips a completed session: nothing between got and today is a session,
        # except today itself when it is not yet ready
        between = CAL.sessions(got + timedelta(days=1), today)
        assert between in ([], [today])
        if between == [today]:
            assert local.time() < ready


@given(instants)
def test_monotonic_in_time(now: datetime) -> None:
    a = latest_completed_session(now, CAL, time(17, 0))
    b = latest_completed_session(now + timedelta(hours=7), CAL, time(17, 0))
    assert a <= b
