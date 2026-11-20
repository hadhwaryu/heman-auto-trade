"""VCP rules, percent zigzag and contractions (SPEC §8.3; trader decisions 2026-10-07 · T4).

Zigzag tests use zero-range bars (high = low) so every swing price is written in the test.
Only properties every percent-zigzag reading shares are asserted: a reversal is confirmed by
a move >= min_swing_pct from the last extreme; swings alternate. Whether the first bar or
an unconfirmed last extreme is reported is not asserted.
"""

from __future__ import annotations

import itertools
from decimal import Decimal
from typing import Any

import pytest

from scanner.core.strategies.breakout.rules import (
    Swing,
    evaluate_vcp,
    vcp_contractions,
    zigzag,
)
from tests.fakes.breakout import (
    CFG,
    VCP_BELOW_200,
    VCP_LOOSE,
    VCP_PASS,
    VCP_TREND,
    bars,
    ema_row,
    path,
    vcp_volumes,
)

VCP_CODES = (
    "stage2_trend", "stage2_range", "rs", "adr", "base", "contractions", "first_depth",
    "final_depth", "final_volume", "near_pivot", "not_extended",
)  # fmt: skip

# 0:90 1:95 2:100 3:90 4:82 5:90 6:97 7:92 8:88.27 9:92 10:95 11:93 12:91.2 13:93.5
STEPS = [90.0, 95.0, 100.0, 90.0, 82.0, 90.0, 97.0, 92.0, 88.27, 92.0, 95.0, 93.0, 91.2, 93.5]


def contains_run(swings: list[Swing], expected: list[tuple[int, float, str]]) -> bool:
    got = [(s.index, round(s.price, 6), s.kind) for s in swings]
    want = [(i, round(p, 6), k) for i, p, k in expected]
    return any(got[j : j + len(want)] == want for j in range(len(got) - len(want) + 1))


# ================================================================ zigzag


def test_zigzag_finds_the_confirmed_swings() -> None:
    # 100 -> 82 (-18%), 82 -> 97 (+18.3%), 97 -> 88.27 (-9%), 88.27 -> 95 (+7.6%),
    # 95 -> 91.2 (-4%): all >= 3%, so H100, L82, H97, L88.27, H95 are confirmed.
    swings = zigzag(STEPS, STEPS, 3.0)
    assert contains_run(
        swings, [(2, 100.0, "H"), (4, 82.0, "L"), (6, 97.0, "H"), (8, 88.27, "L"), (10, 95.0, "H")]
    )
    # 91.2 -> 93.5 is +2.5% < 3%: today's bar is not a swing high.
    assert all(s.index != 13 for s in swings)


def test_zigzag_swings_alternate() -> None:
    kinds = [s.kind for s in zigzag(STEPS, STEPS, 3.0)]
    assert all(a != b for a, b in itertools.pairwise(kinds))
    assert set(kinds) <= {"H", "L"}


def test_zigzag_ignores_wiggles_below_min_swing() -> None:
    # Dips 103 -> 101 (1.9%) and 104 -> 102.5 (1.4%) are below 3%; 106 -> 90 confirms H106.
    vals = [100.0, 103.0, 101.0, 104.0, 102.5, 106.0, 90.0]
    swings = zigzag(vals, vals, 3.0)
    assert all(s.index not in (1, 2, 3, 4) for s in swings)
    assert (5, 106.0, "H") in [(s.index, s.price, s.kind) for s in swings]


@pytest.mark.parametrize(("dip", "confirmed"), [(75.0, True), (75.01, False)])
def test_zigzag_drop_exactly_min_swing_confirms(dip: float, confirmed: bool) -> None:
    # 100 -> 75 is exactly 25% (confirms H100, then 75 -> 120 confirms L75); 75.01 is 24.99%.
    vals = [80.0, 100.0, dip, 120.0, 60.0]
    got = [(s.index, s.price, s.kind) for s in zigzag(vals, vals, 25.0)]
    assert ((1, 100.0, "H") in got) is confirmed
    assert ((2, dip, "L") in got) is confirmed
    assert (3, 120.0, "H") in got


@pytest.mark.parametrize(("bounce", "confirmed"), [(100.0, True), (99.99, False)])
def test_zigzag_rise_exactly_min_swing_confirms(bounce: float, confirmed: bool) -> None:
    # 80 -> 100 is exactly +25% (confirms L80); 80 -> 99.99 is +24.99%.
    vals = [120.0, 80.0, bounce, 60.0, 130.0]
    got = [(s.index, s.price, s.kind) for s in zigzag(vals, vals, 25.0)]
    assert ((1, 80.0, "L") in got) is confirmed
    assert ((2, bounce, "H") in got) is confirmed
    assert (3, 60.0, "L") in got


def test_zigzag_uses_highs_for_h_and_lows_for_l() -> None:
    highs = [10.0, 12.0, 11.0, 9.5, 10.0, 12.5]
    lows = [9.5, 11.5, 10.0, 9.0, 9.4, 12.0]
    # max high 12 @1; low 9.0 @3 is 25% below -> H(1, 12); 9.0 -> 12.5 high = +38.9% -> L(3, 9).
    got = [(s.index, s.price, s.kind) for s in zigzag(highs, lows, 10.0)]
    assert (1, 12.0, "H") in got and (3, 9.0, "L") in got


# ================================================================ vcp_contractions


def test_contractions_from_h_with_final_still_forming() -> None:
    # From H @2: 100->82 (18%), 97->88.27 (9%), 95->91.2 (4%, latest swing high -> lowest
    # low since; the bounce to 93.5 is not a confirmed reversal).
    got = vcp_contractions(STEPS, STEPS, 2, 3.0)
    assert [(h, lo, hi_i, lo_i) for h, lo, hi_i, lo_i in got] == [
        (100.0, 82.0, 2, 4),
        (97.0, 88.27, 6, 8),
        (95.0, 91.2, 10, 12),
    ]


def test_contractions_final_completed_is_the_same() -> None:
    vals = [*STEPS[:-1], 94.5]  # 91.2 -> 94.5 = +3.6%: swing low confirmed, no new swing high
    got = vcp_contractions(vals, vals, 2, 3.0)
    assert got[-1] == (95.0, 91.2, 10, 12)
    assert len(got) == 3


def test_contractions_ignore_swings_before_start() -> None:
    got = vcp_contractions(STEPS, STEPS, 6, 3.0)  # start at H97
    assert [(c[0], c[1]) for c in got] == [(97.0, 88.27), (95.0, 91.2)]


# ================================================================ evaluate_vcp


def vcp_eval(anchors: list[tuple[int, float]], volumes: list[float] | None = None, **over: Any):  # type: ignore[no-untyped-def]
    closes = path(anchors)
    frame = bars("VVV", closes, volumes=volumes if volumes is not None else vcp_volumes())
    row = ema_row("VVV", closes, **{"adr_pct": 3.0, "rs_rank": 90, **over})
    return evaluate_vcp(row, frame, CFG)


def test_vcp_18_9_4_with_quiet_final_passes_with_pivot_95() -> None:
    # Stage 2: close 93.5 > EMA50 92.2 > EMA150 86.7 > EMA200 82.1, EMA200 rising over 20;
    # 52w low 51.52 x 1.3 = 66.98 <= 93.5 and 0.75 x 100 = 75 <= 93.5; RS 90; ADR 3.0.
    # H = 100 @250: 49 sessions. Depths 18, 9, 4 (9/18 = 0.5, 4/9 = 0.44 <= 0.75);
    # first 18 <= 35, final 4 <= 10. Final volume 300k vs 50-session mean
    # (37 x 1M + 13 x 300k)/50 = 818k -> 0.37 < 0.6. Pivot = final contraction high = 95;
    # 95 x (1 - 1.5 x 0.03) = 90.725 <= 93.5 < 95; 93.5/EMA9 92.7 - 1 = 0.9% <= 6%.
    ev = vcp_eval(VCP_PASS)
    assert ev.strategy == "breakout.vcp"
    assert tuple(r.code for r in ev.rules) == VCP_CODES
    assert ev.failed == () and ev.passed is True
    assert ev.pivot == Decimal("95")
    v = ev.values
    assert v["depths"] == pytest.approx([18.0, 9.0, 4.0], abs=1e-6)
    assert v["final_low"] == pytest.approx(91.2)
    assert v["final_volume_ratio"] < 0.6
    assert v["base_sessions"] == 49
    assert v["H"] == pytest.approx(100.0)
    assert v["L126"] == pytest.approx(69.76)  # low of row 124 (row 123 = 69.52 is outside)


def test_vcp_18_15_12_is_rejected() -> None:
    ev = vcp_eval(VCP_LOOSE)  # 15/18 = 0.83 > 0.75; final 12% > 10%
    assert ev.passed is False
    assert "contractions" in ev.failed and "final_depth" in ev.failed


def test_vcp_below_ema200_is_rejected() -> None:
    ev = vcp_eval(VCP_BELOW_200)  # downtrend 200 -> 100: close 93.5 < EMA200 ~120
    assert ev.passed is False and "stage2_trend" in ev.failed


def test_vcp_loud_final_contraction_fails_only_final_volume() -> None:
    ev = vcp_eval(VCP_PASS, volumes=[1_000_000.0] * 300)  # ratio 1.0 >= 0.6
    assert ev.failed == ("final_volume",)


def test_vcp_first_contraction_over_35pct_fails() -> None:
    anchors = [
        *VCP_TREND,
        (262, 64.0),
        (272, 97.0),
        (280, 85.36),
        (287, 95.0),
        (293, 91.2),
        (299, 93.5),
    ]  # fmt: skip  (36 -> 12 -> 4%)
    assert "first_depth" in vcp_eval(anchors).failed


def test_vcp_single_contraction_fails_count() -> None:
    assert "contractions" in vcp_eval([*VCP_TREND, (270, 91.0), (299, 93.5)]).failed


def test_vcp_five_contractions_fail_count() -> None:
    anchors = [
        *VCP_TREND,
        (256, 82.0),
        (262, 97.0),
        (267, 85.36),
        (272, 95.0),
        (277, 87.4),
        (282, 93.0),
        (287, 87.885),
        (292, 92.0),
        (296, 88.32),
        (299, 90.0),
    ]  # fmt: skip  (18 -> 12 -> 8 -> 5.5 -> 4%)
    assert "contractions" in vcp_eval(anchors).failed


def test_vcp_base_too_short_fails() -> None:
    assert "base" in vcp_eval([(0, 40.0), (290, 100.0), (295, 96.0), (299, 98.0)]).failed


@pytest.mark.parametrize(("adr", "passes"), [(3.0, True), (2.99, False)])
def test_vcp_adr_boundary(adr: float, passes: bool) -> None:
    assert ("adr" not in vcp_eval(VCP_PASS, adr_pct=adr).failed) is passes


@pytest.mark.parametrize(("rs", "passes"), [(70, True), (69, False)])
def test_vcp_rs_boundary(rs: int, passes: bool) -> None:
    assert ("rs" not in vcp_eval(VCP_PASS, rs_rank=rs).failed) is passes
