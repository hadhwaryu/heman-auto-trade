"""scanner/app/data_update.py: bootstrap, nightly incremental update, session readiness (T1).

SPEC §2.1 (Parquet cache on `state`), §3 (holiday/DST guards), §5 (splits, ticker changes),
§21 (incremental cache). Uses the real XNYS calendar (local data, no network), a FrozenClock
and a recording FakeMarket.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import responses

from scanner.adapters.bar_cache import BarCache
from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.data_update import (
    UpdateResult,
    bootstrap,
    latest_completed_session,
    main,
    update,
)
from scanner.ports.types import Split, TickerChange
from tests.fakes.clock import FrozenClock
from tests.fakes.market import FakeMarket, bar, info

CAL = XnysCalendar()
READY = time(17, 0)
D1, D2, D3, D4, D5 = (date(2026, 9, d) for d in (21, 22, 23, 24, 25))  # Mon..Fri
COLUMNS = ["date", "ticker", "cik", "open", "high", "low", "close", "volume", "vwap"]


def utc(y: int, m: int, d: int, hh: int, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=UTC)


def seed(cache: BarCache, days: list[date], tickers: tuple[str, ...] = ("AAA", "BBB")) -> None:
    for d in days:
        rows = [{**bar(d, t, 50.0 + i), "cik": None} for i, t in enumerate(tickers)]
        cache.write_day(d, pd.DataFrame(rows, columns=COLUMNS))


def as_date(x: Any) -> date:
    return x if isinstance(x, date) else date.fromisoformat(str(x))


# ================================================================ latest_completed_session


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        # Ordinary Friday 2026-09-25 (EDT, UTC-4): 17:00 ET = 21:00 UTC
        (utc(2026, 9, 25, 21, 0), D5),               # exactly 17:00 ET -> today
        (utc(2026, 9, 25, 20, 59), D4),              # 16:59 ET -> previous session
        (utc(2026, 9, 25, 22, 0), D5),
        (utc(2026, 9, 26, 3, 30), D5),               # Fri 23:30 ET (UTC already Saturday)
        # DST start: Monday 2026-03-09 is EDT (UTC-4)
        (utc(2026, 3, 9, 21, 0), date(2026, 3, 9)),  # 17:00 EDT
        (utc(2026, 3, 9, 20, 59), date(2026, 3, 6)),  # 16:59 EDT -> Friday
        # DST end: Monday 2026-11-02 is EST (UTC-5): 17:00 ET = 22:00 UTC
        (utc(2026, 11, 2, 22, 0), date(2026, 11, 2)),
        (utc(2026, 11, 2, 21, 59), date(2026, 10, 30)),  # 16:59 EST -> Friday
        (utc(2026, 11, 2, 21, 0), date(2026, 10, 30)),   # 16:00 EST (would be 17:00 EDT)
        # Weekend and holidays -> the previous session whatever the time
        (utc(2026, 9, 26, 22, 0), D5),               # Saturday
        (utc(2026, 9, 27, 23, 0), D5),               # Sunday
        (utc(2026, 11, 26, 23, 0), date(2026, 11, 25)),  # Thanksgiving 18:00 EST
        (utc(2026, 11, 27, 22, 0), date(2026, 11, 27)),  # early-close day, 17:00 EST
        (utc(2026, 11, 27, 21, 59), date(2026, 11, 25)),  # 16:59 EST, skips Thanksgiving
        (utc(2026, 9, 28, 13, 0), D5),               # Monday 09:00 ET -> Friday
    ],
)
def test_latest_completed_session(now: datetime, expected: date) -> None:
    assert latest_completed_session(now, CAL, READY) == expected


def test_latest_completed_session_respects_ready_time_argument() -> None:
    now = utc(2026, 9, 25, 20, 30)  # 16:30 EDT
    assert latest_completed_session(now, CAL, time(16, 30)) == D5
    assert latest_completed_session(now, CAL, time(16, 31)) == D4


# =========================================================================== bootstrap


def test_bootstrap_fetches_n_sessions_ending_at_latest(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    market = FakeMarket(tickers=[info("AAA", "0000000001")])
    clock = FrozenClock(utc(2026, 9, 25, 22, 0))  # Fri 18:00 EDT
    fetched = bootstrap(cache, market, CAL, clock, 5)
    assert fetched == [D1, D2, D3, D4, D5]
    assert market.grouped_days() == [D1, D2, D3, D4, D5]
    assert cache.cached_days() == [D1, D2, D3, D4, D5]


def test_bootstrap_is_resumable_and_idempotent(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D2, D4])  # an interrupted earlier run
    market = FakeMarket()
    clock = FrozenClock(utc(2026, 9, 25, 22, 0))
    assert bootstrap(cache, market, CAL, clock, 5) == [D1, D3, D5]
    assert sorted(market.grouped_days()) == [D1, D3, D5]
    again = FakeMarket()
    assert bootstrap(cache, again, CAL, clock, 5) == []
    assert again.grouped_days() == []


def test_bootstrap_never_fetches_a_holiday(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    market = FakeMarket()
    clock = FrozenClock(utc(2026, 11, 27, 23, 0))  # Fri after Thanksgiving, 18:00 EST
    fetched = bootstrap(cache, market, CAL, clock, 3)
    assert fetched == [date(2026, 11, 24), date(2026, 11, 25), date(2026, 11, 27)]
    assert date(2026, 11, 26) not in market.grouped_days()


def test_bootstrap_before_ready_time_stops_at_previous_session(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    market = FakeMarket()
    clock = FrozenClock(utc(2026, 9, 25, 20, 59))  # 16:59 EDT
    assert bootstrap(cache, market, CAL, clock, 2) == [D3, D4]


def test_bootstrap_sets_cik_from_reference_tickers(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    market = FakeMarket(tickers=[info("AAA", "0000000001")], default_tickers=("AAA", "ZZZ"))
    bootstrap(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22, 0)), 1)
    df = cache.read_days([D5])
    assert list(df.columns) == COLUMNS
    by_ticker = dict(zip(df["ticker"], df["cik"], strict=True))
    assert by_ticker["AAA"] == "0000000001"
    assert pd.isna(by_ticker["ZZZ"])  # unknown ticker: no cik


def test_bootstrap_writes_reference_meta(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    market = FakeMarket(tickers=[info("AAA", "0000000001"), info("TSM", "0001046179", "ADRC",
                                                                 "XNYS")])
    bootstrap(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22, 0)), 1)
    ref = cache.read_meta()["reference"]
    assert "AAA" in ref
    assert "TSM" in ref
    assert "0001046179" in json.dumps(ref)


# =========================================================================== update


@pytest.mark.parametrize(
    "now",
    [
        utc(2026, 11, 26, 23, 0),  # Thanksgiving
        utc(2026, 12, 25, 23, 0),  # Christmas
        utc(2026, 9, 7, 22, 0),    # Labor Day
        utc(2026, 9, 26, 22, 0),   # Saturday
        utc(2026, 9, 27, 22, 0),   # Sunday
    ],
)
def test_update_on_non_session_makes_no_market_call(tmp_path: Path, now: datetime) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [date(2026, 9, 4)])
    meta_before = cache.read_meta()
    market = FakeMarket()
    result = update(cache, market, CAL, FrozenClock(now))
    assert isinstance(result, UpdateResult)
    assert result.fetched == []
    assert result.skipped_reason == "not a session"
    assert market.calls == []
    assert cache.cached_days() == [date(2026, 9, 4)]
    assert cache.read_meta() == meta_before


def test_update_catches_up_a_gap(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D1, D2])
    market = FakeMarket()
    result = update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22, 0)))
    assert result.fetched == [D3, D4, D5]
    assert result.skipped_reason is None
    assert market.grouped_days() == [D3, D4, D5]
    assert cache.cached_days() == [D1, D2, D3, D4, D5]


def test_update_gap_across_a_holiday(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [date(2026, 11, 24)])
    market = FakeMarket()
    result = update(cache, market, CAL, FrozenClock(utc(2026, 11, 30, 23, 0)))
    assert result.fetched == [date(2026, 11, 25), date(2026, 11, 27), date(2026, 11, 30)]
    assert date(2026, 11, 26) not in market.grouped_days()


def test_update_before_ready_time_waits_for_todays_bars(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D3])
    market = FakeMarket()
    result = update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 20, 59)))  # 16:59 EDT
    assert result.fetched == [D4]
    assert D5 not in market.grouped_days()


def test_update_exactly_at_ready_time_fetches_today(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D4])
    market = FakeMarket()
    result = update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 21, 0)))  # 17:00 EDT
    assert result.fetched == [D5]


def test_update_is_idempotent(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D3])
    clock = FrozenClock(utc(2026, 9, 25, 22, 0))
    update(cache, FakeMarket(), CAL, clock)
    again = FakeMarket()
    result = update(cache, again, CAL, clock)
    assert result.fetched == []
    assert again.grouped_days() == []


def test_update_refreshes_reference_and_sets_cik(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D4])
    market = FakeMarket(tickers=[info("AAA", "0000000001")])
    update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22, 0)))
    assert len(market.calls_to("list_tickers")) == 1
    assert "AAA" in cache.read_meta()["reference"]
    df = cache.read_days([D5])
    by_ticker = dict(zip(df["ticker"], df["cik"], strict=True))
    assert by_ticker["AAA"] == "0000000001"
    assert pd.isna(by_ticker["BBB"])


def test_update_checks_splits_since_first_cached_day_then_last_check(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D2, D3])
    split = Split("S-1", "AAA", D4, Decimal("1"), Decimal("2"))
    market = FakeMarket(splits=[split])
    update(cache, market, CAL, FrozenClock(utc(2026, 9, 24, 22, 0)))
    assert market.calls_to("splits") == [(D2,)]  # no last_split_check yet -> first cached day
    meta = cache.read_meta()
    assert meta["last_split_check"] is not None
    stored = as_date(meta["last_split_check"])
    assert D2 <= stored <= D4
    assert len(meta["splits"]) == 1
    assert "S-1" in json.dumps(meta["splits"])

    market2 = FakeMarket(splits=[split, Split("S-2", "BBB", D5, Decimal("10"), Decimal("1"))])
    update(cache, market2, CAL, FrozenClock(utc(2026, 9, 25, 22, 0)))
    assert market2.calls_to("splits") == [(stored,)]
    meta2 = cache.read_meta()
    assert len(meta2["splits"]) == 2  # S-1 deduped by id, S-2 appended
    text = json.dumps(meta2["splits"])
    assert "S-1" in text
    assert "S-2" in text


def test_update_looks_up_ticker_changes_for_new_tickers_only(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D4], tickers=("OLD1", "KEEP"))
    change = TickerChange("0000123456", "OLD1", "NEW1", D5)
    market = FakeMarket(
        days={D5: [bar(D5, "NEW1", 20.0), bar(D5, "KEEP", 30.0)]},
        tickers=[info("NEW1", "0000123456"), info("KEEP", "0000000002")],
        changes={"NEW1": [change]},
    )
    update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22, 0)))
    assert market.calls_to("ticker_changes") == [("NEW1",)]
    changes = cache.read_meta()["ticker_changes"]
    assert len(changes) == 1
    text = json.dumps(changes)
    assert "OLD1" in text
    assert "NEW1" in text
    assert "0000123456" in text


def test_update_no_ticker_change_lookup_when_tickers_unchanged(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    seed(cache, [D4])
    market = FakeMarket()
    update(cache, market, CAL, FrozenClock(utc(2026, 9, 25, 22, 0)))
    assert market.calls_to("ticker_changes") == []
    assert cache.read_meta()["ticker_changes"] == []


# =========================================================================== CLI


@pytest.mark.parametrize("command", ["bootstrap", "update"])
def test_cli_without_key_exits_1_without_requests(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        try:
            rc = main([command, "--root", str(tmp_path)])
        except SystemExit as exc:
            rc = exc.code
        assert len(rsps.calls) == 0
    assert rc == 1
    assert not (tmp_path / "cache" / "bars").exists()


def test_cli_with_empty_key_exits_1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MASSIVE_API_KEY", "")
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        try:
            rc = main(["update", "--root", str(tmp_path)])
        except SystemExit as exc:
            rc = exc.code
        assert len(rsps.calls) == 0
    assert rc == 1


def test_cli_rejects_unknown_command(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as ei:
        main(["explode", "--root", str(tmp_path)])
    assert ei.value.code != 0
