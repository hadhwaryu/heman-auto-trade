"""Property tests for SPEC §13. Money stays Decimal. Thresholds come from config.

Expected import:
    scanner.core.positions.management.evaluate_management
    scanner.core.positions.management.ManagedPosition
"""

from __future__ import annotations

from decimal import Decimal

from hypothesis import given
from hypothesis import strategies as st

from scanner.core.positions.management import ManagedPosition, evaluate_management
from tests.fakes.t10 import (
    CFG,
    D,
    breakeven_stop,
    quiet_position,
    raised_stop,
    trail_period,
)

_TICK = Decimal(str(CFG["risk"]["price_tick"]))
_DAY3 = int(CFG["positions"]["sell_half_close_number"])
_EARN = int(CFG["positions"]["exit_before_earnings_sessions"])
_FAST = int(CFG["positions"]["trail_fast_ema"])


def _cents(lo: int, hi: int) -> st.SearchStrategy[Decimal]:
    return st.integers(min_value=lo, max_value=hi).map(lambda n: Decimal(n) / Decimal(100))


def _position(**overrides: object) -> ManagedPosition:
    return ManagedPosition(**quiet_position(**overrides))


@given(
    entry_low=_cents(100, 8000),
    last_close=_cents(100, 8000),
    stop=_cents(100, 8000),
)
def test_raise_stop_matches_the_spec_formula_and_stays_on_the_tick(
    entry_low: Decimal, last_close: Decimal, stop: Decimal
) -> None:
    # Other rules are held off: no T1, no day-3, no half sold, no earnings.
    pos = _position(
        entry_low=entry_low,
        last_close=last_close,
        stop=stop,
        session_high=D("1"),
        t1=D("100000"),
        closes_after_entry=0,
        half_sold=False,
        sessions_to_earnings=None,
        qty=40,
    )
    actions = evaluate_management(pos, config=CFG)
    expected = raised_stop(entry_low=entry_low, last_close=last_close, stop=stop, config=CFG)
    raises = [action for action in actions if action.rule == "raise_stop"]
    if expected is None:
        assert raises == []
        return
    assert len(raises) == 1
    action = raises[0]
    assert action.new_stop == expected
    assert action.new_stop > stop
    assert action.new_stop % _TICK == 0
    assert type(action.new_stop) is Decimal
    assert action.approval == "tap"
    assert action.broker_step == "patch_stops"
    assert action.sell_qty == 0
    assert action.protect_qty == 40
    again = evaluate_management(
        _position(
            entry_low=entry_low,
            last_close=last_close,
            stop=expected,
            session_high=D("1"),
            t1=D("100000"),
            qty=40,
        ),
        config=CFG,
    )
    assert all(action.rule != "raise_stop" for action in again)


@given(
    qty=st.integers(min_value=2, max_value=400),
    fill=_cents(200, 5000),
    extra=_cents(0, 50),
)
def test_t1_sells_floor_half_and_ceilings_breakeven(
    qty: int, fill: Decimal, extra: Decimal
) -> None:
    high = fill + D("20")
    pos = _position(
        qty=qty,
        avg_fill=fill,
        stop=fill - D("1"),
        t1=high,
        session_high=high + extra,
        entry_low=fill - D("2"),
        half_sold=False,
        closes_after_entry=0,
        sessions_to_earnings=None,
        last_close=fill,
    )
    actions = evaluate_management(pos, config=CFG)
    t1 = [action for action in actions if action.rule == "t1_half_sell"]
    assert len(t1) == 1
    action = t1[0]
    assert action.approval == "plan"
    assert action.broker_step == "oco_breakeven"
    assert action.sell_qty == qty // 2
    assert action.protect_qty == qty - qty // 2
    assert action.new_stop == breakeven_stop(fill, CFG)
    assert action.new_stop >= fill
    assert action.new_stop - fill < _TICK
    assert "day3_sell_half" not in {item.rule for item in actions}


@given(qty=st.integers(min_value=2, max_value=400), bump=_cents(1, 500))
def test_day3_sells_floor_half_only_on_the_configured_close(qty: int, bump: Decimal) -> None:
    pos = _position(
        qty=qty,
        closes_after_entry=_DAY3,
        last_close=D("50") + bump,
        session_high=D("55"),
        t1=D("56"),
        half_sold=False,
        sessions_to_earnings=None,
        entry_low=D("47"),
        stop=D("48"),
    )
    actions = evaluate_management(pos, config=CFG)
    day3 = [action for action in actions if action.rule == "day3_sell_half"]
    assert len(day3) == 1
    assert day3[0].sell_qty == qty // 2
    assert day3[0].protect_qty == qty - qty // 2
    assert day3[0].new_stop == breakeven_stop(D("50"), CFG)
    assert day3[0].approval == "tap"
    assert day3[0].broker_step == "day3_sell_half"
    early = evaluate_management(
        _position(
            qty=qty,
            closes_after_entry=_DAY3 - 1,
            last_close=D("50") + bump,
            session_high=D("55"),
        ),
        config=CFG,
    )
    assert all(action.rule != "day3_sell_half" for action in early)


@given(
    adr=st.sampled_from((D("5.90"), D("5.99"), D("6"), D("6.00"), D("6.01"), D("8"))),
    close=_cents(1000, 5000),
    qty=st.integers(min_value=1, max_value=200),
)
def test_trail_period_follows_the_config_split(adr: Decimal, close: Decimal, qty: int) -> None:
    period = trail_period(adr, CFG)
    ema9 = D("40")
    ema21 = D("30")
    selected = ema9 if period == _FAST else ema21
    pos = _position(
        half_sold=True,
        qty=qty,
        stop=D("50"),
        entry_low=D("47"),
        adr_pct_at_entry=adr,
        ema9_at_entry=ema9,
        ema21_at_entry=ema21,
        last_close=close,
        session_high=D("51"),
        t1=D("56"),
        closes_after_entry=0,
        sessions_to_earnings=None,
    )
    actions = evaluate_management(pos, config=CFG)
    trail = [action for action in actions if action.rule == "trail_exit"]
    if close < selected:
        assert len(trail) == 1
        assert trail[0].trail_period == period
        assert trail[0].trail_ema == selected
        assert trail[0].sell_qty == qty
        assert trail[0].protect_qty == 0
        assert trail[0].new_stop is None
        assert trail[0].approval == "tap"
        assert trail[0].broker_step == "market_exit"
    else:
        assert trail == []


@given(
    sessions=st.integers(min_value=0, max_value=8),
    half=st.booleans(),
    stop=_cents(4000, 6000),
)
def test_earnings_exit_respects_the_window_and_breakeven_guard(
    sessions: int, half: bool, stop: Decimal
) -> None:
    pos = _position(
        sessions_to_earnings=sessions,
        half_sold=half,
        stop=stop,
        avg_fill=D("50"),
        entry_low=stop,  # low == stop, so raise-stop stays quiet
        session_high=D("51"),
        t1=D("56"),
        closes_after_entry=0,
        last_close=D("50"),
        qty=80,
    )
    actions = evaluate_management(pos, config=CFG)
    earnings = [action for action in actions if action.rule == "exit_before_earnings"]
    be = breakeven_stop(D("50"), CFG)
    should = sessions <= _EARN and (not half or stop < be)
    if should:
        assert len(earnings) == 1
        assert earnings[0].sell_qty == 80
        assert earnings[0].protect_qty == 0
        assert earnings[0].approval == "tap"
        assert earnings[0].broker_step == "market_exit"
    else:
        assert earnings == []


@given(
    qty=st.integers(min_value=0, max_value=80),
    high=_cents(100, 9000),
    close=_cents(100, 9000),
    low=_cents(100, 9000),
    adr=st.sampled_from((D("4"), D("5.9"), D("6"), D("7"))),
    closes=st.integers(min_value=0, max_value=6),
    half=st.booleans(),
    sessions=st.one_of(st.none(), st.integers(min_value=0, max_value=5)),
)
def test_every_emitted_action_obeys_its_spec_condition(
    qty: int,
    high: Decimal,
    close: Decimal,
    low: Decimal,
    adr: Decimal,
    closes: int,
    half: bool,
    sessions: int | None,
) -> None:
    pos = _position(
        qty=qty,
        session_high=high,
        last_close=close,
        entry_low=low,
        adr_pct_at_entry=adr,
        closes_after_entry=closes,
        half_sold=half,
        sessions_to_earnings=sessions,
        avg_fill=D("50"),
        stop=D("48"),
        t1=D("56"),
        ema9_at_entry=D("40"),
        ema21_at_entry=D("30"),
    )
    actions = evaluate_management(pos, config=CFG)
    if qty == 0:
        assert actions == ()
        return
    rules = {action.rule for action in actions}
    assert "t1_half_sell" not in rules or "day3_sell_half" not in rules
    period = trail_period(adr, CFG)
    selected = D("40") if period == _FAST else D("30")
    be = breakeven_stop(D("50"), CFG)
    for action in actions:
        assert action.rule in {
            "raise_stop",
            "t1_half_sell",
            "day3_sell_half",
            "trail_exit",
            "exit_before_earnings",
        }
        assert 0 <= action.sell_qty <= qty
        assert action.protect_qty >= 0
        if action.new_stop is not None:
            assert type(action.new_stop) is Decimal
            assert action.new_stop % _TICK == 0
        if action.rule == "raise_stop":
            assert action.new_stop == raised_stop(
                entry_low=low, last_close=close, stop=D("48"), config=CFG
            )
            assert action.approval == "tap"
            assert action.broker_step == "patch_stops"
        elif action.rule == "t1_half_sell":
            assert half is False and qty >= 2 and high >= D("56")
            assert action.approval == "plan"
            assert action.sell_qty == qty // 2
            assert action.new_stop == be
        elif action.rule == "day3_sell_half":
            assert half is False and qty >= 2 and closes >= _DAY3
            assert close > D("50") and high < D("56")
            assert action.sell_qty == qty // 2
            assert action.approval == "tap"
        elif action.rule == "trail_exit":
            assert close < selected
            assert action.trail_period == period
            assert action.trail_ema == selected
            assert half or "t1_half_sell" in rules
            assert action.approval == "tap"
            assert action.broker_step == "market_exit"
        else:
            assert sessions is not None and sessions <= _EARN
            assert (not half) or D("48") < be
            assert action.sell_qty == qty
            assert action.approval == "tap"
            assert action.broker_step == "market_exit"
