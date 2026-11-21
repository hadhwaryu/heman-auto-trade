"""SPEC §13 position management, and the §12.3 rows that carry those actions.

Expected import (module does not exist yet — that ImportError is the right failure):

    scanner.core.positions.management.evaluate_management
    scanner.core.positions.management.ManagedPosition  # frozen dataclass
    scanner.core.positions.management.ManagementAction  # frozen dataclass

``evaluate_management(position, *, config) -> tuple[ManagementAction, ...]``

ManagedPosition fields, all prices Decimal:
    ticker, strategy, qty, avg_fill, stop, t1, entry_low, last_close,
    session_high, half_sold, closes_after_entry, adr_pct_at_entry,
    ema9_at_entry, ema21_at_entry, sessions_to_earnings (int | None)

ManagementAction fields:
    rule: raise_stop | t1_half_sell | day3_sell_half | trail_exit | exit_before_earnings
    approval: tap | plan
    new_stop: Decimal | None
    sell_qty: int
    protect_qty: int
    broker_step: patch_stops | oco_breakeven | day3_sell_half | market_exit
    trail_period: int | None
    trail_ema: Decimal | None

A float price raises TypeError. qty < 0 raises ValueError. qty == 0 returns ().

Rules (config positions.* — no magic numbers):
- Raise stop, Tap, broker_step patch_stops (every working stop). Entry-day low
  > current stop. New stop = min(entry low − stop_offset, last close − stop_offset)
  rounded up (§11.1). Emit only when that price is > current stop.
  sell_qty 0, protect_qty = qty.
- T1 half-sell, Plan, broker_step oco_breakeven. session_high >= t1, half not
  sold, qty >= 2. h = qty // 2, protect_qty = qty − h, new_stop = breakeven.
- Day-3 sell-half, Tap, broker_step day3_sell_half. closes_after_entry ==
  sell_half_close_number (closes after entry; entry day is not a close),
  last_close > avg_fill, half not sold, session_high < t1, qty >= 2.
  Same h / protect_qty / breakeven as T1.
- Trail exit, Tap, broker_step market_exit. After half_sold, last_close < the
  EMA frozen at entry. Period is trail_fast_ema when ADR% >= trail_adr_split,
  else trail_slow_ema. sell_qty = qty, protect_qty 0, new_stop None.
  trail_period and trail_ema record the choice.
- Exit before earnings, Tap, broker_step market_exit. sessions_to_earnings is
  not None and <= exit_before_earnings_sessions, and (half not sold OR stop
  < breakeven). sell_qty = qty, protect_qty 0, new_stop None.
- A broker stop fill is reconcile's job (§13 "Stop hit"). No rule is emitted
  for it.
"""

from __future__ import annotations

import copy
from decimal import Decimal

import pytest

from scanner.core.positions.management import (
    ManagedPosition,
    evaluate_management,
)
from tests.fakes.t10 import CFG, D, breakeven_stop, quiet_position, raised_stop


def _pos(**overrides: object) -> ManagedPosition:
    return ManagedPosition(**quiet_position(**overrides))


def _eval(**overrides: object) -> tuple[object, ...]:
    return evaluate_management(_pos(**overrides), config=CFG)


def _rules(actions: tuple[object, ...]) -> list[str]:
    return [action.rule for action in actions]


def test_config_holds_the_section_13_thresholds() -> None:
    assert Decimal(str(CFG["positions"]["stop_offset"])) == D("0.01")
    assert int(CFG["positions"]["sell_half_close_number"]) == 3
    assert Decimal(str(CFG["positions"]["trail_adr_split"])) == D("6")
    assert int(CFG["positions"]["trail_fast_ema"]) == 9
    assert int(CFG["positions"]["trail_slow_ema"]) == 21
    assert int(CFG["positions"]["exit_before_earnings_sessions"]) == 2
    assert Decimal(str(CFG["risk"]["price_tick"])) == D("0.01")


def test_raise_stop_hand_example_uses_the_lower_of_low_and_close() -> None:
    # entry low 50.00, last close 51.25, offset 0.01.
    # 50.00 − 0.01 = 49.99; 51.25 − 0.01 = 51.24; min = 49.99.
    # 49.99 is already on the $0.01 tick, so rounding up leaves 49.99.
    # Current stop 48.50. 49.99 > 48.50, so the stop is raised.
    actions = _eval(entry_low=D("50.00"), last_close=D("51.25"), stop=D("48.50"))
    assert _rules(actions) == ["raise_stop"]
    action = actions[0]
    assert action.new_stop == D("49.99")
    assert action.new_stop == raised_stop(
        entry_low=D("50.00"), last_close=D("51.25"), stop=D("48.50"), config=CFG
    )
    assert type(action.new_stop) is Decimal
    assert action.approval == "tap"
    assert action.broker_step == "patch_stops"
    assert action.sell_qty == 0
    assert action.protect_qty == 100
    assert action.trail_period is None
    assert action.trail_ema is None


def test_raise_stop_rounds_a_sub_cent_target_up() -> None:
    # entry low 50.004 − 0.01 = 49.994
    # last close 51.000 − 0.01 = 50.990
    # min = 49.994
    # 49.994 / 0.01 = 4999.4, ceiling = 5000, × 0.01 = 50.00
    actions = _eval(entry_low=D("50.004"), last_close=D("51"), stop=D("48"))
    assert _rules(actions) == ["raise_stop"]
    assert actions[0].new_stop == D("50.00")


def test_last_close_can_bind_below_the_entry_day_low() -> None:
    # min(50.00 − 0.01, 49.50 − 0.01) = min(49.99, 49.49) = 49.49
    actions = _eval(entry_low=D("50"), last_close=D("49.50"), stop=D("48"))
    assert actions[0].new_stop == D("49.49")
    assert actions[0].rule == "raise_stop"


@pytest.mark.parametrize(
    ("entry_low", "last_close", "stop"),
    [
        ("48.50", "60", "48.50"),  # low == stop: condition is strict >
        ("48.51", "60", "48.50"),  # low is 0.01 above, but low − 0.01 == stop
        ("50", "50", "49.99"),  # rounded target equals the current stop
    ],
)
def test_raise_stop_does_not_fire_at_the_boundary(
    entry_low: str, last_close: str, stop: str
) -> None:
    actions = _eval(entry_low=D(entry_low), last_close=D(last_close), stop=D(stop))
    assert "raise_stop" not in _rules(actions)
    assert (
        raised_stop(entry_low=D(entry_low), last_close=D(last_close), stop=D(stop), config=CFG)
        is None
    )


def test_raise_stop_fires_one_tick_above_the_equal_boundary() -> None:
    # entry low 48.52 − 0.01 = 48.51, and 48.51 > stop 48.50.
    actions = _eval(entry_low=D("48.52"), last_close=D("60"), stop=D("48.50"))
    assert _rules(actions) == ["raise_stop"]
    assert actions[0].new_stop == D("48.51")


def test_raise_stop_reads_stop_offset_from_config() -> None:
    # offset 0.05: min(50 − 0.05, 51 − 0.05) = min(49.95, 50.95) = 49.95
    cfg = copy.deepcopy(CFG)
    cfg["positions"]["stop_offset"] = "0.05"
    actions = evaluate_management(
        _pos(entry_low=D("50"), last_close=D("51"), stop=D("40")),
        config=cfg,
    )
    assert actions[0].new_stop == D("49.95")


def test_t1_reference_ticket_sells_62_and_moves_the_stop_to_breakeven() -> None:
    # SPEC §20.2 reference shape: 125 shares, average fill 58.18, T1 63.50.
    # h = floor(125 / 2) = 62. Remaining protection = 125 − 62 = 63.
    # 58.18 is on the tick, so the breakeven ceiling stays 58.18.
    # High equal to T1 reaches T1. This step is the approved plan, not a tap.
    actions = _eval(
        qty=125,
        avg_fill=D("58.18"),
        stop=D("55.52"),
        t1=D("63.50"),
        session_high=D("63.50"),
        entry_low=D("55"),
    )
    assert _rules(actions) == ["t1_half_sell"]
    action = actions[0]
    assert action.approval == "plan"
    assert action.broker_step == "oco_breakeven"
    assert action.sell_qty == 62
    assert action.protect_qty == 63
    assert action.new_stop == D("58.18")
    assert action.new_stop == breakeven_stop(D("58.18"), CFG)


def test_t1_one_tick_under_the_target_does_not_fire() -> None:
    actions = _eval(
        qty=125,
        avg_fill=D("58.18"),
        t1=D("63.50"),
        session_high=D("63.49"),
        entry_low=D("55"),
    )
    assert "t1_half_sell" not in _rules(actions)


def test_t1_breakeven_rounds_the_average_fill_up() -> None:
    # 58.184 ceilings to 58.19 (§11.1).
    actions = _eval(
        qty=10,
        avg_fill=D("58.184"),
        t1=D("63.50"),
        session_high=D("63.50"),
        entry_low=D("55"),
        stop=D("55"),
    )
    assert actions[0].rule == "t1_half_sell"
    assert actions[0].new_stop == D("58.19")
    assert actions[0].sell_qty == 5
    assert actions[0].protect_qty == 5


def test_t1_is_not_placed_for_a_one_share_position() -> None:
    # §12.3: qty = 1, no split, T1 is not placed.
    actions = _eval(qty=1, t1=D("56"), session_high=D("56"), entry_low=D("40"), stop=D("40"))
    assert "t1_half_sell" not in _rules(actions)


def test_t1_does_not_fire_again_after_the_half_is_sold() -> None:
    actions = _eval(half_sold=True, session_high=D("56"), entry_low=D("40"), stop=D("50"))
    assert "t1_half_sell" not in _rules(actions)


def test_day3_hand_example_sells_half_and_moves_the_stop_to_breakeven() -> None:
    # sell_half_close_number is 3: the third close after entry, entry excluded.
    # Close 50.01 is above the 50.00 average fill. High 55 is below T1 56.
    # h = floor(100 / 2) = 50. Remaining protection = 50. Breakeven = 50.00.
    assert int(CFG["positions"]["sell_half_close_number"]) == 3
    actions = _eval(closes_after_entry=3, last_close=D("50.01"), session_high=D("55"))
    assert _rules(actions) == ["day3_sell_half"]
    action = actions[0]
    assert action.approval == "tap"
    assert action.broker_step == "day3_sell_half"
    assert action.sell_qty == 50
    assert action.protect_qty == 50
    assert action.new_stop == D("50.00")


def test_day3_reference_quantity_sells_62_of_125() -> None:
    actions = _eval(
        qty=125,
        closes_after_entry=3,
        last_close=D("50.01"),
        session_high=D("55"),
    )
    assert actions[0].rule == "day3_sell_half"
    assert actions[0].sell_qty == 62
    assert actions[0].protect_qty == 63


@pytest.mark.parametrize(
    ("closes", "close"),
    [
        (2, "51"),  # one close short of the third
        (3, "50"),  # third close equal to entry, not above
        (3, "49.99"),  # third close under entry
    ],
)
def test_day3_boundaries_do_not_sell(closes: int, close: str) -> None:
    actions = _eval(closes_after_entry=closes, last_close=D(close), session_high=D("55"))
    assert "day3_sell_half" not in _rules(actions)


def test_day3_does_not_fire_when_the_high_has_reached_t1() -> None:
    # High == T1 means the half-sell is the plan's OCO, not a day-3 tap.
    actions = _eval(closes_after_entry=3, last_close=D("51"), session_high=D("56"))
    assert "t1_half_sell" in _rules(actions)
    assert "day3_sell_half" not in _rules(actions)


def test_day3_does_not_fire_once_the_half_is_sold() -> None:
    actions = _eval(
        half_sold=True,
        closes_after_entry=3,
        last_close=D("51"),
        session_high=D("55"),
        stop=D("50"),
        entry_low=D("47"),
    )
    assert "day3_sell_half" not in _rules(actions)


def test_day3_close_number_comes_from_config() -> None:
    cfg = copy.deepcopy(CFG)
    cfg["positions"]["sell_half_close_number"] = 4
    early = evaluate_management(
        _pos(closes_after_entry=3, last_close=D("51"), session_high=D("55")),
        config=cfg,
    )
    on_time = evaluate_management(
        _pos(closes_after_entry=4, last_close=D("51"), session_high=D("55")),
        config=cfg,
    )
    assert "day3_sell_half" not in _rules(early)
    assert _rules(on_time) == ["day3_sell_half"]


@pytest.mark.parametrize(
    ("adr", "period", "close", "fires"),
    [
        ("6", 9, "39.99", True),  # exactly the split → EMA9, close under it
        ("6.0", 9, "40.00", False),  # close == EMA9, rule is strict <
        ("6.01", 9, "39.99", True),  # just above the split
        ("5.99", 21, "29.99", True),  # just below the split → EMA21
        ("5.9", 21, "29.99", True),  # the named 5.9% case
        ("5.9", 21, "35.00", False),  # 35 is under EMA9 but not under EMA21
        ("6", 9, "35.00", True),  # same close uses EMA9 and does exit
        ("5.9", 21, "30.00", False),  # close == EMA21
    ],
)
def test_trail_adr_split_boundaries(adr: str, period: int, close: str, fires: bool) -> None:
    # EMAs are the entry-session values: EMA9 = 40, EMA21 = 30. They do not move.
    actions = _eval(
        half_sold=True,
        stop=D("50"),
        entry_low=D("47"),
        adr_pct_at_entry=D(adr),
        last_close=D(close),
        session_high=D("51"),
        closes_after_entry=0,
        sessions_to_earnings=None,
    )
    trail = [action for action in actions if action.rule == "trail_exit"]
    if not fires:
        assert trail == []
        return
    assert len(trail) == 1
    action = trail[0]
    assert action.approval == "tap"
    assert action.broker_step == "market_exit"
    assert action.trail_period == period
    expected_ema = D("40") if period == 9 else D("30")
    assert action.trail_ema == expected_ema
    assert action.sell_qty == 100
    assert action.protect_qty == 0
    assert action.new_stop is None


def test_trail_does_not_fire_before_the_half_is_sold() -> None:
    actions = _eval(
        half_sold=False,
        adr_pct_at_entry=D("6"),
        last_close=D("39"),
        entry_low=D("47"),
        session_high=D("51"),
    )
    assert "trail_exit" not in _rules(actions)


def test_trail_split_comes_from_config() -> None:
    # Split moved to 7. ADR 6 is now below it, so the frozen EMA is EMA21.
    # Close 35 is under 40 and not under 30, so there is no exit.
    cfg = copy.deepcopy(CFG)
    cfg["positions"]["trail_adr_split"] = "7"
    actions = evaluate_management(
        _pos(half_sold=True, stop=D("50"), adr_pct_at_entry=D("6"), last_close=D("35")),
        config=cfg,
    )
    assert "trail_exit" not in _rules(actions)


@pytest.mark.parametrize(
    ("sessions", "half", "stop", "fires"),
    [
        (2, False, "60", True),  # exactly 2 sessions, no half sold
        (3, False, "48", False),  # one session outside the window
        (1, False, "48", True),
        (0, False, "48", True),  # earnings this session is within 2
        (2, True, "50", False),  # half sold and stop == breakeven 50.00
        (2, True, "49.99", True),  # half sold and stop one tick under breakeven
        (2, True, "50.01", False),
        (2, True, "60", False),
    ],
)
def test_exit_before_earnings_boundaries(sessions: int, half: bool, stop: str, fires: bool) -> None:
    actions = _eval(
        sessions_to_earnings=sessions,
        half_sold=half,
        stop=D(stop),
        entry_low=D("47"),
        session_high=D("51"),
        closes_after_entry=0,
        last_close=D("50"),
    )
    earnings = [action for action in actions if action.rule == "exit_before_earnings"]
    if not fires:
        assert earnings == []
        return
    assert len(earnings) == 1
    action = earnings[0]
    assert action.approval == "tap"
    assert action.broker_step == "market_exit"
    assert action.sell_qty == 100
    assert action.protect_qty == 0
    assert action.new_stop is None


def test_missing_earnings_date_does_not_exit() -> None:
    actions = _eval(sessions_to_earnings=None)
    assert "exit_before_earnings" not in _rules(actions)


def test_earnings_window_comes_from_config() -> None:
    cfg = copy.deepcopy(CFG)
    cfg["positions"]["exit_before_earnings_sessions"] = 1
    outside = evaluate_management(_pos(sessions_to_earnings=2), config=cfg)
    inside = evaluate_management(_pos(sessions_to_earnings=1), config=cfg)
    assert "exit_before_earnings" not in _rules(outside)
    assert _rules(inside) == ["exit_before_earnings"]


def test_stop_hit_is_not_a_management_action() -> None:
    # Session low is not an input. A high that never reaches T1 and a close
    # that is not a day-3 or trail signal stays empty even if the stop is
    # above the last close (the broker already filled it, §14).
    actions = _eval(last_close=D("40"), stop=D("48"), entry_low=D("47"), session_high=D("51"))
    assert actions == ()


def test_quiet_position_has_no_action() -> None:
    assert _eval() == ()


def test_flat_position_has_no_action() -> None:
    assert _eval(qty=0, session_high=D("80"), closes_after_entry=3, last_close=D("80")) == ()


def test_float_price_is_rejected() -> None:
    with pytest.raises(TypeError):
        _eval(avg_fill=50.0)  # type: ignore[arg-type]


def test_negative_quantity_is_rejected() -> None:
    with pytest.raises(ValueError):
        _eval(qty=-1)
