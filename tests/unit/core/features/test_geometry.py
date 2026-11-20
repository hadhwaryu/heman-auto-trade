"""scanner/core/features/geometry.py: base geometry helper (SPEC §8.1 rules 1-3).

L = lowest low in the last `lookback` bars INCLUDING today (earliest on ties);
H = highest high strictly after L's bar, through today (earliest on ties);
move_pct = (H/L - 1) x 100; base_sessions = bars after H's bar; base_low = lowest low after
H's bar (H's own low when H is today); depth_pct = (H - base_low)/H x 100.
Indices are positions in the passed arrays.
"""

from __future__ import annotations

import pytest

from scanner.core.features.geometry import BaseGeometry, base_geometry


def test_hand_computed_window_and_indices() -> None:
    # idx:    0      1     2     3     4     5     6     7
    lows = [1.0, 1.0, 10.0, 9.0, 12.0, 14.0, 13.0, 13.5]
    highs = [100.0, 100.0, 11.0, 10.0, 15.0, 16.0, 14.0, 14.5]
    g = base_geometry(highs, lows, 6)  # window = idx 2..7 (idx 0-1 lie outside)
    assert g is not None
    assert isinstance(g, BaseGeometry)
    assert g.low_l == 9.0 and g.low_l_index == 3
    assert g.high_h == 16.0 and g.high_h_index == 5
    # 16/9 - 1 = 0.7777... -> 77.78%
    assert g.move_pct == pytest.approx((16.0 / 9.0 - 1) * 100)
    # bars after idx 5: idx 6, 7 -> 2
    assert g.base_sessions == 2
    # lowest low after H: min(13.0, 13.5) = 13.0; (16 - 13)/16 = 18.75%
    assert g.base_low == 13.0
    assert g.depth_pct == pytest.approx(18.75)


def test_l_window_includes_today() -> None:
    # today's low (idx 4) is the lowest: L = today, no bar after L -> None
    lows = [5.0, 6.0, 7.0, 8.0, 4.0]
    highs = [6.0, 7.0, 8.0, 9.0, 9.5]
    assert base_geometry(highs, lows, 5) is None


def test_h_strictly_after_l() -> None:
    # L's own bar has the biggest high (50); H must come after L -> 7 at idx 2
    lows = [5.0, 4.0, 6.0]
    highs = [6.0, 50.0, 7.0]
    g = base_geometry(highs, lows, 3)
    assert g is not None
    assert g.low_l_index == 1
    assert g.high_h == 7.0 and g.high_h_index == 2
    assert g.move_pct == pytest.approx(75.0)  # 7/4 - 1


def test_l_ties_take_earliest() -> None:
    # lows tie at 4 on idx 1 and idx 3; earliest (1) wins -> H = 9 at idx 3
    lows = [5.0, 4.0, 6.0, 4.0, 7.0]
    highs = [6.0, 5.0, 8.0, 9.0, 7.5]
    g = base_geometry(highs, lows, 5)
    assert g is not None
    assert g.low_l_index == 1
    assert g.high_h == 9.0 and g.high_h_index == 3
    assert g.move_pct == pytest.approx(125.0)  # 9/4 - 1
    assert g.base_sessions == 1
    assert g.base_low == 7.0
    assert g.depth_pct == pytest.approx((9.0 - 7.0) / 9.0 * 100)


def test_h_ties_take_earliest() -> None:
    # highs tie at 9 on idx 2 and idx 4 -> H idx 2; base = idx 3, 4 -> 2 sessions
    lows = [5.0, 4.0, 6.0, 6.5, 7.0]
    highs = [6.0, 5.0, 9.0, 8.0, 9.0]
    g = base_geometry(highs, lows, 5)
    assert g is not None
    assert g.high_h_index == 2
    assert g.base_sessions == 2
    assert g.base_low == 6.5
    assert g.depth_pct == pytest.approx((9.0 - 6.5) / 9.0 * 100)


def test_h_today_base_zero_uses_h_bar_low() -> None:
    lows = [10.0, 11.0, 12.0, 18.0]
    highs = [11.0, 12.0, 13.0, 20.0]
    g = base_geometry(highs, lows, 4)
    assert g is not None
    assert g.high_h_index == 3
    assert g.base_sessions == 0
    assert g.base_low == 18.0
    assert g.depth_pct == pytest.approx(10.0)  # (20 - 18)/20


def test_bar_with_lowest_low_is_l_even_if_its_high_is_the_biggest() -> None:
    # idx 2 has both the lowest low (8) and the biggest high (20): it is L, and H must
    # come strictly after it -> 19.8 at idx 4
    lows = [10.0, 12.0, 8.0, 18.0, 19.0]
    highs = [11.0, 13.0, 20.0, 19.5, 19.8]
    g = base_geometry(highs, lows, 5)
    assert g is not None
    assert g.low_l_index == 2
    assert g.high_h == 19.8 and g.high_h_index == 4


def test_base_low_after_h_hand_computed() -> None:
    # L = 10 idx 0; H = 20 idx 2 (low 9.5 would be L if it were lowest, so keep it above 10)
    lows = [10.0, 12.0, 15.0, 18.0, 17.0]
    highs = [11.0, 13.0, 20.0, 19.5, 19.0]
    g = base_geometry(highs, lows, 5)
    assert g is not None
    assert g.low_l_index == 0 and g.high_h_index == 2
    # base = idx 3, 4: lowest low 17 (H bar's own low 15 is not part of the base)
    assert g.base_low == 17.0
    assert g.depth_pct == pytest.approx(15.0)  # (20 - 17)/20
    assert g.base_sessions == 2


def test_none_when_fewer_than_lookback_bars() -> None:
    assert base_geometry([2.0, 3.0], [1.0, 2.0], 3) is None


def test_exactly_lookback_bars_is_computed() -> None:
    g = base_geometry([2.0, 3.0, 4.0], [1.0, 2.0, 3.0], 3)
    assert g is not None
    assert g.low_l_index == 0 and g.high_h_index == 2
    assert g.move_pct == pytest.approx(300.0)  # 4/1 - 1


def test_lookback_sixty_ignores_older_low() -> None:
    # 61 bars; bar 0 has the lowest low (1.0) but lies outside a 60-bar window
    lows = [1.0] + [10.0] + [12.0] * 59
    highs = [2.0] + [11.0] + [13.0] * 58 + [14.0]
    g = base_geometry(highs, lows, 60)
    assert g is not None
    assert g.low_l == 10.0 and g.low_l_index == 1
    assert g.high_h == 14.0 and g.high_h_index == 60
    assert g.base_sessions == 0
    assert g.move_pct == pytest.approx(40.0)
