"""SPEC §13 scenarios: raise → T1 → trail, day-3 → trail, exit before earnings.

Expected import:
    scanner.core.positions.management.evaluate_management
    scanner.core.positions.management.ManagedPosition
"""

from __future__ import annotations

from dataclasses import replace

from scanner.core.positions.management import ManagedPosition, evaluate_management
from tests.fakes.t10 import CFG, D, quiet_position


def _pos(**overrides: object) -> ManagedPosition:
    return ManagedPosition(**quiet_position(**overrides))


def _only(actions: tuple[object, ...], rule: str) -> object:
    matched = [action for action in actions if action.rule == rule]
    assert len(matched) == 1
    return matched[0]


def test_scenario_raise_then_t1_then_trail_on_ema9() -> None:
    # Night 0. Entry low 52, last close 53, stop 48, offset 0.01.
    # min(51.99, 52.99) = 51.99, which is above 48.
    pos = _pos(
        qty=100,
        avg_fill=D("50"),
        stop=D("48"),
        t1=D("60"),
        entry_low=D("52"),
        last_close=D("53"),
    )
    raised = _only(evaluate_management(pos, config=CFG), "raise_stop")
    assert raised.approval == "tap"
    assert raised.broker_step == "patch_stops"
    assert raised.new_stop == D("51.99")
    pos = replace(pos, stop=raised.new_stop)

    # T1 prints at 60. h = 50. Breakeven of the 50.00 fill is 50.00.
    pos = replace(pos, session_high=D("60"))
    t1 = _only(evaluate_management(pos, config=CFG), "t1_half_sell")
    assert t1.approval == "plan"
    assert t1.broker_step == "oco_breakeven"
    assert t1.sell_qty == 50
    assert t1.protect_qty == 50
    assert t1.new_stop == D("50.00")
    pos = replace(pos, qty=50, half_sold=True, stop=t1.new_stop, session_high=D("51"))

    # ADR 6.0% selects the entry EMA9 of 40. Close 39.99 is under it.
    pos = replace(pos, adr_pct_at_entry=D("6"), last_close=D("39.99"))
    trail = _only(evaluate_management(pos, config=CFG), "trail_exit")
    assert trail.approval == "tap"
    assert trail.broker_step == "market_exit"
    assert trail.trail_period == 9
    assert trail.trail_ema == D("40")
    assert trail.sell_qty == 50
    assert trail.protect_qty == 0


def test_scenario_day3_then_trail_on_ema21() -> None:
    # Third close after entry is 50.01, above the 50 fill. High 55 < T1 56.
    pos = _pos(closes_after_entry=3, last_close=D("50.01"), session_high=D("55"))
    day3 = _only(evaluate_management(pos, config=CFG), "day3_sell_half")
    assert day3.approval == "tap"
    assert day3.broker_step == "day3_sell_half"
    assert day3.sell_qty == 50
    assert day3.new_stop == D("50.00")
    pos = replace(pos, qty=50, half_sold=True, stop=day3.new_stop, closes_after_entry=4)

    # ADR 5.9% selects the entry EMA21 of 30. Close 29.99 is under it.
    # The same close is also under EMA9 (40); the split must ignore EMA9.
    pos = replace(
        pos,
        adr_pct_at_entry=D("5.9"),
        ema9_at_entry=D("40"),
        ema21_at_entry=D("30"),
        last_close=D("29.99"),
        session_high=D("51"),
    )
    trail = _only(evaluate_management(pos, config=CFG), "trail_exit")
    assert trail.trail_period == 21
    assert trail.trail_ema == D("30")
    assert trail.sell_qty == 50
    assert trail.approval == "tap"
    assert trail.broker_step == "market_exit"


def test_scenario_exit_before_earnings_sells_the_whole_position() -> None:
    # Earnings in 2 sessions, half not sold. The stop can already be above
    # the fill; the position still comes out.
    pos = _pos(sessions_to_earnings=2, stop=D("60"), entry_low=D("47"))
    exit_ = _only(evaluate_management(pos, config=CFG), "exit_before_earnings")
    assert exit_.approval == "tap"
    assert exit_.broker_step == "market_exit"
    assert exit_.sell_qty == 100
    assert exit_.protect_qty == 0
    assert exit_.new_stop is None
