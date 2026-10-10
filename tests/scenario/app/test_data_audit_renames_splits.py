"""T1 audit findings 1-4: renames and splits across reused tickers and catch-up/bootstrap.

SPEC §5: key the cache on ticker + CIK (history survives ticker changes); back-adjust
for splits of the security itself, never another company that later reuses the ticker.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd

from scanner.adapters.bar_cache import BarCache
from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.data_update import bootstrap, load_history, update
from scanner.ports.types import Split, TickerChange
from tests.fakes.clock import FrozenClock
from tests.fakes.market import FakeMarket, bar, info

CAL = XnysCalendar()
D1, D2, D3, D4, D5 = (date(2026, 9, d) for d in (21, 22, 23, 24, 25))
COLUMNS = ["date", "ticker", "cik", "open", "high", "low", "close", "volume", "vwap"]
CIK = "0000123456"
OTH = "0000000777"


def after_close(d: date) -> FrozenClock:
    return FrozenClock(datetime(d.year, d.month, d.day, 22, 0, tzinfo=UTC))  # 18:00 EDT


def write(cache: BarCache, d: date, rows: list[tuple[str, str | None, float]]) -> None:
    recs = [{**bar(d, t, px), "cik": cik} for (t, cik, px) in rows]
    cache.write_day(d, pd.DataFrame(recs, columns=COLUMNS))


def closes(df: pd.DataFrame, key: str) -> list[float]:
    return [float(x) for x in df[df["key"] == key].sort_values("date")["close"]]


def test_split_of_a_reused_ticker_adjusts_only_its_new_owner(tmp_path: Path) -> None:
    # Company CIK traded as ABC on D1-D2, renamed XYZ on D3. Company OTH took ABC from D3
    # and did a 2:1 split on D5. CIK's history must not get a fake 2:1 crash.
    cache = BarCache(tmp_path)
    write(cache, D1, [("ABC", None, 100.0)])
    write(cache, D2, [("ABC", None, 100.0)])
    write(cache, D3, [("XYZ", CIK, 100.0), ("ABC", OTH, 40.0)])
    write(cache, D4, [("XYZ", CIK, 100.0), ("ABC", OTH, 40.0)])
    write(cache, D5, [("XYZ", CIK, 100.0), ("ABC", OTH, 20.0)])
    meta = cache.read_meta()
    meta["ticker_changes"] = [
        {"cik": CIK, "old_ticker": "ABC", "new_ticker": "XYZ", "date": D3.isoformat()}
    ]
    meta["splits"] = [
        {"id": "S1", "ticker": "ABC", "execution_date": D5.isoformat(),
         "split_from": "1", "split_to": "2"}
    ]  # fmt: skip
    cache.write_meta(meta)
    df = load_history(cache, CAL, D5, 5)
    assert closes(df, CIK) == [100.0, 100.0, 100.0, 100.0, 100.0]
    assert closes(df, OTH) == [20.0, 20.0, 20.0]  # 40/2, 40/2, 20


def test_rename_inside_a_multi_day_catch_up_is_recorded(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    write(cache, D1, [("OLD1", None, 10.0), ("KEEP", None, 10.0)])
    market = FakeMarket(
        days={
            D2: [bar(D2, "OLD1", 10.0), bar(D2, "KEEP", 10.0)],
            D3: [bar(D3, "NEW1", 10.0), bar(D3, "KEEP", 10.0)],
            D4: [bar(D4, "NEW1", 10.0), bar(D4, "KEEP", 10.0)],
            D5: [bar(D5, "NEW1", 10.0), bar(D5, "KEEP", 10.0)],
        },
        tickers=[info("NEW1", CIK), info("KEEP", "0000000009")],
        changes={"NEW1": [TickerChange(CIK, "OLD1", "NEW1", D3)]},
    )
    result = update(cache, market, CAL, after_close(D5))
    assert result.fetched == [D2, D3, D4, D5]
    assert market.calls_to("ticker_changes") == [("NEW1",)]
    assert len(cache.read_meta()["ticker_changes"]) == 1


def test_bootstrap_records_ticker_changes_so_history_is_one_key(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    market = FakeMarket(
        days={
            D1: [bar(D1, "OLD1", 10.0)],
            D2: [bar(D2, "OLD1", 10.0)],
            D3: [bar(D3, "NEW1", 10.0)],
            D4: [bar(D4, "NEW1", 10.0)],
            D5: [bar(D5, "NEW1", 10.0)],
        },
        tickers=[info("NEW1", CIK)],
        changes={"NEW1": [TickerChange(CIK, "OLD1", "NEW1", D3)]},
    )
    bootstrap(cache, market, CAL, after_close(D5), 5)
    assert market.calls_to("ticker_changes") == [("NEW1",)]
    df = load_history(cache, CAL, D5, 5)
    assert set(df["key"]) == {CIK}
    assert len(df) == 5


def test_recorded_change_outranks_todays_owner_cik_on_old_rows(tmp_path: Path) -> None:
    # Today's reference says ABC belongs to OTH (a new owner), but on D1-D2 ABC was the
    # company now called XYZ (CIK), which renamed on D3. Bootstrap stamps today's CIK; the
    # recorded ticker change must still win for rows before the change date.
    cache = BarCache(tmp_path)
    market = FakeMarket(
        days={
            D1: [bar(D1, "ABC", 10.0)],
            D2: [bar(D2, "ABC", 10.0)],
            D3: [bar(D3, "XYZ", 10.0)],
        },
        tickers=[info("ABC", OTH), info("XYZ", CIK)],
        changes={"XYZ": [TickerChange(CIK, "ABC", "XYZ", D3)]},
    )
    bootstrap(cache, market, CAL, after_close(D3), 3)
    df = load_history(cache, CAL, D3, 3)
    assert list(df.sort_values("date")["key"]) == [CIK, CIK, CIK]


def test_split_on_a_renamed_security_adjusts_its_old_ticker_rows(tmp_path: Path) -> None:
    # Same company: OLD1 (D1-D2) -> NEW1 (D3+); NEW1 splits 2:1 on D4.
    cache = BarCache(tmp_path)
    write(cache, D1, [("OLD1", None, 100.0)])
    write(cache, D2, [("OLD1", None, 100.0)])
    write(cache, D3, [("NEW1", CIK, 100.0)])
    write(cache, D4, [("NEW1", CIK, 50.0)])
    write(cache, D5, [("NEW1", CIK, 50.0)])
    meta = cache.read_meta()
    meta["ticker_changes"] = [
        {"cik": CIK, "old_ticker": "OLD1", "new_ticker": "NEW1", "date": D3.isoformat()}
    ]
    meta["splits"] = [
        {"id": "S2", "ticker": "NEW1", "execution_date": D4.isoformat(),
         "split_from": "1", "split_to": "2"}
    ]  # fmt: skip
    cache.write_meta(meta)
    assert closes(load_history(cache, CAL, D5, 5), CIK) == [50.0] * 5


def test_duplicate_split_id_in_one_response_is_applied_once(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    for d, px in ((D1, 100.0), (D2, 100.0), (D3, 100.0)):
        write(cache, d, [("ABC", CIK, px)])
    write(cache, D4, [("ABC", CIK, 50.0)])
    split = Split("S-ABC", "ABC", D4, Decimal("1"), Decimal("2"))
    market = FakeMarket(
        days={D5: [bar(D5, "ABC", 50.0)]}, tickers=[info("ABC", CIK)], splits=[split, split]
    )
    update(cache, market, CAL, after_close(D5))
    assert len(cache.read_meta()["splits"]) == 1
    assert closes(load_history(cache, CAL, D5, 5), CIK)[0] == 50.0  # not 25
