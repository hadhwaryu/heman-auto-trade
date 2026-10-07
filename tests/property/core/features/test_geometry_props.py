"""Property tests: base geometry invariants (SPEC §8.1 rules 1-3)."""

from __future__ import annotations

import math

from hypothesis import given
from hypothesis import strategies as st

from scanner.core.features.geometry import base_geometry

price = st.floats(min_value=1.0, max_value=1000.0, allow_nan=False)


@st.composite
def bars_and_lookback(draw: st.DrawFn) -> tuple[list[float], list[float], int]:
    lows = draw(st.lists(price, min_size=1, max_size=80))
    ups = draw(
        st.lists(st.floats(min_value=0.0, max_value=0.3), min_size=len(lows), max_size=len(lows))
    )
    highs = [lo * (1 + u) for lo, u in zip(lows, ups, strict=True)]
    lookback = draw(st.integers(min_value=1, max_value=70))
    return highs, lows, lookback


@given(bars_and_lookback())
def test_geometry_invariants(data: tuple[list[float], list[float], int]) -> None:
    highs, lows, lookback = data
    g = base_geometry(highs, lows, lookback)
    n = len(lows)
    if n < lookback:
        assert g is None
        return
    start = n - lookback
    window = lows[start:]
    l_idx = start + window.index(min(window))  # earliest lowest low
    if l_idx == n - 1:
        assert g is None
        return
    assert g is not None
    assert g.low_l_index == l_idx and g.low_l == lows[l_idx]
    after = highs[l_idx + 1 :]
    h_idx = l_idx + 1 + after.index(max(after))  # earliest highest high strictly after L
    assert g.high_h_index == h_idx and g.high_h == highs[h_idx]
    assert g.base_sessions == n - 1 - h_idx
    base_low = min(lows[h_idx + 1 :]) if h_idx < n - 1 else lows[h_idx]
    assert g.base_low == base_low
    assert math.isclose(g.move_pct, (g.high_h / g.low_l - 1) * 100, rel_tol=1e-9, abs_tol=1e-9)
    assert math.isclose(
        g.depth_pct, (g.high_h - g.base_low) / g.high_h * 100, rel_tol=1e-9, abs_tol=1e-9
    )
    assert g.move_pct >= 0
    assert 0 <= g.depth_pct < 100


@given(bars_and_lookback(), st.lists(price, min_size=1, max_size=10))
def test_geometry_ignores_bars_before_window(
    data: tuple[list[float], list[float], int], older: list[float]
) -> None:
    highs, lows, lookback = data
    g1 = base_geometry(highs, lows, lookback)
    g2 = base_geometry([o * 2 for o in older] + highs, [o / 2 for o in older] + lows, lookback)
    if len(lows) < lookback:
        return
    if g1 is None:
        assert g2 is None
        return
    assert g2 is not None
    shift = len(older)
    assert g2.low_l_index == g1.low_l_index + shift
    assert g2.high_h_index == g1.high_h_index + shift
    assert (g2.low_l, g2.high_h, g2.base_sessions, g2.base_low) == (
        g1.low_l,
        g1.high_h,
        g1.base_sessions,
        g1.base_low,
    )
