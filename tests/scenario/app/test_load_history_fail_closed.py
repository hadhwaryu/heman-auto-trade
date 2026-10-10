"""load_history fails closed on a hole in the cache (review decision, SPEC §12.1 item 4).

A missing session inside the requested window is missing market data, not a shorter
history, so loading raises instead of silently returning fewer sessions.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from scanner.adapters.bar_cache import BarCache
from scanner.adapters.market_calendar import XnysCalendar
from scanner.app.data_update import load_history

CAL = XnysCalendar()
D1, D2, D3, D4, D5 = (date(2026, 9, d) for d in (21, 22, 23, 24, 25))


def _day(d: date) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "date": [d],
            "ticker": ["AAA"],
            "cik": ["0000000001"],
            "open": [10.0],
            "high": [11.0],
            "low": [9.5],
            "close": [10.5],
            "volume": [1000],
            "vwap": [10.4],
        }
    )


def _cache(tmp_path: Path, days: list[date]) -> BarCache:
    cache = BarCache(tmp_path)
    for d in days:
        cache.write_day(d, _day(d))
    return cache


def test_full_window_loads(tmp_path: Path) -> None:
    out = load_history(_cache(tmp_path, [D3, D4, D5]), CAL, D5, 3)
    assert list(out["date"]) == [D3, D4, D5]


def test_window_longer_than_cache_raises(tmp_path: Path) -> None:
    # 5 sessions requested, only 3 cached (D1, D2 missing).
    with pytest.raises(FileNotFoundError):
        load_history(_cache(tmp_path, [D3, D4, D5]), CAL, D5, 5)


def test_hole_inside_window_raises(tmp_path: Path) -> None:
    # D4 missing in the middle of the window.
    with pytest.raises(FileNotFoundError):
        load_history(_cache(tmp_path, [D1, D2, D3, D5]), CAL, D5, 5)


def test_later_days_in_cache_are_never_read(tmp_path: Path) -> None:
    # as_of = D3: D4 and D5 exist but must not appear (no look-ahead).
    out = load_history(_cache(tmp_path, [D1, D2, D3, D4, D5]), CAL, D3, 3)
    assert max(out["date"]) == D3
    assert len(out) == 3
