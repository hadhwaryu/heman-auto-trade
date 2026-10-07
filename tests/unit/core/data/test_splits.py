"""scanner/core/data/splits.py: split back-adjustment (SPEC §5 "Splits", no look-ahead).

For each split with execution_date <= as_of, rows dated before execution_date get
open/high/low/close / ratio and volume * ratio (rounded half-even to int). Splits compound.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from scanner.core.data.splits import adjust_for_splits
from scanner.ports.types import Split

D1, D2, D3, D4, D5 = (date(2026, 9, d) for d in (21, 22, 23, 24, 25))


def bars(rows: list[tuple[date, float, float, float, float, int]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["date", "open", "high", "low", "close", "volume"])


def split(execution_date: date, split_from: str, split_to: str, sid: str = "S1") -> Split:
    return Split(sid, "ABC", execution_date, Decimal(split_from), Decimal(split_to))


def test_two_for_one_halves_prices_and_doubles_volume() -> None:
    # Raw (unadjusted) bars; 2:1 split executes on D3 (first post-split bar).
    raw = bars(
        [
            (D1, 98.0, 101.0, 97.0, 100.0, 1_000_000),
            (D2, 100.0, 105.0, 99.0, 104.0, 1_200_000),
            (D3, 52.5, 54.0, 51.0, 53.0, 2_500_000),
        ]
    )
    out = adjust_for_splits(raw, [split(D3, "1", "2")], as_of=D3)
    # D1: 98/2=49, 101/2=50.5, 97/2=48.5, 100/2=50, vol 1,000,000*2 = 2,000,000
    # D2: 100/2=50, 105/2=52.5, 99/2=49.5, 104/2=52, vol 1,200,000*2 = 2,400,000
    # D3 unchanged.
    assert out["open"].tolist() == pytest.approx([49.0, 50.0, 52.5])
    assert out["high"].tolist() == pytest.approx([50.5, 52.5, 54.0])
    assert out["low"].tolist() == pytest.approx([48.5, 49.5, 51.0])
    assert out["close"].tolist() == pytest.approx([50.0, 52.0, 53.0])
    assert [int(v) for v in out["volume"]] == [2_000_000, 2_400_000, 2_500_000]


def test_two_for_one_has_no_fake_crash() -> None:
    raw = bars(
        [
            (D1, 100.0, 101.0, 99.0, 100.0, 1_000_000),
            (D2, 104.0, 105.0, 103.0, 104.0, 1_000_000),
            (D3, 52.5, 54.0, 51.0, 53.0, 2_000_000),
        ]
    )
    raw_change = raw["close"].iloc[2] / raw["close"].iloc[1] - 1
    assert raw_change == pytest.approx(53 / 104 - 1)  # -49.04%: the fake crash in raw data
    out = adjust_for_splits(raw, [split(D3, "1", "2")], as_of=D3)
    change = out["close"].iloc[2] / out["close"].iloc[1] - 1
    # Real move: 52 -> 53 = +1.923%
    assert change == pytest.approx(53 / 52 - 1)
    assert change > 0


def test_one_for_ten_reverse_split() -> None:
    # 1-for-10: split_from 10, split_to 1 -> ratio 0.1. Prices x10, volume x0.1.
    raw = bars(
        [
            (D1, 2.5, 2.6, 2.4, 2.5, 1_000_005),
            (D2, 2.6, 2.7, 2.5, 2.7, 1_000_015),
            (D3, 27.0, 28.0, 26.5, 27.5, 90_000),
        ]
    )
    out = adjust_for_splits(raw, [split(D3, "10", "1")], as_of=D3)
    assert out["close"].tolist() == pytest.approx([25.0, 27.0, 27.5])
    assert out["open"].tolist() == pytest.approx([25.0, 26.0, 27.0])
    assert out["high"].tolist() == pytest.approx([26.0, 27.0, 28.0])
    assert out["low"].tolist() == pytest.approx([24.0, 25.0, 26.5])
    # 1,000,005 * 0.1 = 100,000.5 -> half-even -> 100,000
    # 1,000,015 * 0.1 = 100,001.5 -> half-even -> 100,002
    assert [int(v) for v in out["volume"]] == [100_000, 100_002, 90_000]


def test_volume_rounds_half_even_three_for_two() -> None:
    # 3-for-2: ratio 1.5. 3 * 1.5 = 4.5 -> 4; 5 * 1.5 = 7.5 -> 8; 7 * 1.5 = 10.5 -> 10
    raw = bars(
        [
            (D1, 30.0, 30.0, 30.0, 30.0, 3),
            (D2, 30.0, 30.0, 30.0, 30.0, 5),
            (D3, 30.0, 30.0, 30.0, 30.0, 7),
            (D4, 20.0, 20.0, 20.0, 20.0, 9),
        ]
    )
    out = adjust_for_splits(raw, [split(D4, "2", "3")], as_of=D4)
    assert [int(v) for v in out["volume"]] == [4, 8, 10, 9]
    assert out["close"].tolist() == pytest.approx([20.0, 20.0, 20.0, 20.0])


def test_two_splits_compound() -> None:
    # 2:1 on D3 and 3:1 on D5. D1, D2: / (2*3) = /6, vol x6. D3, D4: /3, vol x3. D5: unchanged.
    raw = bars(
        [
            (D1, 120.0, 120.0, 120.0, 120.0, 100),
            (D2, 126.0, 126.0, 126.0, 126.0, 100),
            (D3, 63.0, 63.0, 63.0, 63.0, 200),
            (D4, 66.0, 66.0, 66.0, 66.0, 200),
            (D5, 22.0, 22.0, 22.0, 22.0, 600),
        ]
    )
    splits = [split(D3, "1", "2", "S1"), split(D5, "1", "3", "S2")]
    out = adjust_for_splits(raw, splits, as_of=D5)
    assert out["close"].tolist() == pytest.approx([20.0, 21.0, 21.0, 22.0, 22.0])
    assert [int(v) for v in out["volume"]] == [600, 600, 600, 600, 600]


def test_split_order_in_input_does_not_matter() -> None:
    raw = bars(
        [
            (D1, 120.0, 120.0, 120.0, 120.0, 100),
            (D3, 63.0, 63.0, 63.0, 63.0, 200),
            (D5, 22.0, 22.0, 22.0, 22.0, 600),
        ]
    )
    a = adjust_for_splits(raw, [split(D3, "1", "2", "S1"), split(D5, "1", "3", "S2")], as_of=D5)
    b = adjust_for_splits(raw, [split(D5, "1", "3", "S2"), split(D3, "1", "2", "S1")], as_of=D5)
    pd.testing.assert_frame_equal(a, b)


def test_split_on_first_bar_changes_nothing() -> None:
    raw = bars(
        [
            (D1, 50.0, 51.0, 49.0, 50.0, 1_000),
            (D2, 51.0, 52.0, 50.0, 51.0, 1_100),
        ]
    )
    out = adjust_for_splits(raw, [split(D1, "1", "2")], as_of=D2)
    assert out["close"].tolist() == pytest.approx([50.0, 51.0])
    assert [int(v) for v in out["volume"]] == [1_000, 1_100]


def test_split_before_all_bars_changes_nothing() -> None:
    raw = bars([(D2, 50.0, 51.0, 49.0, 50.0, 1_000), (D3, 51.0, 52.0, 50.0, 51.0, 1_100)])
    out = adjust_for_splits(raw, [split(D1, "1", "2")], as_of=D3)
    assert out["close"].tolist() == pytest.approx([50.0, 51.0])


def test_future_split_is_ignored() -> None:
    # No look-ahead: a split executing after as_of is not applied.
    raw = bars(
        [
            (D1, 100.0, 101.0, 99.0, 100.0, 1_000),
            (D2, 104.0, 105.0, 103.0, 104.0, 1_000),
        ]
    )
    out = adjust_for_splits(raw, [split(D4, "1", "2")], as_of=D2)
    assert out["close"].tolist() == pytest.approx([100.0, 104.0])
    assert [int(v) for v in out["volume"]] == [1_000, 1_000]


def test_split_on_as_of_is_applied_boundary() -> None:
    # execution_date == as_of: applied (<=). One day earlier as_of: not applied.
    raw = bars(
        [
            (D1, 100.0, 100.0, 100.0, 100.0, 10),
            (D2, 50.0, 50.0, 50.0, 50.0, 20),
        ]
    )
    s = [split(D2, "1", "2")]
    assert adjust_for_splits(raw, s, as_of=D2)["close"].tolist() == pytest.approx([50.0, 50.0])
    assert adjust_for_splits(raw, s, as_of=D1)["close"].tolist() == pytest.approx([100.0, 50.0])


def test_no_splits_is_identity() -> None:
    raw = bars([(D1, 1.0, 2.0, 0.5, 1.5, 7), (D2, 1.5, 2.5, 1.0, 2.0, 9)])
    out = adjust_for_splits(raw, [], as_of=D2)
    assert out["close"].tolist() == [1.5, 2.0]
    assert [int(v) for v in out["volume"]] == [7, 9]


def test_input_is_not_mutated() -> None:
    raw = bars([(D1, 100.0, 101.0, 99.0, 100.0, 1_000), (D2, 52.0, 53.0, 51.0, 52.0, 2_000)])
    before = raw.copy(deep=True)
    adjust_for_splits(raw, [split(D2, "1", "2")], as_of=D2)
    pd.testing.assert_frame_equal(raw, before)


def test_extra_columns_are_kept_and_untouched() -> None:
    raw = bars([(D1, 100.0, 101.0, 99.0, 100.0, 1_000), (D2, 52.0, 53.0, 51.0, 52.0, 2_000)])
    raw["ticker"] = ["ABC", "ABC"]
    raw["vwap"] = [100.5, 52.1]
    out = adjust_for_splits(raw, [split(D2, "1", "2")], as_of=D2)
    assert out["ticker"].tolist() == ["ABC", "ABC"]
    assert list(out.columns) == list(raw.columns)
    assert out["date"].tolist() == [D1, D2]


def test_volume_stays_integer() -> None:
    raw = bars([(D1, 100.0, 101.0, 99.0, 100.0, 1_001), (D2, 52.0, 53.0, 51.0, 52.0, 2_000)])
    out = adjust_for_splits(raw, [split(D2, "1", "3")], as_of=D2)
    assert pd.api.types.is_integer_dtype(out["volume"])
    assert out["volume"].tolist() == [3_003, 2_000]


def test_empty_frame() -> None:
    raw = bars([])
    out = adjust_for_splits(raw, [split(D2, "1", "2")], as_of=D2)
    assert out.empty
    assert list(out.columns) == list(raw.columns)
