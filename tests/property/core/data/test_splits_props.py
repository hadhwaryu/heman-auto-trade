"""Property tests for split back-adjustment (SPEC §5): invariants under any split set."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from scanner.core.data.splits import adjust_for_splits
from scanner.ports.types import Split

START = date(2026, 1, 5)
RATIOS = [
    ("1", "2"),
    ("1", "3"),
    ("2", "3"),
    ("1", "4"),
    ("10", "1"),
    ("5", "1"),
    ("1", "10"),
    ("4", "5"),
]


@st.composite
def histories(draw: st.DrawFn) -> tuple[pd.DataFrame, list[Split], date]:
    n = draw(st.integers(min_value=1, max_value=30))
    dates = [START + timedelta(days=i) for i in range(n)]
    closes = draw(st.lists(st.floats(1.0, 5000.0), min_size=n, max_size=n))
    vols = draw(st.lists(st.integers(0, 50_000_000), min_size=n, max_size=n))
    df = pd.DataFrame(
        {
            "date": dates,
            "open": closes,
            "high": [c * 1.01 for c in closes],
            "low": [c * 0.99 for c in closes],
            "close": closes,
            "volume": vols,
        }
    )
    k = draw(st.integers(0, 3))
    splits = []
    for i in range(k):
        f, t = draw(st.sampled_from(RATIOS))
        off = draw(st.integers(-3, n + 3))
        splits.append(Split(f"S{i}", "ABC", START + timedelta(days=off), Decimal(f), Decimal(t)))
    as_of = START + timedelta(days=draw(st.integers(-1, n + 2)))
    return df, splits, as_of


def _factor(splits: list[Split], d: date, as_of: date) -> Decimal:
    f = Decimal(1)
    for s in splits:
        if s.execution_date <= as_of and d < s.execution_date:
            f *= s.ratio
    return f


@given(histories())
def test_row_count_order_and_dates_unchanged(h: tuple[pd.DataFrame, list[Split], date]) -> None:
    df, splits, as_of = h
    out = adjust_for_splits(df, splits, as_of)
    assert len(out) == len(df)
    assert out["date"].tolist() == df["date"].tolist()


@given(histories())
def test_dollar_volume_preserved_within_rounding(
    h: tuple[pd.DataFrame, list[Split], date],
) -> None:
    df, splits, as_of = h
    out = adjust_for_splits(df, splits, as_of)
    for i in range(len(df)):
        raw_dv = float(df["close"].iloc[i]) * int(df["volume"].iloc[i])
        adj_close = float(out["close"].iloc[i])
        adj_dv = adj_close * int(out["volume"].iloc[i])
        # volume is rounded to the nearest int: error <= 0.5 share x adjusted close
        assert abs(adj_dv - raw_dv) <= 0.5 * adj_close + 1e-6 * max(1.0, raw_dv)


@given(histories())
def test_matches_cumulative_factor(h: tuple[pd.DataFrame, list[Split], date]) -> None:
    df, splits, as_of = h
    out = adjust_for_splits(df, splits, as_of)
    for i in range(len(df)):
        f = _factor(splits, df["date"].iloc[i], as_of)
        for col in ("open", "high", "low", "close"):
            assert float(out[col].iloc[i]) == pytest.approx(float(df[col].iloc[i]) / float(f))
        expected_vol = int(
            (Decimal(int(df["volume"].iloc[i])) * f).to_integral_value(rounding="ROUND_HALF_EVEN")
        )
        assert int(out["volume"].iloc[i]) == expected_vol


@given(histories())
def test_rows_on_or_after_last_applied_split_unchanged(
    h: tuple[pd.DataFrame, list[Split], date],
) -> None:
    df, splits, as_of = h
    out = adjust_for_splits(df, splits, as_of)
    applied = [s.execution_date for s in splits if s.execution_date <= as_of]
    cutoff = max(applied) if applied else date.min
    mask = df["date"] >= cutoff
    pd.testing.assert_series_equal(out.loc[mask, "close"], df.loc[mask, "close"], check_dtype=False)


@given(histories())
def test_future_splits_never_matter(h: tuple[pd.DataFrame, list[Split], date]) -> None:
    df, splits, as_of = h
    only_past = [s for s in splits if s.execution_date <= as_of]
    pd.testing.assert_frame_equal(
        adjust_for_splits(df, splits, as_of), adjust_for_splits(df, only_past, as_of)
    )


@given(histories())
def test_input_never_mutated(h: tuple[pd.DataFrame, list[Split], date]) -> None:
    df, splits, as_of = h
    before = df.copy(deep=True)
    adjust_for_splits(df, splits, as_of)
    pd.testing.assert_frame_equal(df, before)
