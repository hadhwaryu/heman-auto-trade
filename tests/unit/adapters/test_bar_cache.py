"""scanner/adapters/bar_cache.py: immutable raw daily Parquet files + meta.json (SPEC §2.1, §21).

Layout: <root>/cache/bars/YYYY/MM/DD.parquet and <root>/cache/meta.json.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from scanner.adapters.bar_cache import BarCache

COLUMNS = ["date", "ticker", "cik", "open", "high", "low", "close", "volume", "vwap"]
D1, D2, D3 = date(2026, 9, 23), date(2026, 9, 24), date(2026, 9, 25)


def day_frame(d: date, rows: list[tuple[str, str | None, float, int]]) -> pd.DataFrame:
    return pd.DataFrame(
        [(d, t, c, px, px * 1.01, px * 0.99, px, v, px) for (t, c, px, v) in rows],
        columns=COLUMNS,
    ).astype({"volume": "int64"})


def test_day_path_layout(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    expected = tmp_path / "cache" / "bars" / "2026" / "09" / "05.parquet"
    assert cache.day_path(date(2026, 9, 5)) == expected
    assert cache.day_path(date(2026, 12, 31)) == tmp_path / "cache/bars/2026/12/31.parquet"


def test_write_then_read_round_trip(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    df = day_frame(D1, [("AAA", "0000000001", 50.0, 1_000_000), ("BBB", None, 12.5, 30)])
    assert not cache.has_day(D1)
    cache.write_day(D1, df)
    assert cache.has_day(D1)
    assert cache.day_path(D1).exists()
    out = cache.read_days([D1])
    assert list(out.columns) == COLUMNS
    assert out["date"].tolist() == [D1, D1]
    assert all(type(d) is date for d in out["date"])
    assert out["ticker"].tolist() == ["AAA", "BBB"]
    assert out["cik"].iloc[0] == "0000000001"
    assert pd.isna(out["cik"].iloc[1])
    assert out["close"].tolist() == pytest.approx([50.0, 12.5])
    assert out["volume"].tolist() == [1_000_000, 30]
    assert pd.api.types.is_integer_dtype(out["volume"])


def test_raw_files_are_immutable(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    cache.write_day(D1, day_frame(D1, [("AAA", None, 50.0, 1)]))
    original = cache.day_path(D1).read_bytes()
    with pytest.raises(FileExistsError):
        cache.write_day(D1, day_frame(D1, [("AAA", None, 99.0, 2)]))
    assert cache.day_path(D1).read_bytes() == original


def test_read_days_concatenates_in_date_order(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    for d, px in ((D1, 10.0), (D2, 11.0), (D3, 12.0)):
        cache.write_day(d, day_frame(d, [("AAA", None, px, 1)]))
    out = cache.read_days([D3, D1, D2])
    assert out["date"].tolist() == [D1, D2, D3]
    assert out["close"].tolist() == pytest.approx([10.0, 11.0, 12.0])


def test_read_days_subset(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    for d in (D1, D2, D3):
        cache.write_day(d, day_frame(d, [("AAA", None, 10.0, 1)]))
    assert cache.read_days([D2])["date"].tolist() == [D2]


def test_read_missing_day_raises(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    cache.write_day(D1, day_frame(D1, [("AAA", None, 10.0, 1)]))
    with pytest.raises(FileNotFoundError):
        cache.read_days([D1, D2])


def test_cached_days_ascending(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    assert cache.cached_days() == []
    for d in (D3, date(2025, 12, 31), D1):
        cache.write_day(d, day_frame(d, [("AAA", None, 10.0, 1)]))
    assert cache.cached_days() == [date(2025, 12, 31), D1, D3]


def test_write_empty_day(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    cache.write_day(D1, pd.DataFrame(columns=COLUMNS))
    assert cache.has_day(D1)
    assert cache.read_days([D1]).empty


# =========================================================================== meta


def test_meta_default_when_absent(tmp_path: Path) -> None:
    assert BarCache(tmp_path).read_meta() == {
        "schema_version": 1,
        "splits": [],
        "ticker_changes": [],
        "reference": {},
        "last_split_check": None,
    }


def test_meta_round_trip(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    meta = {
        "schema_version": 1,
        "splits": [
            {
                "id": "S1",
                "ticker": "ABC",
                "execution_date": "2026-09-24",
                "split_from": "1",
                "split_to": "2",
            }
        ],
        "ticker_changes": [
            {"cik": "0000123456", "old_ticker": "ABC", "new_ticker": "XYZ", "date": "2026-09-23"}
        ],
        "reference": {"AAPL": {"cik": "0000320193", "type": "CS"}},
        "last_split_check": "2026-09-25",
    }
    cache.write_meta(meta)
    assert (tmp_path / "cache" / "meta.json").exists()
    assert cache.read_meta() == meta


def test_meta_decimal_stored_as_string(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    meta = cache.read_meta()
    meta["reference"] = {"AAPL": {"market_cap": Decimal("3791234567890.25")}}
    cache.write_meta(meta)
    raw = json.loads((tmp_path / "cache" / "meta.json").read_text(encoding="utf-8"))
    assert raw["reference"]["AAPL"]["market_cap"] == "3791234567890.25"
    back = cache.read_meta()["reference"]["AAPL"]["market_cap"]
    assert Decimal(back) == Decimal("3791234567890.25")


def test_meta_json_is_stable_and_sorted(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    meta = {
        "schema_version": 1,
        "splits": [],
        "ticker_changes": [],
        "reference": {"ZZZ": {"b": 1, "a": 2}, "AAA": {"y": 1, "x": 2}},
        "last_split_check": None,
    }
    cache.write_meta(meta)
    first = (tmp_path / "cache" / "meta.json").read_bytes()
    text = first.decode("utf-8")
    assert text.index('"AAA"') < text.index('"ZZZ"')
    assert (
        text.index('"last_split_check"')
        < text.index('"reference"')
        < text.index('"schema_version"')
    )
    cache.write_meta(dict(reversed(list(meta.items()))))
    assert (tmp_path / "cache" / "meta.json").read_bytes() == first


def test_meta_can_be_overwritten(tmp_path: Path) -> None:
    cache = BarCache(tmp_path)
    m = cache.read_meta()
    m["last_split_check"] = "2026-09-24"
    cache.write_meta(m)
    m["last_split_check"] = "2026-09-25"
    cache.write_meta(m)
    assert cache.read_meta()["last_split_check"] == "2026-09-25"
