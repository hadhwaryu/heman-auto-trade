"""Stateful test: any sequence of clock advances and nightly updates keeps the cache complete,
never fetches a day twice, never fetches a non-session or not-yet-ready day, and makes no
market call on non-session days (SPEC §2.1, §3, §21 incremental cache).
"""

from __future__ import annotations

import shutil
import tempfile
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from scanner.adapters.bar_cache import BarCache
from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.data_update import bootstrap, latest_completed_session, update
from tests.fakes.clock import FrozenClock
from tests.fakes.market import FakeMarket

CAL = XnysCalendar()
ET = ZoneInfo("America/New_York")
READY = time(17, 0)


class CacheMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.tmp = Path(tempfile.mkdtemp(prefix="cache-sm-"))
        self.cache = BarCache(self.tmp)
        self.market = FakeMarket()
        self.clock = FrozenClock(datetime(2026, 9, 21, 22, 0, tzinfo=UTC))  # Mon 18:00 EDT
        bootstrap(self.cache, self.market, CAL, self.clock, 3)
        self.first = self.cache.cached_days()[0]
        self.fetched_total = list(self.cache.cached_days())

    def teardown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)

    @rule(minutes=st.integers(min_value=1, max_value=4 * 24 * 60))
    def advance(self, minutes: int) -> None:
        self.clock.advance(timedelta(minutes=minutes))

    @rule()
    def run_update(self) -> None:
        now = self.clock.now()
        today = now.astimezone(ET).date()
        before_days = self.cache.cached_days()
        n_calls = len(self.market.calls)
        result = update(self.cache, self.market, CAL, self.clock)
        new_calls = self.market.calls[n_calls:]
        if not CAL.is_session(today):
            assert result.skipped_reason == "not a session"
            assert result.fetched == []
            assert new_calls == []
            assert self.cache.cached_days() == before_days
            return
        latest = latest_completed_session(now, CAL, READY)
        assert result.skipped_reason is None
        assert all(CAL.is_session(d) and d <= latest for d in result.fetched)
        assert set(result.fetched).isdisjoint(before_days)
        # after a session-day update the cache is complete up to the latest completed session
        assert self.cache.cached_days() == CAL.sessions(self.first, latest)
        self.fetched_total.extend(result.fetched)

    @invariant()
    def never_fetched_twice(self) -> None:
        days = self.market.grouped_days()
        assert len(days) == len(set(days))

    @invariant()
    def never_fetched_unready_day(self) -> None:
        latest = latest_completed_session(self.clock.now(), CAL, READY)
        assert all(d <= latest for d in self.market.grouped_days())

    @invariant()
    def cache_has_no_holes(self) -> None:
        days = self.cache.cached_days()
        assert days == CAL.sessions(days[0], days[-1])


CacheMachine.TestCase.settings = settings(
    max_examples=15, stateful_step_count=12, deadline=None, derandomize=True
)
TestCacheMachine = CacheMachine.TestCase
