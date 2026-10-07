"""Scenario: cache -> nightly update -> point-in-time history load (SPEC §5 splits, ticker
changes, no look-ahead).

Meta (splits, ticker changes) is populated through `update` with a FakeMarket so these tests do
not depend on the meta.json record format.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

import pandas as pd
import pytest

from scanner.adapters.bar_cache import BarCache
from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.data_update import load_history, update
from scanner.ports.types import Split, TickerChange
from tests.fakes.clock import FrozenClock
from tests.fakes.market import FakeMarket, bar, info

CAL = XnysCalendar()
D1, D2, D3, D4, D5 = (date(2026, 9, d) for d in (21, 22, 23, 24, 25))
COLUMNS = ["date", "ticker", "cik", "open", "high", "low", "close", "volume", "vwap"]
OUT_COLUMNS = ["date", "key", "ticker", "open", "high", "low", "close", "volume"]
CIK = "0000123456"
OTH_CIK = "0000000777"


def after_close(d: date) -> FrozenClock:
    return FrozenClock(datetime(d.year, d.month, d.day, 22, 0, tzinfo=UTC))  # 18:00 EDT


def write(cache: BarCache, d: date, rows: list[tuple[str, str | None, float, int]]) -> None:
    recs = [{**bar(d, t, px, vol), "cik": cik} for (t, cik, px, vol) in rows]
    cache.write_day(d, pd.DataFrame(recs, columns=COLUMNS))


def series(df: pd.DataFrame, key: str, col: str) -> list[float]:
    sub = df[df["key"] == key].sort_values("date")
    return [float(x) for x in sub[col]]


# =========================================================================== 2:1 split


@pytest.fixture
def split_cache(tmp_path: Path) -> BarCache:
    # ABC raw closes: D1 100, D2 104, D3 108 (pre-split), D4 55, D5 56 (post 2:1 split on D4).
    cache = BarCache(tmp_path)
    write(cache, D1, [("ABC", CIK, 100.0, 1_000_000)])
    write(cache, D2, [("ABC", CIK, 104.0, 1_100_000)])
    write(cache, D3, [("ABC", CIK, 108.0, 1_200_000)])
    write(cache, D4, [("ABC", CIK, 55.0, 2_600_000)])
    market = FakeMarket(
        days={D5: [bar(D5, "ABC", 56.0, 2_700_000)]},
        tickers=[info("ABC", CIK)],
        splits=[Split("S-ABC", "ABC", D4, Decimal("1"), Decimal("2"))],
    )
    result = update(cache, market, CAL, after_close(D5))
    assert result.fetched == [D5]
    return cache


def test_split_halves_history_before_split_day(split_cache: BarCache) -> None:
    df = load_history(split_cache, CAL, D5, 5)
    assert list(df.columns) == OUT_COLUMNS
    assert sorted(df["date"]) == [D1, D2, D3, D4, D5]
    # pre-split closes / 2: 100 -> 50, 104 -> 52, 108 -> 54; D4, D5 unchanged
    assert series(df, CIK, "close") == pytest.approx([50.0, 52.0, 54.0, 55.0, 56.0])
    # volume x 2 before D4
    assert series(df, CIK, "volume") == [2_000_000, 2_200_000, 2_400_000, 2_600_000, 2_700_000]


def test_split_leaves_no_fake_crash(split_cache: BarCache) -> None:
    closes = series(load_history(split_cache, CAL, D5, 5), CIK, "close")
    day_changes = [b / a - 1 for a, b in pairwise(closes)]
    # Real move into the split day: 54 -> 55 = +1.85%, not 108 -> 55 = -49%
    assert day_changes[2] == pytest.approx(55 / 54 - 1)
    assert min(day_changes) > -0.05


def test_split_not_applied_before_its_date(split_cache: BarCache) -> None:
    # as_of D3: the D4 split is in the future -> raw prices (no look-ahead).
    df = load_history(split_cache, CAL, D3, 3)
    assert sorted(df["date"]) == [D1, D2, D3]
    assert series(df, CIK, "close") == pytest.approx([100.0, 104.0, 108.0])
    assert series(df, CIK, "volume") == [1_000_000, 1_100_000, 1_200_000]


def test_split_on_as_of_is_applied(split_cache: BarCache) -> None:
    df = load_history(split_cache, CAL, D4, 2)
    assert sorted(df["date"]) == [D3, D4]
    assert series(df, CIK, "close") == pytest.approx([54.0, 55.0])


def test_reads_only_the_window_never_after_as_of(split_cache: BarCache) -> None:
    # Corrupt D5's file: loading as_of D3 must not touch it.
    split_cache.day_path(D5).write_bytes(b"not a parquet file")
    df = load_history(split_cache, CAL, D3, 2)
    assert sorted(df["date"]) == [D2, D3]
    assert D5 not in set(df["date"])


# =========================================================================== rename + split


def test_rename_keeps_history_and_split_under_new_ticker_adjusts_old_rows(
    tmp_path: Path,
) -> None:
    # ABC (no cik in old rows) renamed to XYZ on D3; XYZ splits 2:1 on D4. OTH trades all week.
    cache = BarCache(tmp_path)
    write(cache, D1, [("ABC", None, 100.0, 1_000), ("OTH", OTH_CIK, 20.0, 500)])
    write(cache, D2, [("ABC", None, 102.0, 1_000), ("OTH", OTH_CIK, 21.0, 500)])
    market = FakeMarket(
        days={
            D3: [bar(D3, "XYZ", 104.0, 1_000), bar(D3, "OTH", 22.0, 500)],
            D4: [bar(D4, "XYZ", 53.0, 2_000), bar(D4, "OTH", 23.0, 500)],
            D5: [bar(D5, "XYZ", 54.0, 2_000), bar(D5, "OTH", 24.0, 500)],
        },
        tickers=[info("XYZ", CIK), info("OTH", OTH_CIK)],
        splits=[Split("S-XYZ", "XYZ", D4, Decimal("1"), Decimal("2"))],
        changes={"XYZ": [TickerChange(CIK, "ABC", "XYZ", D3)]},
    )
    for d in (D3, D4, D5):
        update(cache, market, CAL, after_close(d))
    # XYZ first appeared on D3 -> exactly one lookup.
    assert market.calls_to("ticker_changes") == [("XYZ",)]

    df = load_history(cache, CAL, D5, 5)
    assert set(df["key"]) == {CIK, OTH_CIK}
    abc = df[df["key"] == CIK].sort_values("date")
    assert abc["ticker"].tolist() == ["ABC", "ABC", "XYZ", "XYZ", "XYZ"]
    # continuous, split-adjusted: 100/2, 102/2, 104/2, 53, 54
    assert series(df, CIK, "close") == pytest.approx([50.0, 51.0, 52.0, 53.0, 54.0])
    assert series(df, CIK, "volume") == [2_000, 2_000, 2_000, 2_000, 2_000]
    # OTH untouched by XYZ's split
    assert series(df, OTH_CIK, "close") == pytest.approx([20.0, 21.0, 22.0, 23.0, 24.0])


def test_rename_history_point_in_time(tmp_path: Path) -> None:
    # Before the rename date, the old rows still load (as one key) and no split applies.
    cache = BarCache(tmp_path)
    write(cache, D1, [("ABC", None, 100.0, 1_000)])
    write(cache, D2, [("ABC", None, 102.0, 1_000)])
    market = FakeMarket(
        days={D3: [bar(D3, "XYZ", 104.0, 1_000)]},
        tickers=[info("XYZ", CIK)],
        changes={"XYZ": [TickerChange(CIK, "ABC", "XYZ", D3)]},
    )
    update(cache, market, CAL, after_close(D3))
    df = load_history(cache, CAL, D3, 3)
    assert set(df["key"]) == {CIK}
    assert series(df, CIK, "close") == pytest.approx([100.0, 102.0, 104.0])
