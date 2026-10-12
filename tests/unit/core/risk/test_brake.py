"""Drawdown brake (SPEC §11.2).

risk_pct = max(min_risk_pct, base_risk_pct × level_multiplier × brake_multiplier).
The brake multiplier is the config value (0.5) while the brake is on, and 1 when it is off.
Brake is on after brake_losing_streak consecutive losing closes, or when month-to-date
P&L is at or below brake_mtd_pnl_pct. The two triggers are tested apart: a streak with
MTD above the line, and a P&L breach with no losing streak.
"""

from __future__ import annotations

from decimal import Decimal

from tests.fakes.t6 import CFG, D, require

EQUITY = Decimal("100000")
BUY = Decimal("58.18")
STOP = Decimal("55.52")
LIMIT = Decimal("59.52")


def _risk():
    return require("scanner.core.risk")


def test_two_losses_do_not_brake_and_the_third_does() -> None:
    risk = _risk()
    streak_n = int(CFG["risk"]["brake_losing_streak"])
    assert streak_n == 3
    flat = Decimal("0")
    assert risk.drawdown_brake(losing_streak=streak_n - 1, mtd_pnl_pct=flat, config=CFG) is False
    assert risk.drawdown_brake(losing_streak=streak_n, mtd_pnl_pct=flat, config=CFG) is True
    assert risk.drawdown_brake(losing_streak=streak_n + 1, mtd_pnl_pct=flat, config=CFG) is True


def test_a_winning_trade_clears_the_losing_streak() -> None:
    # Two losses: streak 2, brake off. A third loss: streak 3, brake on.
    # The next close is a win: streak returns to 0 and, with MTD still above
    # the line, the brake is off.
    risk = _risk()
    streak = 0
    for _ in range(2):
        streak = risk.next_losing_streak(streak, won=False)
    assert streak == 2
    assert risk.drawdown_brake(losing_streak=streak, mtd_pnl_pct=Decimal("0"), config=CFG) is False
    streak = risk.next_losing_streak(streak, won=False)
    assert streak == 3
    assert risk.drawdown_brake(losing_streak=streak, mtd_pnl_pct=Decimal("0"), config=CFG) is True
    streak = risk.next_losing_streak(streak, won=True)
    assert streak == 0
    assert risk.drawdown_brake(losing_streak=streak, mtd_pnl_pct=Decimal("0"), config=CFG) is False


def test_mtd_at_minus_five_percent_brakes_and_just_above_does_not() -> None:
    # Exactly −5% brakes. −4.99% does not. −5.01% does. Streak is 0 so only P&L counts.
    risk = _risk()
    limit = D(CFG["risk"]["brake_mtd_pnl_pct"])
    assert limit == Decimal("-5")
    assert risk.drawdown_brake(losing_streak=0, mtd_pnl_pct=limit, config=CFG) is True
    assert risk.drawdown_brake(
        losing_streak=0, mtd_pnl_pct=limit + Decimal("0.01"), config=CFG
    ) is False
    assert risk.drawdown_brake(
        losing_streak=0, mtd_pnl_pct=limit - Decimal("0.01"), config=CFG
    ) is True


def test_flat_mtd_and_a_cleared_streak_is_the_month_start_state() -> None:
    # Month start is modeled as MTD back at 0. With the streak already cleared,
    # the brake is off. A live 3-loss streak still brakes when MTD is 0.
    risk = _risk()
    assert risk.drawdown_brake(losing_streak=0, mtd_pnl_pct=Decimal("0"), config=CFG) is False
    assert risk.drawdown_brake(losing_streak=3, mtd_pnl_pct=Decimal("0"), config=CFG) is True


def test_brake_halves_full_risk_again() -> None:
    # FULL × brake 0.5 → 0.25%, the same risk_pct as HALF with the brake off.
    # dollars = 250. floor(250 / 4) = 62 on the reference ticket.
    risk = _risk()
    brake = D(CFG["risk"]["brake_multiplier"])
    assert brake == Decimal("0.5")
    pct = risk.risk_percent(level="FULL", brake_on=True, config=CFG)
    assert pct == Decimal("0.25")
    sized = risk.size_position(
        equity=EQUITY,
        buy_stop=BUY,
        stop_loss=STOP,
        limit=LIMIT,
        risk_pct=pct,
        open_exposure=Decimal("0"),
        buying_power=EQUITY,
        config=CFG,
    )
    assert sized.shares == 62


def test_defensive_plus_brake_stays_on_the_floor() -> None:
    # 0.5% × 0.25 × 0.5 = 0.0625%, which is under the 0.125% floor.
    # The percent stays 0.125. dollars = 125. floor(125 / 4) = 31.
    # Without the floor, floor(62.5 / 4) = 15 shares.
    risk = _risk()
    floor_pct = D(CFG["risk"]["min_risk_pct"])
    raw = (
        D(CFG["risk"]["base_risk_pct"])
        * D(CFG["market"]["level_multiplier"]["DEFENSIVE"])
        * D(CFG["risk"]["brake_multiplier"])
    )
    assert raw == Decimal("0.0625")
    assert raw < floor_pct
    pct = risk.risk_percent(level="DEFENSIVE", brake_on=True, config=CFG)
    assert pct == floor_pct
    sized = risk.size_position(
        equity=EQUITY,
        buy_stop=BUY,
        stop_loss=STOP,
        limit=LIMIT,
        risk_pct=pct,
        open_exposure=Decimal("0"),
        buying_power=EQUITY,
        config=CFG,
    )
    assert sized.risk_pct == Decimal("0.125")
    assert sized.risk_dollars == Decimal("125")
    assert sized.shares == 31


def test_half_plus_brake_lands_on_the_floor_as_well() -> None:
    # 0.5% × 0.5 × 0.5 = 0.125%, equal to the floor, not under it.
    risk = _risk()
    pct = risk.risk_percent(level="HALF", brake_on=True, config=CFG)
    assert pct == D(CFG["risk"]["min_risk_pct"])
    assert pct == Decimal("0.125")
