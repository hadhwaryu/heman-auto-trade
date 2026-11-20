"""Targets and R (SPEC §11.3). Planning R is buy_stop − stop_loss, not limit − stop.

T1 preview = buy_stop + t1_r_mult × R.
T2 breakout = pivot + t2_range_mult × (H − L), with pivot = buy_stop.
T2 EP = trigger + (day-1 high − prior close).
R:R = (T2 − pivot) / (pivot − stop_loss), one decimal.
The after-fill T1 example is already on the $0.01 grid, so rounding-up does
nothing; rounding direction is T7.
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import CFG, D, require


def _risk():
    return require("scanner.core.risk")


def test_reference_breakout_targets_and_reward_risk() -> None:
    """Reference ticket targets.

    Planning R = 58.18 − 55.52 = 2.66
    T1 = 58.18 + 2 × 2.66 = 63.50
    T2 = 58.18 + 0.5 × 23.14 = 58.18 + 11.57 = 69.75
    R:R = (69.75 − 58.18) / (58.18 − 55.52) = 11.57 / 2.66 = 4.3496… → 4.3
    Sizing per-share risk is 59.52 − 55.52 = 4.00, which is not this R.
    """
    risk = _risk()
    assert D(CFG["risk"]["t1_r_mult"]) == Decimal("2")
    assert D(CFG["risk"]["t2_range_mult"]) == Decimal("0.5")
    got = risk.preview_targets(
        kind="breakout",
        buy_stop=Decimal("58.18"),
        stop_loss=Decimal("55.52"),
        high_minus_low=Decimal("23.14"),
        day1_high=None,
        prior_close=None,
        config=CFG,
    )
    assert got.planning_r == Decimal("2.66")
    assert got.t1 == Decimal("63.50")
    assert got.t2 == Decimal("69.75")
    assert got.reward_to_risk == Decimal("4.3")
    for money in (got.planning_r, got.t1, got.t2, got.reward_to_risk):
        assert isinstance(money, Decimal)


def test_ep_t2_hand_computed() -> None:
    # trigger 20, day-1 high 22, prior close 18.
    # T2 = 20 + (22 − 18) = 24
    # R = 20 − 16 = 4. T1 = 20 + 2 × 4 = 28
    # R:R = (24 − 20) / (20 − 16) = 1.0
    risk = _risk()
    got = risk.preview_targets(
        kind="ep",
        buy_stop=Decimal("20"),
        stop_loss=Decimal("16"),
        high_minus_low=None,
        day1_high=Decimal("22"),
        prior_close=Decimal("18"),
        config=CFG,
    )
    assert got.planning_r == Decimal("4")
    assert got.t1 == Decimal("28")
    assert got.t2 == Decimal("24")
    assert got.reward_to_risk == Decimal("1.0")


def test_qneg_ep_targets_from_the_case_file() -> None:
    """QNEG.md: trigger = day-1 high 48, stop = day-1 low 45, prior close 40.

    The case file does not print T1, T2 or R:R. From §11.3:
    R = 48 − 45 = 3. T1 = 48 + 2 × 3 = 54.
    T2 = 48 + (48 − 40) = 56.
    R:R = (56 − 48) / (48 − 45) = 8/3 = 2.666… → 2.7
    """
    risk = _risk()
    got = risk.preview_targets(
        kind="ep",
        buy_stop=Decimal("48"),
        stop_loss=Decimal("45"),
        high_minus_low=None,
        day1_high=Decimal("48"),
        prior_close=Decimal("40"),
        config=CFG,
    )
    assert got.t1 == Decimal("54")
    assert got.t2 == Decimal("56")
    assert got.planning_r == Decimal("3")
    assert got.reward_to_risk == Decimal("2.7")


def test_t1_after_fill_on_a_cent_grid() -> None:
    # avg fill 58.20, stop 55.52, R_real = 2.68.
    # T1 = 58.20 + 2 × 2.68 = 63.56, already a cent, so rounding up changes nothing.
    risk = _risk()
    got = risk.t1_after_fill(
        avg_fill=Decimal("58.20"), stop_loss=Decimal("55.52"), config=CFG
    )
    assert got == Decimal("63.56")
    assert isinstance(got, Decimal)


def test_trade_result_in_r_weights_partial_exits_by_quantity() -> None:
    # R_real = 1 (fill 10, stop 9). 100 shares, entry value 1000.
    # Sell 40 at 12 (value 480, +2R) and 60 at 11 (value 660, +1R).
    # exit value 1140. R = (1140 − 1000) / (100 × 1) = 1.4
    # quantity-weighted: (2×40 + 1×60) / 100 = 1.4
    risk = _risk()
    got = risk.trade_result_r(
        entry_value=Decimal("1000"),
        exit_value=Decimal("1140"),
        entry_qty=100,
        r_real=Decimal("1"),
    )
    assert got == Decimal("1.4")


def test_trade_result_full_exit_at_two_r() -> None:
    # 100 shares, fill 10, stop 9, R_real 1, exit 12. (1200 − 1000) / 100 = 2.
    risk = _risk()
    got = risk.trade_result_r(
        entry_value=Decimal("1000"),
        exit_value=Decimal("1200"),
        entry_qty=100,
        r_real=Decimal("1"),
    )
    assert got == Decimal("2")
