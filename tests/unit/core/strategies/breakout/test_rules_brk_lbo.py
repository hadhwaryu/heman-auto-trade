"""BRK rules 4-10 (evaluate_common), BRK rules 1-3 and LBO rules 1-4 (SPEC §8.1, §8.2).

Thresholds come from config `breakout.brk` / `breakout.lbo` (CLAUDE.md: no magic numbers);
the values written here are the SPEC's numbers. Boundary inputs are chosen to be exact in
binary floating point so "exactly at the threshold" really is exact.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from scanner.core.strategies.breakout.rules import (
    Evaluation,
    RuleResult,
    evaluate_brk,
    evaluate_common,
    evaluate_lbo,
)
from tests.fakes.breakout import (
    BOTH_ANCHORS,
    CFG,
    LBO_ANCHORS,
    LBO_FAR_ANCHORS,
    bars,
    brk_bars,
    brk_shape,
    feature_row,
    path,
)

COMMON = ("contraction", "trend", "dry_up", "adr", "rs", "near_pivot", "not_extended")
BRK_CODES = ("move", "base", "depth", *COMMON)
LBO_CODES = ("base", "depth", "near_high", "prior_return", *COMMON)


def common(pivot: float | None = 80.0, **over: Any) -> dict[str, bool]:
    return {r.code: r.passed for r in evaluate_common(feature_row("AAA", **over), pivot, CFG)}


def failed_common(pivot: float | None = 80.0, **over: Any) -> list[str]:
    return [code for code, ok in common(pivot, **over).items() if not ok]


# ================================================================ data types


def test_rule_result_is_frozen() -> None:
    r = RuleResult(code="adr", passed=True, actual=5.0, threshold=4.0)
    with pytest.raises(AttributeError):
        r.passed = False  # type: ignore[misc]


def test_evaluation_failed_lists_failed_codes_in_rule_order() -> None:
    rules = (
        RuleResult("move", True, 40.0, 30.0),
        RuleResult("depth", False, 25.0, 20.0),
        RuleResult("adr", True, 5.0, 4.0),
        RuleResult("contraction", False, 1.0, 0.7),
    )
    ev = Evaluation(strategy="breakout.brk", passed=False, rules=rules, pivot=None, values={})
    assert ev.failed == ("depth", "contraction")


# ================================================================ evaluate_common (rules 4-10)


def test_common_codes_in_spec_order_and_all_pass_on_reference_row() -> None:
    # Reference row: ratio 2.75/5.5 = 0.5 < 0.7; close 76 > EMA9 75, EMA21 rising;
    # vol 0.5M < 1M; ADR 5.5 >= 4; RS 85 >= 70; 80 x (1 - 1.5 x 0.055) = 73.4 <= 76 < 80;
    # 76/75 - 1 = 1.33% <= 2 x 5.5 = 11%.
    results = evaluate_common(feature_row("AAA"), 80.0, CFG)
    assert tuple(r.code for r in results) == COMMON
    assert all(r.passed for r in results)


def test_contraction_actual_is_the_ratio() -> None:
    r = next(r for r in evaluate_common(feature_row("AAA"), 80.0, CFG) if r.code == "contraction")
    assert r.actual == pytest.approx(0.5)  # 2.75 / 5.5
    assert r.threshold == pytest.approx(0.7)


def test_dry_up_actual_is_the_ratio() -> None:
    r = next(r for r in evaluate_common(feature_row("AAA"), 80.0, CFG) if r.code == "dry_up")
    assert r.actual == pytest.approx(0.5)  # 500k / 1M


@pytest.mark.parametrize(
    ("short", "passes"),
    [(3.49, True), (3.5, False), (3.51, False)],  # 0.7 x 5.0 = 3.5; strictly less passes
)
def test_contraction_boundary(short: float, passes: bool) -> None:
    assert common(mean_range_short=short, mean_range_long=5.0)["contraction"] is passes


@pytest.mark.parametrize(
    ("short", "passes"), [(999_999.0, True), (1_000_000.0, False), (1_000_001.0, False)]
)
def test_dry_up_boundary(short: float, passes: bool) -> None:
    assert common(mean_volume_short=short, mean_volume_long=1_000_000.0)["dry_up"] is passes


@pytest.mark.parametrize(
    ("adr", "passes"), [(4.0, True), (3.99, False), (4.01, True)]
)  # fmt: skip
def test_adr_boundary(adr: float, passes: bool) -> None:
    # Keep near-pivot / not-extended out of the way: close 79 is inside the band for any ADR.
    assert common(adr_pct=adr, close=79.0, ema9=78.0)["adr"] is passes


@pytest.mark.parametrize(("rs", "passes"), [(70, True), (69, False), (99, True)])
def test_rs_boundary(rs: int, passes: bool) -> None:
    assert common(rs_rank=rs)["rs"] is passes


@pytest.mark.parametrize(
    ("over", "passes"),
    [
        ({"close": 76.0, "ema9": 75.0, "ema21": 77.0, "ema21_rising": True}, True),  # > EMA9 only
        ({"close": 76.0, "ema9": 77.0, "ema21": 75.0, "ema21_rising": True}, True),  # > EMA21 only
        ({"close": 76.0, "ema9": 76.0, "ema21": 76.0, "ema21_rising": True}, False),  # equal: not >
        ({"close": 76.0, "ema9": 75.0, "ema21": 74.0, "ema21_rising": False}, False),  # EMA21 flat
        ({"close": 76.0, "ema9": 75.0, "ema21": 74.0, "ema21_rising": None}, False),  # unknown
    ],
)
def test_trend_rule(over: dict[str, Any], passes: bool) -> None:
    assert common(**over)["trend"] is passes


@pytest.mark.parametrize(
    ("close", "passes"),
    [
        (72.5, True),  # 80 x (1 - 1.5 x 6.25/100) = 80 x 0.90625 = 72.5 exactly: inclusive
        (72.49, False),
        (79.99, True),
        (80.0, False),  # close == pivot: not below the pivot any more
        (80.01, False),
    ],
)
def test_near_pivot_boundaries(close: float, passes: bool) -> None:
    assert common(80.0, close=close, adr_pct=6.25, ema9=close)["near_pivot"] is passes


@pytest.mark.parametrize(
    ("close", "passes"),
    [
        (72.0, True),  # 72/64 - 1 = 12.5% = 2 x ADR 6.25% exactly -> passes
        (71.99, True),
        (72.01, False),  # just above 2 x ADR%
        (60.0, True),  # below EMA9 is never extended
    ],
)
def test_not_extended_at_exactly_two_adr(close: float, passes: bool) -> None:
    assert common(80.0, close=close, ema9=64.0, adr_pct=6.25)["not_extended"] is passes


def test_pivot_none_fails_near_pivot() -> None:
    assert "near_pivot" in failed_common(None)


@pytest.mark.parametrize(
    ("column", "code"),
    [
        ("mean_range_short", "contraction"),
        ("mean_range_long", "contraction"),
        ("mean_volume_short", "dry_up"),
        ("mean_volume_long", "dry_up"),
        ("adr_pct", "adr"),
        ("rs_rank", "rs"),
        ("ema9", "not_extended"),
    ],
)
def test_missing_input_fails_its_rule(column: str, code: str) -> None:
    assert code in failed_common(**{column: None})


def test_missing_both_trend_emas_fails_trend() -> None:
    assert "trend" in failed_common(ema9=None, ema21=None)


# ================================================================ evaluate_brk (rules 1-3)


def test_brk_reference_shape_passes_with_hand_values() -> None:
    # L = 50 (row 20), H = 80 (row 55): 80/50 - 1 = 60% >= 30; base = 69 - 55 = 14 in 5-30;
    # base low 70: (80 - 70)/80 = 12.5% <= 20. Pivot = H = 80. Today's low = 75.
    ev = evaluate_brk(feature_row("AAA"), brk_bars("AAA"), CFG)
    assert ev.strategy == "breakout.brk"
    assert tuple(r.code for r in ev.rules) == BRK_CODES
    assert ev.passed is True and ev.failed == ()
    assert ev.pivot == Decimal("80")
    v = ev.values
    assert v["H"] == pytest.approx(80.0) and v["L"] == pytest.approx(50.0)
    assert v["base_sessions"] == 14
    assert v["depth_pct"] == pytest.approx(12.5)
    assert v["move_pct"] == pytest.approx(60.0)
    assert v["today_low"] == pytest.approx(75.0)


def test_brk_failed_rule_makes_evaluation_fail() -> None:
    ev = evaluate_brk(feature_row("AAA", rs_rank=50), brk_bars("AAA"), CFG)
    assert ev.passed is False and ev.failed == ("rs",)


@pytest.mark.parametrize(("high", "passes"), [(65.0, True), (64.99, False)])
def test_brk_move_boundary(high: float, passes: bool) -> None:
    # L = 50: 65/50 - 1 = 30% exactly passes; 64.99 -> 29.98% fails.
    shape = brk_shape("AAA", low=50.0, high=high, base_low=60.0, close=62.0)
    failed = evaluate_brk(feature_row("AAA", close=62.0, ema9=61.0), shape, CFG).failed
    assert ("move" not in failed) is passes


@pytest.mark.parametrize(
    ("base", "passes"), [(4, False), (5, True), (14, True), (30, True), (31, False)]
)
def test_brk_base_length_boundaries(base: int, passes: bool) -> None:
    shape = brk_shape("AAA", h_idx=69 - base)
    ev = evaluate_brk(feature_row("AAA"), shape, CFG)
    assert ev.values["base_sessions"] == base
    assert ("base" not in ev.failed) is passes


@pytest.mark.parametrize(("base_low", "passes"), [(64.0, True), (63.99, False)])
def test_brk_depth_boundary(base_low: float, passes: bool) -> None:
    # (80 - 64)/80 = 20% exactly passes; 63.99 -> 20.01% fails.
    shape = brk_shape("AAA", base_low=base_low)
    assert ("depth" not in evaluate_brk(feature_row("AAA"), shape, CFG).failed) is passes


def test_brk_too_little_history_fails_geometry_rules() -> None:
    short = bars("AAA", path([(0, 50.0), (20, 80.0), (29, 76.0)]))  # 30 bars < 60
    ev = evaluate_brk(feature_row("AAA"), short, CFG)
    assert ev.passed is False and "move" in ev.failed


# ================================================================ evaluate_lbo


def lbo_row(**over: Any) -> dict[str, Any]:
    # close 95, ADR 5.5: near pivot 100 x (1 - 0.0825) = 91.75 <= 95 < 100;
    # extension 95/93 - 1 = 2.15% <= 11%.
    base = {"close": 95.0, "prior_close": 94.5, "ema9": 93.0, "ema21": 90.0}
    base.update(over)
    return feature_row("LLL", **base)


def test_lbo_45_session_22pct_base_near_highs_passes() -> None:
    # H = 100 @254 (highest of the last 65): 299 - 254 = 45 sessions in 31-65;
    # base low 78: depth 22% <= 30; 52w high 100: 95 >= 85; close@H / close@128 = 100/60
    # -> +66.7% >= 30; L126 = lowest low of rows 128..253 = 60.
    ev = evaluate_lbo(lbo_row(), bars("LLL", path(LBO_ANCHORS)), CFG)
    assert ev.strategy == "breakout.lbo"
    assert tuple(r.code for r in ev.rules) == LBO_CODES
    assert ev.failed == () and ev.passed is True
    assert ev.pivot == Decimal("100")
    v = ev.values
    assert v["H"] == pytest.approx(100.0)
    assert v["L126"] == pytest.approx(60.0)  # row 127 (59.9) is outside the window
    assert v["base_sessions"] == 45
    assert v["depth_pct"] == pytest.approx(22.0)
    assert v["today_low"] == pytest.approx(95.0)


def test_lbo_40pct_below_52w_high_is_rejected() -> None:
    # 52w high 160 @100; close 95 < 0.85 x 160 = 136 (40.6% below the high).
    ev = evaluate_lbo(lbo_row(), bars("LLL", path(LBO_FAR_ANCHORS)), CFG)
    assert ev.passed is False and "near_high" in ev.failed


def lbo_shape(sessions_after_h: int, *, start_close: float = 60.0) -> list[float]:
    h = 299 - sessions_after_h
    return path([(0, 47.2), (h - 126, start_close), (h, 100.0), (h + 10, 78.0), (299, 95.0)])


@pytest.mark.parametrize(("after", "passes"), [(30, False), (31, True), (45, True), (64, True)])
def test_lbo_base_length_boundaries(after: int, passes: bool) -> None:
    ev = evaluate_lbo(lbo_row(), bars("LLL", lbo_shape(after)), CFG)
    assert ev.values["base_sessions"] == after
    assert ("base" not in ev.failed) is passes


@pytest.mark.parametrize(("base_low", "passes"), [(70.01, True), (69.99, False)])
def test_lbo_depth_boundary(base_low: float, passes: bool) -> None:
    # (100 - 70.01)/100 = 29.99% <= 30 passes; 69.99 -> 30.01% fails.
    closes = path([(0, 47.2), (128, 60.0), (254, 100.0), (270, base_low), (299, 95.0)])
    assert ("depth" not in evaluate_lbo(lbo_row(), bars("LLL", closes), CFG).failed) is passes


@pytest.mark.parametrize(("start", "passes"), [(76.92, True), (77.0, False)])
def test_lbo_prior_return_boundary(start: float, passes: bool) -> None:
    # close@H = 100; 100/76.92 - 1 = 30.005% passes; 100/77 - 1 = 29.87% fails.
    ev = evaluate_lbo(lbo_row(), bars("LLL", lbo_shape(45, start_close=start)), CFG)
    assert ("prior_return" not in ev.failed) is passes


def test_lbo_prior_return_exactly_30pct_passes() -> None:
    # Scaled shape: close 126 before H = 50, H = 65 -> 65/50 - 1 = 30% exactly.
    closes = path([(0, 40.0), (128, 50.0), (254, 65.0), (270, 50.7), (299, 61.75)])
    row = lbo_row(close=61.75, ema9=61.0, ema21=60.0)
    assert "prior_return" not in evaluate_lbo(row, bars("LLL", closes), CFG).failed


@pytest.mark.parametrize(("close", "passes"), [(85.0, True), (84.99, False)])
def test_lbo_near_high_boundary(close: float, passes: bool) -> None:
    # 52w high = H = 100: close >= 0.85 x 100 = 85 passes.
    closes = path([(0, 47.2), (128, 60.0), (254, 100.0), (270, 78.0), (299, close)])
    ev = evaluate_lbo(lbo_row(close=close), bars("LLL", closes), CFG)
    assert ("near_high" not in ev.failed) is passes


def test_lbo_prior_return_fails_without_126_bars_before_h() -> None:
    closes = path([(0, 60.0), (105, 100.0), (115, 78.0), (149, 95.0)])  # H @105: 105 < 126
    ev = evaluate_lbo(lbo_row(), bars("LLL", closes), CFG)
    assert ev.passed is False and "prior_return" in ev.failed


def test_lbo_uses_brk_rules_4_to_10_with_pivot_h() -> None:
    # close 100.5 >= pivot 100: near_pivot fails (pivot is H, not some other level).
    ev = evaluate_lbo(lbo_row(close=100.5, ema9=99.0), bars("LLL", path(LBO_ANCHORS)), CFG)
    assert "near_pivot" in ev.failed


def test_both_shape_meets_brk_and_lbo() -> None:
    # BRK: L = 75 @269, H = 98 @289 -> 30.67%, base 10, depth (98 - 92)/98 = 6.1%;
    # near pivot 98 x 0.9175 = 89.92 <= 95 < 98. LBO: H = 100 @254, base 45, depth 25%.
    shape = bars("LLL", path(BOTH_ANCHORS))
    brk = evaluate_brk(lbo_row(), shape, CFG)
    lbo = evaluate_lbo(lbo_row(), shape, CFG)
    assert brk.passed and lbo.passed
    assert brk.pivot == Decimal("98") and lbo.pivot == Decimal("100")
