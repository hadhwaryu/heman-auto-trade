"""scanner/core/features/market.py: breadth50, exposure level, BREADTH DISAGREE, index trend
(SPEC §5).

- breadth50 = % of universe rows with >= 50 sessions of history whose close > EMA50.
- level: > 50 FULL (1.0); 30-50 HALF (0.5); < 30 DEFENSIVE (0.25). Multiplier is Decimal.
- BREADTH DISAGREE: FULL and uptrend < 15, or DEFENSIVE and uptrend > 35. No CSV ->
  "uptrend n/a". HALF never flags. Display only.
- index trend = UP if EMA9 > EMA21 and both rising (today > 5 sessions ago), else DOWN.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from scanner.app.config import load_config
from scanner.core.features.market import (
    BreadthInput,
    breadth50,
    breadth_flag,
    exposure_level,
    index_trend,
)

CFG = load_config()
MARKET = CFG["market"]
MIN_HIST = int(CFG["features"]["breadth_min_history_sessions"])
FAST = int(CFG["features"]["index_trend_fast_ema"])
SLOW = int(CFG["features"]["index_trend_slow_ema"])
LOOKBACK = int(CFG["features"]["rising_lookback_sessions"])


def test_config_values_match_spec() -> None:
    assert MIN_HIST == 50
    assert (FAST, SLOW, LOOKBACK) == (9, 21, 5)
    assert MARKET["breadth_full"] == 50 and MARKET["breadth_half"] == 30
    assert MARKET["uptrend_low"] == 15 and MARKET["uptrend_high"] == 35


# ---------------------------------------------------------------- breadth50


def ten_stock_universe() -> list[BreadthInput]:
    """10 universe stocks. #10 has 30 sessions (excluded, though above its EMA50).

    Eligible (bars >= 50): #1-#9. Above EMA50: #1, #2, #3, #4 (#5 equals EMA50: not above).
    breadth50 = 4 / 9 x 100 = 44.444...%
    """
    return [
        BreadthInput(bars=320, close=50.0, ema50=45.0),  # 1 above
        BreadthInput(bars=300, close=20.0, ema50=19.99),  # 2 above
        BreadthInput(bars=120, close=11.0, ema50=10.0),  # 3 above
        BreadthInput(bars=50, close=30.0, ema50=29.0),  # 4 above, exactly 50 sessions
        BreadthInput(bars=200, close=40.0, ema50=40.0),  # 5 equal -> not above
        BreadthInput(bars=250, close=12.0, ema50=13.0),  # 6 below
        BreadthInput(bars=90, close=80.0, ema50=81.0),  # 7 below
        BreadthInput(bars=400, close=15.0, ema50=16.5),  # 8 below
        BreadthInput(bars=60, close=22.0, ema50=25.0),  # 9 below
        BreadthInput(bars=30, close=99.0, ema50=None),  # 10 < 50 sessions: excluded
    ]


def test_breadth50_ten_stock_universe_hand_computed() -> None:
    assert breadth50(ten_stock_universe(), min_history=MIN_HIST) == pytest.approx(400.0 / 9)


def test_breadth50_short_history_stock_excluded_from_denominator() -> None:
    # If #10 counted in the denominator only: 4/10 = 40%; in both: 5/10 = 50%.
    value = breadth50(ten_stock_universe(), min_history=MIN_HIST)
    assert value != pytest.approx(40.0)
    assert value != pytest.approx(50.0)


def test_breadth50_49_sessions_excluded_even_with_ema50() -> None:
    rows = [
        BreadthInput(bars=49, close=10.0, ema50=5.0),  # would be "above", but too short
        BreadthInput(bars=50, close=10.0, ema50=11.0),
    ]
    assert breadth50(rows, min_history=MIN_HIST) == pytest.approx(0.0)


def test_breadth50_exactly_50_sessions_included() -> None:
    rows = [BreadthInput(bars=50, close=10.0, ema50=9.0)]
    assert breadth50(rows, min_history=MIN_HIST) == pytest.approx(100.0)


def test_breadth50_none_when_no_eligible_rows() -> None:
    assert breadth50([], min_history=MIN_HIST) is None
    assert breadth50([BreadthInput(bars=10, close=5.0, ema50=None)], min_history=MIN_HIST) is None


def test_breadth50_accepts_iterator() -> None:
    assert breadth50(iter(ten_stock_universe()), min_history=MIN_HIST) == pytest.approx(400 / 9)


# ---------------------------------------------------------------- exposure level


@pytest.mark.parametrize(
    ("breadth", "level", "mult"),
    [
        (100.0, "FULL", "1.0"),
        (50.0001, "FULL", "1.0"),
        (50.0, "HALF", "0.5"),  # exactly 50 is HALF (FULL needs > 50)
        (49.9999, "HALF", "0.5"),
        (40.0, "HALF", "0.5"),
        (30.0001, "HALF", "0.5"),
        (30.0, "HALF", "0.5"),  # exactly 30 is HALF
        (29.9999, "DEFENSIVE", "0.25"),
        (0.0, "DEFENSIVE", "0.25"),
    ],
)
def test_exposure_level_boundaries(breadth: float, level: str, mult: str) -> None:
    got_level, got_mult = exposure_level(breadth, MARKET)
    assert got_level == level
    assert isinstance(got_mult, Decimal)
    assert got_mult == Decimal(mult)


def test_exposure_level_reads_thresholds_from_config() -> None:
    cfg = {**MARKET, "breadth_full": 60, "breadth_half": 20}
    assert exposure_level(55.0, cfg)[0] == "HALF"
    assert exposure_level(25.0, cfg)[0] == "HALF"
    assert exposure_level(19.0, cfg)[0] == "DEFENSIVE"


def test_exposure_level_reads_multipliers_from_config() -> None:
    cfg = {**MARKET, "level_multiplier": {"FULL": "0.9", "HALF": "0.4", "DEFENSIVE": "0.1"}}
    assert exposure_level(70.0, cfg) == ("FULL", Decimal("0.9"))
    assert exposure_level(40.0, cfg) == ("HALF", Decimal("0.4"))
    assert exposure_level(10.0, cfg) == ("DEFENSIVE", Decimal("0.1"))


def test_ten_stock_universe_is_half() -> None:
    b = breadth50(ten_stock_universe(), min_history=MIN_HIST)
    assert b is not None
    assert exposure_level(b, MARKET) == ("HALF", Decimal("0.5"))


# ---------------------------------------------------------------- BREADTH DISAGREE


@pytest.mark.parametrize(
    ("level", "uptrend", "flag"),
    [
        ("FULL", "14.99", "BREADTH DISAGREE"),
        ("FULL", "15", None),  # exactly 15 is not "< 15"
        ("FULL", "15.01", None),
        ("FULL", "0", "BREADTH DISAGREE"),
        ("FULL", "60", None),
        ("DEFENSIVE", "35.01", "BREADTH DISAGREE"),
        ("DEFENSIVE", "35", None),  # exactly 35 is not "> 35"
        ("DEFENSIVE", "34.99", None),
        ("DEFENSIVE", "100", "BREADTH DISAGREE"),
        ("DEFENSIVE", "5", None),
        ("HALF", "0", None),  # HALF never flags
        ("HALF", "14.99", None),
        ("HALF", "35.01", None),
        ("HALF", "100", None),
    ],
)
def test_breadth_flag_thresholds(level: str, uptrend: str, flag: str | None) -> None:
    assert breadth_flag(level, Decimal(uptrend), MARKET) == flag


@pytest.mark.parametrize("level", ["FULL", "HALF", "DEFENSIVE"])
def test_breadth_flag_uptrend_na(level: str) -> None:
    assert breadth_flag(level, None, MARKET) == "uptrend n/a"


def test_breadth_flag_reads_thresholds_from_config() -> None:
    cfg = {**MARKET, "uptrend_low": 20, "uptrend_high": 30}
    assert breadth_flag("FULL", Decimal("19"), cfg) == "BREADTH DISAGREE"
    assert breadth_flag("DEFENSIVE", Decimal("31"), cfg) == "BREADTH DISAGREE"
    assert breadth_flag("FULL", Decimal("21"), cfg) is None


# ---------------------------------------------------------------- index trend


def trend(closes: list[float], fast: int = FAST, slow: int = SLOW) -> str:
    return index_trend(closes, fast, slow, LOOKBACK)


def test_index_trend_up_steady_rise() -> None:
    # closes 100..179: EMA9 > EMA21, both rising
    assert trend([100.0 + i for i in range(80)]) == "UP"


def test_index_trend_down_steady_fall() -> None:
    assert trend([200.0 - i for i in range(80)]) == "DOWN"


def test_index_trend_down_when_fast_above_but_slow_not_rising() -> None:
    # 60 flat at 100, then 95, 90, 85, 80, 140 (reference computation):
    #   EMA9 101.45 (5 ago 100) rising; EMA21 99.86 (5 ago 100) falling; EMA9 > EMA21
    closes = [100.0] * 60 + [95.0, 90.0, 85.0, 80.0, 140.0]
    assert trend(closes) == "DOWN"


def test_index_trend_down_when_fast_above_but_fast_not_rising() -> None:
    # rise 100..159 then five 1.5-point dips:
    #   EMA9 154.22 (5 ago 155.00) falling; EMA21 150.98 (5 ago 149.00) rising; EMA9 > EMA21
    closes = [100.0 + i for i in range(60)] + [159.0 - 1.5 * i for i in range(1, 6)]
    assert trend(closes) == "DOWN"


def test_index_trend_down_when_both_rising_but_fast_below_slow() -> None:
    # decline 200..141 then four +6 days:
    #   EMA9 152.47 (5 ago 146.00) rising; EMA21 152.81 (5 ago 152.00) rising; EMA9 < EMA21
    closes = [200.0 - i for i in range(60)] + [141.0 + 6 * i for i in range(1, 5)]
    assert trend(closes) == "DOWN"


def test_index_trend_fast_must_exceed_slow_swapped_periods() -> None:
    # rising series with fast=21, slow=9: "fast" EMA is below "slow" -> DOWN
    assert trend([100.0 + i for i in range(80)], fast=21, slow=9) == "DOWN"


def test_index_trend_flat_is_down() -> None:
    # EMA9 == EMA21 and neither rising
    assert trend([100.0] * 80) == "DOWN"


def test_index_trend_down_when_emas_unavailable() -> None:
    # 25 bars: EMA21 exists from index 20 only, so 5 sessions ago (index 19) it is missing
    assert trend([100.0 + i for i in range(25)]) == "DOWN"
    assert trend([]) == "DOWN"
    assert trend([100.0 + i for i in range(10)]) == "DOWN"


def test_index_trend_up_with_just_enough_history() -> None:
    # 26 bars rising: EMA21 at index 25 and index 20 both exist -> UP
    assert trend([100.0 + i for i in range(26)]) == "UP"
