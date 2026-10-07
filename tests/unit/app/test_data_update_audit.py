"""T1 audit findings 5-14 and 19: data_update and bar_cache behaviours the first tests missed."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
import requests
import responses

from scanner.adapters.bar_cache import BarCache
from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.data_update import bootstrap, main, refresh_market_caps, update
from scanner.ports.types import TickerChange
from tests.fakes.clock import FrozenClock
from tests.fakes.market import FakeMarket, bar, info

CAL = XnysCalendar()
D3, D4, D5 = date(2026, 9, 23), date(2026, 9, 24), date(2026, 9, 25)
COLUMNS = ["date", "ticker", "cik", "open", "high", "low", "close", "volume", "vwap"]
CIK = "0000123456"


def utc(y: int, m: int, d: int, hh: int, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=UTC)


def write(cache: BarCache, d: date, tickers: list[str]) -> None:
    recs = [{**bar(d, t, 10.0), "cik": None} for t in tickers]
    cache.write_day(d, pd.DataFrame(recs, columns=COLUMNS))


class EmptyOn(FakeMarket):
    def __init__(self, empty: date, **kw: object) -> None:
        super().__init__(**kw)  # type: ignore[arg-type]
        self.empty = empty

    def grouped_daily(self, day: date) -> pd.DataFrame:
        out = super().grouped_daily(day)
        return out.iloc[0:0] if day == self.empty else out


def test_empty_session_is_never_cached_and_a_later_run_fetches_it(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    write(cache, D4, ["AAA"])
    with pytest.raises(RuntimeError):
        update(cache, EmptyOn(D5), CAL, FrozenClock(utc(2026, 9, 25, 22)))
    assert cache.cached_days() == [D4]
    assert not cache.day_path(D5).exists()
    result = update(cache, FakeMarket(), CAL, FrozenClock(utc(2026, 9, 25, 22)))
    assert result.fetched == [D5]


def test_update_uses_the_eastern_date_friday_evening(tmp_path: Path) -> None:
    # Fri 21:00 EDT is Sat 01:00 UTC: still Friday's session in New York.
    cache = BarCache(tmp_path)
    write(cache, D4, ["AAA"])
    result = update(cache, FakeMarket(), CAL, FrozenClock(utc(2026, 9, 26, 1, 0)))
    assert result.fetched == [D5]


def test_update_uses_the_eastern_date_sunday_evening(tmp_path: Path) -> None:
    # Sun 23:30 EDT is Mon 03:30 UTC: Sunday in New York, so no fetch at all.
    cache = BarCache(tmp_path)
    write(cache, D4, ["AAA"])
    market = FakeMarket()
    result = update(cache, market, CAL, FrozenClock(utc(2026, 9, 28, 3, 30)))
    assert result.skipped_reason == "not a session"
    assert market.calls == []


def test_refresh_skips_a_fresh_ticker_and_continues(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    market = FakeMarket(tickers=[info("AAA", "1"), info("BBB", "2")])
    clock = FrozenClock(utc(2026, 9, 25, 22))
    refresh_market_caps(cache, market, clock, ["AAA"], 7)
    calls = refresh_market_caps(cache, market, clock, ["AAA", "BBB"], 7)
    assert calls == 1
    assert cache.read_meta()["reference"]["BBB"]["market_cap_date"] == "2026-09-25"


def test_market_cap_survives_the_nightly_reference_refresh(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    write(cache, D4, ["AAA"])
    capped = FakeMarket(tickers=[replace(info("AAA", CIK), market_cap=Decimal("450000000"))])
    refresh_market_caps(cache, capped, FrozenClock(utc(2026, 9, 24, 22)), ["AAA"], 7)
    update(cache, FakeMarket(tickers=[info("AAA", CIK)]), CAL, FrozenClock(utc(2026, 9, 25, 22)))
    ref = cache.read_meta()["reference"]["AAA"]
    assert ref["market_cap"] == "450000000"
    assert ref["market_cap_date"] == "2026-09-24"


def test_market_cap_survives_a_bootstrap_rerun(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    capped = FakeMarket(tickers=[replace(info("AAA", CIK), market_cap=Decimal("450000000"))])
    clock = FrozenClock(utc(2026, 9, 25, 22))
    bootstrap(cache, FakeMarket(tickers=[info("AAA", CIK)]), CAL, clock, 2)
    refresh_market_caps(cache, capped, clock, ["AAA"], 7)
    bootstrap(cache, FakeMarket(tickers=[info("AAA", CIK)]), CAL, clock, 3)
    assert cache.read_meta()["reference"]["AAA"]["market_cap"] == "450000000"


def test_reference_keeps_the_fields_the_universe_filter_needs(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    write(cache, D4, ["TSM"])
    market = FakeMarket(tickers=[info("TSM", "0001046179", "ADRC", "XNYS")])
    update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22)))
    assert cache.read_meta()["reference"]["TSM"] == {
        "cik": "0001046179",
        "name": "TSM Inc.",
        "type": "ADRC",
        "exchange": "XNYS",
        "sic": None,
        "market_cap": None,
        "market_cap_date": None,
    }


def test_empty_cache_skips_update_without_any_market_call(tmp_path: Path) -> None:
    market = FakeMarket()
    result = update(BarCache(tmp_path), market, CAL, FrozenClock(utc(2026, 9, 25, 22)))
    assert result.fetched == []
    assert result.skipped_reason is not None
    assert "bootstrap" in result.skipped_reason
    assert market.calls == []


def test_no_ticker_change_lookup_when_nothing_is_missing(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    write(cache, D4, ["AAA"])
    write(cache, D5, ["AAA", "NEW"])
    market = FakeMarket()
    update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22)))
    assert market.calls_to("ticker_changes") == []


def test_same_change_from_two_new_tickers_is_stored_once(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    write(cache, D4, ["AAA"])
    change = TickerChange(CIK, "A", "B", D5)
    market = FakeMarket(
        days={D5: [bar(D5, "AAA", 10.0), bar(D5, "N1", 10.0), bar(D5, "N2", 10.0)]},
        changes={"N1": [change], "N2": [change]},
    )
    update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22)))
    assert len(cache.read_meta()["ticker_changes"]) == 1


def test_read_days_returns_a_fresh_index(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    write(cache, D3, ["AAA", "BBB"])
    write(cache, D4, ["AAA", "BBB"])
    assert cache.read_days([D3, D4]).index.tolist() == [0, 1, 2, 3]


def test_cli_passes_config_timeout_and_page_limit(tmp_path: Path) -> None:
    grouped = {"status": "OK", "results": [{"T": "AAA", "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}]}
    seen: list[requests.PreparedRequest] = []
    with responses.RequestsMock() as rsps:
        rsps.get(re.compile(r"https://api\.massive\.com/v3/reference/tickers.*"),
                 json={"status": "OK", "results": []})  # fmt: skip
        rsps.get(re.compile(r"https://api\.massive\.com/v2/aggs/grouped/.*"), json=grouped)
        rc = main(
            ["bootstrap", "--root", str(tmp_path)],
            env={"MASSIVE_API_KEY": "k"},
            session=requests.Session(),
            clock=FrozenClock(utc(2026, 9, 25, 22)),
        )
        seen = [c.request for c in rsps.calls]
        timeouts = [c.request.req_kwargs.get("timeout") for c in rsps.calls]
    assert rc == 0
    tickers_url = next(r.url for r in seen if "/v3/reference/tickers" in str(r.url))
    assert "limit=1000" in str(tickers_url)
    assert set(timeouts) == {30.0}
