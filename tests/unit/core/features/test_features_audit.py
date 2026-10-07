"""T2 audit findings A2 and A6: index-trend look-back and input guards."""

from __future__ import annotations

import pytest

from scanner.core.features.geometry import base_geometry
from scanner.core.features.indicators import (
    adv,
    adv_dollars,
    ema,
    mean_range_pct,
    mean_volume,
    pct_return,
    rising,
)
from scanner.core.features.market import index_trend
from scanner.core.features.rs import rs_score


def test_index_trend_compares_todays_emas() -> None:
    # A2: today EMA9 = 100.2 > EMA21 = 100.0909; both rose over 5 sessions. Yesterday's
    # EMA9 (100.0) would be below today's EMA21.
    assert index_trend([100.0] * 30 + [101.0], 9, 21, 5) == "UP"


@pytest.mark.parametrize(
    "call",
    [
        lambda: adv([1.0] * 30, 0),
        lambda: adv_dollars([1.0] * 30, [1.0] * 30, 0),
        lambda: mean_volume([1.0] * 30, 0),
        lambda: pct_return([1.0] * 30, 0),
        lambda: mean_range_pct([2.0] * 30, [1.0] * 30, 0),
        lambda: rising([1.0, 2.0], 0),
        lambda: base_geometry([2.0] * 30, [1.0] * 30, 0),
    ],
)
def test_zero_window_is_none(call: object) -> None:
    assert call() is None  # type: ignore[operator]


def test_ema_zero_period_is_all_none() -> None:
    assert ema([1.0, 2.0, 3.0], 0) == [None, None, None]


def test_window_of_one() -> None:
    # prior bar only: 10 x 100 = 1000
    assert adv_dollars([10.0, 11.0], [100.0, 200.0], 1) == pytest.approx(1000.0)


def test_mismatched_lengths_are_none() -> None:
    assert adv_dollars([1.0] * 20, [1.0] * 21, 20) is None
    assert mean_range_pct([2.0] * 20, [1.0] * 19, 20) is None


def test_rs_min_returns_gate_alone() -> None:
    # 12 bars = 11 returns < 12 required, even though the 10-session window is available.
    assert rs_score([float(x) for x in range(1, 13)], {10: 1.0}, 12) is None


def test_rs_weights_summing_to_zero_is_none() -> None:
    # only the zero-weight term is available (100 bars < 127)
    assert rs_score([1.0 + i for i in range(100)], {63: 0.0, 126: 1.0}, 63) is None
