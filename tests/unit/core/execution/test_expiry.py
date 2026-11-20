"""§12.4 expiry uses the Clock. 09:25 ET on the next session.

create_approval(*, approval_id, kind, created_on, calendar, config,
    earnings_at=None) -> Approval with state PENDING and expires_at (UTC).
expire_if_due(approval, clock) -> Approval.

Entry and position-action approvals expire at execution.expiry_time_et in
schedule.timezone on calendar.next_sessions(created_on, 1)[0].
Exit-before-earnings expires at earnings_at instead.

2026-10-12 09:25 EDT is 13:25 UTC. 2026-01-05 09:25 EST is 14:25 UTC.
"""

from __future__ import annotations

import copy
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from tests.fakes.clock import FrozenClock
from tests.fakes.t7 import CFG, NextSessionCalendar, execution, expiry_utc

ET = ZoneInfo("America/New_York")
# Explicit session map so the test does not touch the market-calendar adapter.
# Thu 2026-10-08 → Fri 2026-10-09. Fri 2026-10-09 and Sat 2026-10-10 → Mon 2026-10-12.
# Fri 2026-01-02 → Mon 2026-01-05 (standard time).
CAL = NextSessionCalendar(
    {
        date(2026, 10, 8): date(2026, 10, 9),
        date(2026, 10, 9): date(2026, 10, 12),
        date(2026, 10, 10): date(2026, 10, 12),
        date(2026, 1, 2): date(2026, 1, 5),
    }
)
SUMMER_SESSION = date(2026, 10, 12)
# 09:25 EDT = 13:25 UTC. 09:24 EDT = 13:24 UTC.
AT_0925 = datetime(2026, 10, 12, 13, 25, tzinfo=UTC)
AT_0924 = datetime(2026, 10, 12, 13, 24, tzinfo=UTC)
ONE_SECOND_BEFORE = datetime(2026, 10, 12, 13, 24, 59, tzinfo=UTC)
# 09:25 EST = 14:25 UTC.
WINTER_0925 = datetime(2026, 1, 5, 14, 25, tzinfo=UTC)


def _approval(kind: str = "entry", created: date = date(2026, 10, 9), **over: object):
    fields = {
        "approval_id": "A-1",
        "kind": kind,
        "created_on": created,
        "calendar": CAL,
        "config": CFG,
        "earnings_at": None,
    }
    fields.update(over)
    return execution().create_approval(**fields)


def test_friday_expires_at_0925_et_on_monday() -> None:
    approval = _approval()
    assert approval.state == "PENDING"
    assert approval.expires_at == AT_0925
    assert approval.expires_at == expiry_utc(SUMMER_SESSION)


def test_thursday_expires_on_friday_not_the_following_monday() -> None:
    approval = _approval(created=date(2026, 10, 8))
    friday = datetime(2026, 10, 9, 13, 25, tzinfo=UTC)
    assert approval.expires_at == friday


def test_saturday_uses_the_calendar_next_session() -> None:
    approval = _approval(created=date(2026, 10, 10))
    assert approval.expires_at == AT_0925


def test_winter_expiry_is_0925_eastern_standard_time() -> None:
    approval = _approval(created=date(2026, 1, 2))
    assert approval.expires_at == WINTER_0925


def test_expiry_clock_time_comes_from_config() -> None:
    # 09:26 EDT on 2026-10-12 is 13:26 UTC.
    cfg = copy.deepcopy(CFG)
    cfg["execution"]["expiry_time_et"] = "09:26"
    approval = _approval(config=cfg)
    assert approval.expires_at == datetime(2026, 10, 12, 13, 26, tzinfo=UTC)


def test_pending_at_0924_et_on_the_next_session() -> None:
    # FrozenClock is 13:24 UTC. A wall-clock read on the day this test was
    # written (2026-10-12, after 09:25 ET) would already have expired it.
    approval = _approval()
    clock = FrozenClock(AT_0924)
    still = execution().expire_if_due(approval, clock)
    assert still.state == "PENDING"
    assert clock.now() == AT_0924


def test_one_second_before_expiry_is_still_pending() -> None:
    approval = _approval()
    still = execution().expire_if_due(approval, FrozenClock(ONE_SECOND_BEFORE))
    assert still.state == "PENDING"


def test_expired_at_0925_et_on_the_next_session() -> None:
    approval = _approval()
    expired = execution().expire_if_due(approval, FrozenClock(AT_0925))
    assert expired.state == "EXPIRED"


def test_one_second_after_expiry_is_expired() -> None:
    later = AT_0925 + timedelta(seconds=1)
    expired = execution().expire_if_due(_approval(), FrozenClock(later))
    assert expired.state == "EXPIRED"


def test_advancing_the_clock_from_0924_to_0925_expires_the_approval() -> None:
    approval = _approval()
    clock = FrozenClock(AT_0924)
    ex = execution()
    assert ex.expire_if_due(approval, clock).state == "PENDING"
    clock.advance(timedelta(minutes=1))
    assert clock.now() == AT_0925
    assert ex.expire_if_due(approval, clock).state == "EXPIRED"


def test_expiring_twice_stays_expired() -> None:
    ex = execution()
    clock = FrozenClock(AT_0925)
    once = ex.expire_if_due(_approval(), clock)
    twice = ex.expire_if_due(once, clock)
    assert once.state == "EXPIRED"
    assert twice.state == "EXPIRED"


def test_position_action_expires_at_0925_et() -> None:
    approval = _approval(kind="raise_stop")
    assert approval.expires_at == AT_0925
    expired = execution().expire_if_due(approval, FrozenClock(AT_0925))
    assert expired.state == "EXPIRED"


def test_exit_before_earnings_expires_at_the_earnings_timestamp() -> None:
    # Wednesday 2026-10-14 08:00 EDT = 12:00 UTC, after Tuesday's 09:25.
    earnings = datetime(2026, 10, 14, 8, 0, tzinfo=ET)
    approval = _approval(kind="exit_before_earnings", earnings_at=earnings)
    assert approval.expires_at == earnings.astimezone(UTC)
    ex = execution()
    # Tuesday 09:25 ET would expire an entry. The earnings exit is still open.
    assert ex.expire_if_due(approval, FrozenClock(AT_0925)).state == "PENDING"
    just_before = earnings.astimezone(UTC) - timedelta(seconds=1)
    assert ex.expire_if_due(approval, FrozenClock(just_before)).state == "PENDING"
    assert ex.expire_if_due(approval, FrozenClock(earnings.astimezone(UTC))).state == "EXPIRED"


def test_earnings_exit_expires_before_0925_when_earnings_is_earlier() -> None:
    # Tuesday 2026-10-13 08:00 EDT = 12:00 UTC, which is before 13:25 UTC.
    earnings = datetime(2026, 10, 13, 8, 0, tzinfo=ET)
    approval = _approval(kind="exit_before_earnings", earnings_at=earnings)
    ex = execution()
    at_earnings = FrozenClock(earnings.astimezone(UTC))
    assert ex.expire_if_due(approval, at_earnings).state == "EXPIRED"
    # The default Friday approval already expired on Monday. This entry's next
    # session is Tuesday, so 08:00 ET is still before its own 09:25.
    later = NextSessionCalendar({date(2026, 10, 12): date(2026, 10, 13)})
    entry = _approval(created=date(2026, 10, 12), calendar=later)
    assert ex.expire_if_due(entry, at_earnings).state == "PENDING"
