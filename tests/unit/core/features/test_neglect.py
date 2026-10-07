"""scanner/core/features/neglect.py: NEGLECTED signals (SPEC §7.2), measured BEFORE the gap.

Inputs end on the session before the gap day.
- return_in_range: 126-session return within [-30%, +20%] inclusive; None without 127 bars.
- quiet_volume: no session among the last 60 has volume > 2 x ITS OWN ADV (prior 20
  sessions, excluding itself; PROGRESS.md 2026-10-07 · T2). Sessions without an ADV are
  skipped; None if fewer than 60 sessions have an ADV.
- below_trend: close < EMA50, or EMA50 < EMA200.
- is_neglected: count of True among available signals >= min_signals.

NOT tested here: `below_trend` when EMA200 is unavailable. SPEC §7.2 ("skipped if EMA200 is
unavailable; then 2 of the remaining 2") is open question 5 in PROGRESS.md.
"""

from __future__ import annotations

import pytest

from scanner.app.config import load_config
from scanner.core.features.neglect import NeglectSignals, is_neglected, neglect_signals

CFG = load_config()
TAGS = CFG["catalyst"]["tags"]
MIN_SIGNALS = int(TAGS["neglected_min_signals"])


def test_config_values_match_spec() -> None:
    assert MIN_SIGNALS == 2
    assert TAGS["neglected_return_sessions"] == 126
    assert TAGS["neglected_return_min_pct"] == -30
    assert TAGS["neglected_return_max_pct"] == 20
    assert TAGS["neglected_volume_lookback_sessions"] == 60
    assert TAGS["neglected_volume_adv_mult"] == 2


def closes_with_return(start: float, end: float, bars: int = 127) -> list[float]:
    """bars closes; close[-127] = start, close[-1] = end, everything else = start."""
    closes = [start] * bars
    closes[-1] = end
    return closes


FLAT_VOLS = [100.0] * 127


def signals(
    closes: list[float],
    volumes: list[float] | None = None,
    ema50: float | None = 1.0,
    ema200: float | None = 1.0,
    tags: dict[str, object] | None = None,
) -> NeglectSignals:
    vols = FLAT_VOLS[: len(closes)] if volumes is None else volumes
    if len(vols) < len(closes):
        vols = [100.0] * (len(closes) - len(vols)) + list(vols)
    return neglect_signals(closes, vols, ema50, ema200, TAGS if tags is None else tags)


# ---------------------------------------------------------------- 126-session return


def test_return_hand_computed_in_range() -> None:
    # 94.30 / 100 - 1 = -5.70% -> in [-30, 20]
    assert signals(closes_with_return(100.0, 94.30)).return_in_range is True


@pytest.mark.parametrize(
    ("end", "expected"),
    [
        (70.01, True),  # -29.99%
        (69.99, False),  # -30.01%
        (119.99, True),  # +19.99%
        (120.01, False),  # +20.01%
        (100.0, True),
        (50.0, False),
        (200.0, False),
    ],
)
def test_return_boundaries_default_config(end: float, expected: bool) -> None:
    assert signals(closes_with_return(100.0, end)).return_in_range is expected


@pytest.mark.parametrize(
    ("end", "expected"),
    [(75.0, True), (125.0, True), (74.99, False), (125.01, False)],
)
def test_return_bounds_inclusive_at_exact_threshold(end: float, expected: bool) -> None:
    # Bounds -25 / +25 so the ratios 0.75 / 1.25 are exact in binary floating point:
    # 75/100 - 1 = -0.25 -> exactly -25%; 125/100 - 1 = +25%. Equality is "between".
    tags = {**TAGS, "neglected_return_min_pct": -25, "neglected_return_max_pct": 25}
    assert signals(closes_with_return(100.0, end), tags=tags).return_in_range is expected


def test_return_measured_over_exactly_126_sessions() -> None:
    # 128 bars: close[-128] = 10 (would give +900%), close[-127] = 100, close[-1] = 105
    closes = [10.0, *closes_with_return(100.0, 105.0)]
    assert signals(closes).return_in_range is True
    # and the reverse: close[-126] = 1000 must not be used either
    closes2 = closes_with_return(100.0, 105.0)
    closes2[-126] = 1000.0
    assert signals(closes2).return_in_range is True


def test_return_none_with_126_bars() -> None:
    assert signals(closes_with_return(100.0, 100.0, bars=126)).return_in_range is None


# ---------------------------------------------------------------- quiet volume (rolling ADV)


def test_quiet_flat_volume() -> None:
    assert signals([50.0] * 80, [100.0] * 80).quiet_volume is True


def test_quiet_exactly_two_times_adv_is_quiet() -> None:
    # last session 200 vs its ADV 100: "> 2 x ADV" is strict -> still quiet
    vols = [100.0] * 79 + [200.0]
    assert signals([50.0] * 80, vols).quiet_volume is True


def test_quiet_just_above_two_times_adv_is_not_quiet() -> None:
    vols = [100.0] * 79 + [200.01]
    assert signals([50.0] * 80, vols).quiet_volume is False


def test_quiet_adv_excludes_the_session_itself() -> None:
    # 210 vs ADV(prior 20) = 100 -> 210 > 200 -> spike.
    # (Including itself: ADV = (19x100 + 210)/20 = 105.5 -> 210 < 211 -> no spike.)
    vols = [100.0] * 79 + [210.0]
    assert signals([50.0] * 80, vols).quiet_volume is False


def test_quiet_uses_each_sessions_own_adv() -> None:
    # 80 bars: idx 0-39 = 100, idx 40-59 = 180, idx 60 = 300, idx 61-79 = 100.
    # Rolling (each session's own prior-20 ADV):
    #   idx 40: ADV 100 -> 180 <= 200; idx 41..59: ADV in [104, 176] -> 180 <= 2 x ADV
    #   idx 60: ADV = mean(idx 40..59) = 180 -> 300 <= 360; idx 61..79: 100 -> quiet
    # A single ADV taken at the last session (idx 59..78: (180 + 300 + 18x100)/20 = 114,
    # limit 228) or at the gap day (idx 60..79: (300 + 19x100)/20 = 110, limit 220) would
    # flag idx 60's 300 and give False.
    vols = [100.0] * 40 + [180.0] * 20 + [300.0] + [100.0] * 19
    assert signals([50.0] * 80, vols).quiet_volume is True


def test_quiet_spike_on_first_session_of_window_counts() -> None:
    # 80 bars; last 60 = idx 20..79. idx 20 = 201 vs ADV(idx 0..19) = 100 -> spike
    vols = [100.0] * 20 + [201.0] + [100.0] * 59
    assert signals([50.0] * 80, vols).quiet_volume is False


def test_quiet_spike_before_window_ignored() -> None:
    # 81 bars; last 60 = idx 21..80; spike on idx 20 lies outside the window
    vols = [100.0] * 20 + [1000.0] + [100.0] * 60
    # ADVs inside the window include the 1000 for idx 21..40 (ADV 145) -> 100 <= 290 quiet
    assert signals([50.0] * 81, vols).quiet_volume is True


def test_quiet_none_when_fewer_than_60_sessions_have_adv() -> None:
    # 79 bars: idx 19 has only 19 prior sessions -> no ADV -> 59 sessions with ADV
    assert signals([50.0] * 79, [100.0] * 79).quiet_volume is None


def test_quiet_computed_with_exactly_80_bars() -> None:
    assert signals([50.0] * 80, [100.0] * 80).quiet_volume is not None


# ---------------------------------------------------------------- below trend (EMA200 present)


@pytest.mark.parametrize(
    ("close", "ema50", "ema200", "expected"),
    [
        (40.0, 41.0, 43.0, True),  # both halves true (QNEG-like)
        (40.0, 41.0, 39.0, True),  # close < EMA50 only
        (42.0, 41.0, 42.0, True),  # EMA50 < EMA200 only
        (42.0, 41.0, 40.0, False),  # neither
        (41.0, 41.0, 41.0, False),  # equalities are not "<"
        (41.0, 41.0, 40.0, False),  # close == EMA50, EMA50 > EMA200
    ],
)
def test_below_trend_with_ema200(close: float, ema50: float, ema200: float, expected: bool) -> None:
    closes = [50.0] * 126 + [close]
    assert signals(closes, ema50=ema50, ema200=ema200).below_trend is expected


def test_below_trend_none_without_ema50() -> None:
    closes = [50.0] * 127
    assert signals(closes, ema50=None, ema200=None).below_trend is None
    assert signals(closes, ema50=None, ema200=60.0).below_trend is None


def test_below_trend_uses_last_close() -> None:
    closes = [10.0] * 126 + [45.0]  # last close 45 > EMA50 40; older closes are below
    assert signals(closes, ema50=40.0, ema200=30.0).below_trend is False


# ---------------------------------------------------------------- is_neglected


@pytest.mark.parametrize(
    ("sig", "expected"),
    [
        ((True, True, True), True),
        ((True, True, False), True),
        ((True, False, True), True),
        ((False, True, True), True),
        ((True, False, False), False),
        ((False, True, False), False),
        ((False, False, True), False),
        ((False, False, False), False),
        # third signal skipped (None): 2 of the remaining 2
        ((True, True, None), True),
        ((True, False, None), False),
        ((False, True, None), False),
        ((False, False, None), False),
        # missing data never counts as a signal
        ((None, None, True), False),
        ((None, True, True), True),
        ((None, None, None), False),
    ],
)
def test_is_neglected(sig: tuple[bool | None, bool | None, bool | None], expected: bool) -> None:
    s = NeglectSignals(return_in_range=sig[0], quiet_volume=sig[1], below_trend=sig[2])
    assert is_neglected(s, MIN_SIGNALS) is expected


def test_is_neglected_min_signals_parameter() -> None:
    s = NeglectSignals(return_in_range=True, quiet_volume=True, below_trend=False)
    assert is_neglected(s, 3) is False
    assert is_neglected(s, 1) is True


def test_neglected_end_to_end_with_ema200() -> None:
    # 127 bars: return -5% (in range), flat volume (quiet), close 95 < EMA50 96 -> 3 of 3
    closes = closes_with_return(100.0, 95.0)
    s = signals(closes, ema50=96.0, ema200=97.0)
    assert s == NeglectSignals(return_in_range=True, quiet_volume=True, below_trend=True)
    assert is_neglected(s, MIN_SIGNALS) is True


def test_not_neglected_when_up_big_and_loud() -> None:
    # +50% (out of range), a 5x volume day (not quiet), close above both EMAs, EMA50 > EMA200
    closes = closes_with_return(100.0, 150.0)
    vols = [100.0] * 126 + [500.0]
    s = signals(closes, vols, ema50=120.0, ema200=110.0)
    assert s == NeglectSignals(return_in_range=False, quiet_volume=False, below_trend=False)
    assert is_neglected(s, MIN_SIGNALS) is False


@pytest.mark.parametrize(("ret_end", "spike"), [(95.0, 100.0), (150.0, 500.0)])
def test_ema200_missing_cases_where_readings_agree(ret_end: float, spike: float) -> None:
    # Both open-question-5 readings agree here: return and volume both true -> neglected;
    # both false and close > EMA50 -> not neglected.
    closes = closes_with_return(100.0, ret_end)
    vols = [100.0] * 126 + [spike]
    ema50 = 140.0 if ret_end == 95.0 else 120.0  # close 95 < 140; close 150 > 120
    s = signals(closes, vols, ema50=ema50, ema200=None)
    assert is_neglected(s, MIN_SIGNALS) is (ret_end == 95.0)
