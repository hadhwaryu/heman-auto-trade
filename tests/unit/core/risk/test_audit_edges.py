"""Audit edges for targets and sizing (SPEC §11.2–§11.3)."""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import CFG, require

EQUITY = Decimal("100000")


def test_reward_to_risk_rounds_a_half_up() -> None:
    # T2 = 20 + (23 − 18) = 25. R = 4. (25 − 20) / 4 = 1.25 → 1.3.
    risk = require("scanner.core.risk")
    got = risk.preview_targets(
        kind="ep",
        buy_stop=Decimal("20"),
        stop_loss=Decimal("16"),
        high_minus_low=None,
        day1_high=Decimal("23"),
        prior_close=Decimal("18"),
        config=CFG,
    )
    assert got.reward_to_risk == Decimal("1.3")


def test_ep_t2_ignores_a_breakout_span_and_the_breakout_ignores_day1() -> None:
    risk = require("scanner.core.risk")
    ep = risk.preview_targets(
        kind="ep",
        buy_stop=Decimal("20"),
        stop_loss=Decimal("16"),
        high_minus_low=Decimal("100"),
        day1_high=Decimal("22"),
        prior_close=Decimal("18"),
        config=CFG,
    )
    assert ep.t2 == Decimal("24")
    breakout = risk.preview_targets(
        kind="breakout",
        buy_stop=Decimal("58.18"),
        stop_loss=Decimal("55.52"),
        high_minus_low=Decimal("23.14"),
        day1_high=Decimal("100"),
        prior_close=Decimal("0"),
        config=CFG,
    )
    assert breakout.t2 == Decimal("69.75")


def test_trade_result_divides_by_r_real_and_keeps_the_sign() -> None:
    # (900 − 1000) / (100 × 2) = −0.5. Dividing by 1, or taking abs, would not.
    risk = require("scanner.core.risk")
    got = risk.trade_result_r(
        entry_value=Decimal("1000"),
        exit_value=Decimal("900"),
        entry_qty=100,
        r_real=Decimal("2"),
    )
    assert got == Decimal("-0.5")


def test_a_zero_per_share_risk_is_too_small_not_a_crash() -> None:
    # limit == stop makes the risk divisor 0. Shares stay 0, tagged TOO SMALL.
    risk = require("scanner.core.risk")
    sized = risk.size_position(
        equity=EQUITY,
        buy_stop=Decimal("100"),
        stop_loss=Decimal("100"),
        limit=Decimal("100"),
        risk_pct=Decimal("0.5"),
        open_exposure=Decimal("0"),
        buying_power=EQUITY,
        config=CFG,
    )
    assert sized.shares == 0
    assert sized.binding == "risk"
    assert sized.tag == "TOO SMALL"


def test_a_quotient_of_exactly_one_share_is_kept() -> None:
    risk = require("scanner.core.risk")
    common = {
        "equity": EQUITY,
        "risk_pct": Decimal("0.5"),
        "open_exposure": Decimal("0"),
        "buying_power": EQUITY,
        "config": CFG,
    }
    by_risk = risk.size_position(
        buy_stop=Decimal("500"),
        stop_loss=Decimal("100"),
        limit=Decimal("600"),
        **common,
    )
    assert (by_risk.shares, by_risk.binding, by_risk.tag, by_risk.ticket_risk) == (
        1,
        "risk",
        None,
        Decimal("500"),
    )
    by_cap = risk.size_position(
        buy_stop=Decimal("19999.50"),
        stop_loss=Decimal("19999"),
        limit=Decimal("20000"),
        **common,
    )
    assert (by_cap.shares, by_cap.binding, by_cap.tag) == (1, "position_cap", None)
    by_room = risk.size_position(
        buy_stop=Decimal("99.50"),
        stop_loss=Decimal("99"),
        limit=Decimal("100"),
        open_exposure=Decimal("99900"),
        buying_power=EQUITY,
        equity=EQUITY,
        risk_pct=Decimal("0.5"),
        config=CFG,
    )
    assert (by_room.shares, by_room.binding, by_room.tag) == (1, "exposure", None)
    by_bp = risk.size_position(
        buy_stop=Decimal("99.50"),
        stop_loss=Decimal("99"),
        limit=Decimal("100"),
        open_exposure=Decimal("0"),
        buying_power=Decimal("100"),
        equity=EQUITY,
        risk_pct=Decimal("0.5"),
        config=CFG,
    )
    assert (by_bp.shares, by_bp.binding, by_bp.tag) == (1, "buying_power", None)
