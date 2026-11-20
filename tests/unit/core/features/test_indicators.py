"""scanner/core/features/indicators.py: SPEC §5 definitions, hand-computed.

Conventions (PROGRESS.md, T0 and T2 decisions):
- inputs are ordered oldest -> newest; the last element is today;
- Range% = (high / low - 1) x 100, always percent;
- ADR%, Range% means and volume means INCLUDE today; ADV and ADV$ EXCLUDE today;
- a window without enough bars gives None, never a partial mean;
- an N-session return needs N + 1 bars.
"""

from __future__ import annotations

import pytest

from scanner.core.features.indicators import (
    adr_pct,
    adv,
    adv_dollars,
    ema,
    ema_status,
    mean_range_pct,
    mean_volume,
    pct_return,
    prior_close,
    range_pct,
    rising,
)

# ---------------------------------------------------------------- Range%


def test_range_pct_hand_computed() -> None:
    # 11 / 10 - 1 = 0.10 -> 10%
    assert range_pct(11.0, 10.0) == pytest.approx(10.0)
    # 50.8 / 49.69 - 1 = 0.0223385... -> 2.23385%
    assert range_pct(50.80, 49.69) == pytest.approx((50.80 / 49.69 - 1) * 100)


def test_range_pct_is_percent_not_dollars() -> None:
    # $2 range on a $100 stock and on a $10 stock: 2% vs 20%, never "2.0" dollars
    assert range_pct(102.0, 100.0) == pytest.approx(2.0)
    assert range_pct(12.0, 10.0) == pytest.approx(20.0)


def test_range_pct_zero_for_flat_bar() -> None:
    assert range_pct(10.0, 10.0) == 0.0


# ---------------------------------------------------------------- ADR% / mean Range%

HIGHS = [11.0, 10.5, 12.0]
LOWS = [10.0, 10.0, 10.0]
# Range% per bar: 10%, 5%, 20%


def test_adr_pct_hand_computed_full_window() -> None:
    # (10 + 5 + 20) / 3 = 11.6667
    assert adr_pct(HIGHS, LOWS, 3) == pytest.approx(35.0 / 3)


def test_adr_pct_includes_today_and_drops_oldest() -> None:
    # last 2 bars INCLUDING today: (5 + 20) / 2 = 12.5. Excluding today would be (10+5)/2 = 7.5.
    assert adr_pct(HIGHS, LOWS, 2) == pytest.approx(12.5)


def test_adr_pct_single_bar_window_is_todays_range() -> None:
    assert adr_pct(HIGHS, LOWS, 1) == pytest.approx(20.0)


def test_adr_pct_none_when_fewer_bars_than_window() -> None:
    assert adr_pct(HIGHS, LOWS, 4) is None


def test_adr_pct_exactly_n_bars_is_computed() -> None:
    assert adr_pct(HIGHS, LOWS, 3) is not None


def test_adr_pct_twenty_session_window() -> None:
    # 25 bars: the first five have Range% 50%, the last 20 have Range% 4% -> ADR 4.0 exactly.
    highs = [15.0] * 5 + [10.4] * 20
    lows = [10.0] * 25
    assert adr_pct(highs, lows, 20) == pytest.approx(4.0)
    # 21-session window picks up one 50% bar: (50 + 20 x 4) / 21 = 130/21
    assert adr_pct(highs, lows, 21) == pytest.approx(130.0 / 21)


def test_mean_range_pct_matches_adr_definition() -> None:
    assert mean_range_pct(HIGHS, LOWS, 3) == pytest.approx(35.0 / 3)
    assert mean_range_pct(HIGHS, LOWS, 2) == pytest.approx(12.5)
    assert mean_range_pct(HIGHS, LOWS, 4) is None


def test_mean_range_pct_five_over_twenty_contraction_hand_computed() -> None:
    # 20 bars: first 15 have Range% 8%, last 5 have 2%.
    highs = [10.8] * 15 + [10.2] * 5
    lows = [10.0] * 20
    short = mean_range_pct(highs, lows, 5)
    long_ = mean_range_pct(highs, lows, 20)
    assert short == pytest.approx(2.0)
    # (15 x 8 + 5 x 2) / 20 = 130/20 = 6.5
    assert long_ == pytest.approx(6.5)
    assert short is not None and long_ is not None
    assert short / long_ == pytest.approx(2.0 / 6.5)


def test_adr_accepts_pandas_series() -> None:
    import pandas as pd

    assert adr_pct(pd.Series(HIGHS), pd.Series(LOWS), 2) == pytest.approx(12.5)


# ---------------------------------------------------------------- ADV / ADV$ (exclude today)

VOLS = [100.0, 200.0, 300.0, 400.0, 1000.0]


def test_adv_excludes_today() -> None:
    # prior 4 sessions: (100 + 200 + 300 + 400) / 4 = 250. Including today would be 475.
    assert adv(VOLS, 4) == pytest.approx(250.0)


def test_adv_window_ends_yesterday() -> None:
    # prior 2 sessions: (300 + 400) / 2 = 350
    assert adv(VOLS, 2) == pytest.approx(350.0)


def test_adv_none_with_fewer_than_n_prior_sessions() -> None:
    # 5 bars = 4 prior sessions; a 5-session ADV needs 5 prior bars.
    assert adv(VOLS, 5) is None


def test_adv_today_volume_does_not_matter() -> None:
    assert adv([*VOLS[:-1], 10.0], 4) == adv([*VOLS[:-1], 1e9], 4)


def test_adv_twenty_sessions_hand_computed() -> None:
    # 21 bars: prior 20 = 1..20 (mean 10.5), today 1,000,000
    vols = [float(i) for i in range(1, 21)] + [1_000_000.0]
    assert adv(vols, 20) == pytest.approx(10.5)
    assert adv(vols[1:], 20) is None


def test_adv_dollars_hand_computed() -> None:
    closes = [10.0, 20.0, 30.0]
    vols = [1.0, 2.0, 100.0]
    # prior 2: (10x1 + 20x2) / 2 = 25. Today's 30 x 100 = 3000 is excluded.
    assert adv_dollars(closes, vols, 2) == pytest.approx(25.0)


def test_adv_dollars_is_mean_of_products_not_product_of_means() -> None:
    closes = [10.0, 30.0, 99.0]
    vols = [3.0, 1.0, 99.0]
    # mean(close x vol) = (30 + 30) / 2 = 30; mean(close) x mean(vol) = 20 x 2 = 40
    assert adv_dollars(closes, vols, 2) == pytest.approx(30.0)


def test_adv_dollars_none_with_fewer_than_n_prior() -> None:
    assert adv_dollars([10.0, 20.0], [1.0, 2.0], 2) is None


# ---------------------------------------------------------------- mean volume (includes today)


def test_mean_volume_includes_today() -> None:
    # last 2 INCLUDING today: (400 + 1000) / 2 = 700
    assert mean_volume(VOLS, 2) == pytest.approx(700.0)
    assert mean_volume(VOLS, 5) == pytest.approx(400.0)


def test_mean_volume_none_when_short() -> None:
    assert mean_volume(VOLS, 6) is None


def test_dryup_ratio_hand_computed() -> None:
    # 50 bars of 1000 then... last 5 bars are 400: mean5 = 400; mean50 = (45x1000 + 5x400)/50 = 940
    vols = [1000.0] * 45 + [400.0] * 5
    m5 = mean_volume(vols, 5)
    m50 = mean_volume(vols, 50)
    assert m5 == pytest.approx(400.0)
    assert m50 == pytest.approx(940.0)


# ---------------------------------------------------------------- N-session return


def test_pct_return_hand_computed() -> None:
    closes = [100.0, 110.0, 121.0]
    assert pct_return(closes, 1) == pytest.approx(10.0)  # 121/110 - 1
    assert pct_return(closes, 2) == pytest.approx(21.0)  # 121/100 - 1


def test_pct_return_needs_n_plus_one_bars() -> None:
    closes = [100.0, 110.0, 121.0]
    assert pct_return(closes, 3) is None


def test_pct_return_negative() -> None:
    assert pct_return([80.0, 60.0], 1) == pytest.approx(-25.0)


# ---------------------------------------------------------------- prior close


def test_prior_close_is_previous_session() -> None:
    assert prior_close([1.0, 2.0, 3.0]) == 2.0


def test_prior_close_none_with_one_bar() -> None:
    assert prior_close([5.0]) is None
    assert prior_close([]) is None


# ---------------------------------------------------------------- EMA (SPEC §5)


def test_ema_hand_computed_n3_linear() -> None:
    # k = 2/4 = 0.5; seed SMA(1,2,3) = 2 at index 2
    # i3: 4x0.5 + 2x0.5 = 3; i4: 5x0.5 + 3x0.5 = 4; i5: 6x0.5 + 4x0.5 = 5
    out = ema([1.0, 2.0, 3.0, 4.0, 5.0, 6.0], 3)
    assert out[:2] == [None, None]
    assert out[2:] == pytest.approx([2.0, 3.0, 4.0, 5.0])


def test_ema_hand_computed_n3_mixed() -> None:
    # seed (10+11+12)/3 = 11; i3: 10x.5 + 11x.5 = 10.5; i4: 9x.5 + 10.5x.5 = 9.75
    # i5: 13x.5 + 9.75x.5 = 11.375
    out = ema([10.0, 11.0, 12.0, 10.0, 9.0, 13.0], 3)
    assert out[:2] == [None, None]
    assert out[2:] == pytest.approx([11.0, 10.5, 9.75, 11.375])


def test_ema_hand_computed_n4() -> None:
    # k = 2/5 = 0.4; seed (10+12+11+13)/4 = 11.5 at index 3
    # i4: 15x0.4 + 11.5x0.6 = 6 + 6.9 = 12.9; i5: 14x0.4 + 12.9x0.6 = 5.6 + 7.74 = 13.34
    out = ema([10.0, 12.0, 11.0, 13.0, 15.0, 14.0], 4)
    assert out[:3] == [None, None, None]
    assert out[3:] == pytest.approx([11.5, 12.9, 13.34])


def test_ema_seed_is_sma_not_first_close() -> None:
    # pandas-style seeding with the first close would give 10 at index 0; SPEC seeds with SMA
    out = ema([10.0, 20.0, 30.0], 3)
    assert out == [None, None, pytest.approx(20.0)]


def test_ema_same_length_as_input() -> None:
    assert len(ema([1.0] * 7, 3)) == 7


def test_ema_fewer_than_n_closes_is_all_none() -> None:
    assert ema([1.0, 2.0], 3) == [None, None]


def test_ema_empty() -> None:
    assert ema([], 9) == []


def test_ema_n1_equals_closes() -> None:
    # k = 2/2 = 1: EMA = close
    assert ema([3.0, 7.0, 5.0], 1) == pytest.approx([3.0, 7.0, 5.0])


def test_ema9_after_jump_hand_computed() -> None:
    # 63 closes at 20 then 22: seed 20, flat at 20, then 22 x 0.2 + 20 x 0.8 = 20.4
    closes = [20.0] * 63 + [22.0]
    assert ema(closes, 9)[-1] == pytest.approx(20.4)
    # EMA21: k = 1/11: 22/11 + 20 x 10/11 = 2 + 18.1818 = 20.1818
    assert ema(closes, 21)[-1] == pytest.approx(2.0 + 200.0 / 11)


# ---------------------------------------------------------------- EMA warm-up status


@pytest.mark.parametrize(
    ("bars", "n", "expected"),
    [
        (27, 9, "VALID"),  # exactly 3 x 9
        (26, 9, "SHORT"),  # 3n - 1
        (9, 9, "SHORT"),  # exactly n
        (8, 9, "NONE"),  # n - 1
        (0, 9, "NONE"),
        (600, 200, "VALID"),
        (599, 200, "SHORT"),
        (200, 200, "SHORT"),
        (199, 200, "NONE"),
        (450, 150, "VALID"),
        (449, 150, "SHORT"),
        (63, 21, "VALID"),
        (62, 21, "SHORT"),
        (150, 50, "VALID"),
        (149, 50, "SHORT"),
        (50, 50, "SHORT"),
        (49, 50, "NONE"),
    ],
)
def test_ema_status_boundaries(bars: int, n: int, expected: str) -> None:
    assert ema_status(bars, n, 3) == expected


def test_ema_status_honours_valid_mult() -> None:
    assert ema_status(18, 9, 2) == "VALID"
    assert ema_status(17, 9, 2) == "SHORT"


# ---------------------------------------------------------------- Rising


def test_rising_true_when_today_above_five_ago() -> None:
    assert rising([1.0, 2.0, 3.0, 4.0, 5.0, 6.0], 5) is True


def test_rising_compares_with_exactly_lookback_sessions_ago() -> None:
    # today 5 vs 5 sessions ago (index -6) = 4 -> True; vs index -5 (=10) it would be False
    assert rising([4.0, 10.0, 0.0, 0.0, 0.0, 5.0], 5) is True
    # today 5 vs 5 sessions ago 6 -> False, even though the oldest value 1 is lower
    assert rising([1.0, 6.0, 0.0, 0.0, 0.0, 0.0, 5.0], 5) is False


def test_rising_equal_is_false() -> None:
    assert rising([6.0] * 6, 5) is False


def test_rising_falling_is_false() -> None:
    assert rising([6.0, 5.0, 4.0, 3.0, 2.0, 1.0], 5) is False


def test_rising_none_when_too_short() -> None:
    assert rising([1.0, 2.0, 3.0, 4.0, 5.0], 5) is None


def test_rising_none_when_either_value_is_none() -> None:
    assert rising([None, 2.0, 3.0, 4.0, 5.0, 6.0], 5) is None
    assert rising([1.0, 2.0, 3.0, 4.0, 5.0, None], 5) is None


def test_rising_other_lookback() -> None:
    assert rising([1.0, 2.0], 1) is True
    assert rising([2.0, 1.0], 1) is False


def test_rising_on_ema_output() -> None:
    out = ema([float(i) for i in range(1, 30)], 9)
    assert rising(out, 5) is True
