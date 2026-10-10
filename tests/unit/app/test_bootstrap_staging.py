"""Bootstrap stages fetched days, then stamps and commits them; a crash resumes cleanly."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from scanner.adapters.bar_cache import BarCache
from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.data_update import bootstrap
from tests.fakes.clock import FrozenClock
from tests.fakes.market import FakeMarket, bar, info

CAL = XnysCalendar()
D3, D4, D5 = date(2026, 9, 23), date(2026, 9, 24), date(2026, 9, 25)
CLOCK = FrozenClock(datetime(2026, 9, 25, 22, tzinfo=UTC))


class CrashOn(FakeMarket):
    def __init__(self, crash: date, **kw: object) -> None:
        super().__init__(**kw)  # type: ignore[arg-type]
        self.crash = crash

    def grouped_daily(self, day: date) -> pd.DataFrame:
        if day == self.crash:
            raise ConnectionError("network down")
        return super().grouped_daily(day)


def test_crash_leaves_staged_days_and_no_cache_files(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    with pytest.raises(ConnectionError):
        bootstrap(cache, CrashOn(D5, tickers=[info("AAA", "1")]), CAL, CLOCK, 3)
    assert cache.staged_days() == [D3, D4]
    assert cache.cached_days() == []


def test_rerun_after_crash_fetches_only_the_rest_and_clears_staging(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    with pytest.raises(ConnectionError):
        bootstrap(cache, CrashOn(D5, tickers=[info("AAA", "1")]), CAL, CLOCK, 3)
    market = FakeMarket(tickers=[info("AAA", "1")])
    fetched = bootstrap(cache, market, CAL, CLOCK, 3)
    assert fetched == [D5]
    assert market.grouped_days() == [D5]
    assert cache.cached_days() == [D3, D4, D5]
    assert cache.staged_days() == []
    df = cache.read_days([D3])
    assert dict(zip(df["ticker"], df["cik"], strict=True))["AAA"] == "1"


def test_empty_session_during_bootstrap_raises_and_caches_nothing(tmp_path: Path) -> None:
    class EmptyD4(FakeMarket):
        def grouped_daily(self, day: date) -> pd.DataFrame:
            out = super().grouped_daily(day)
            return out.iloc[0:0] if day == D4 else out

    cache = BarCache(tmp_path)
    with pytest.raises(RuntimeError):
        bootstrap(cache, EmptyD4(days={D3: [bar(D3, "AAA", 1.0)]}), CAL, CLOCK, 3)
    assert cache.cached_days() == []
