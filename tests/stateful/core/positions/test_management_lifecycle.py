"""SPEC §13 lifecycle: random nights never emit an action the position does not allow.

Expected import:
    scanner.core.positions.management.evaluate_management
    scanner.core.positions.management.ManagedPosition
"""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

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
_SELLS = frozenset({"t1_half_sell", "day3_sell_half", "trail_exit", "exit_before_earnings"})


def _cents(lo: int, hi: int) -> st.SearchStrategy[Decimal]:
    return st.integers(min_value=lo, max_value=hi).map(lambda n: Decimal(n) / Decimal(100))


class ManagementMachine(RuleBasedStateMachine):
    """One open position. Each step is a nightly evaluation."""

    def __init__(self) -> None:
        super().__init__()
        self.pos = ManagedPosition(
            **quiet_position(qty=80, t1=D("60"), avg_fill=D("50"), stop=D("45"))
        )

    def _selected_ema(self) -> tuple[int, Decimal]:
        period = trail_period(self.pos.adr_pct_at_entry, CFG)
        ema = self.pos.ema9_at_entry if period == _FAST else self.pos.ema21_at_entry
        return period, ema

    def _check(self, actions: tuple[object, ...]) -> None:
        pos = self.pos
        rules = {action.rule for action in actions}
        assert "t1_half_sell" not in rules or "day3_sell_half" not in rules
        period, selected = self._selected_ema()
        be = breakeven_stop(pos.avg_fill, CFG)
        for action in actions:
            assert 0 <= action.sell_qty <= pos.qty
            assert action.protect_qty >= 0
            if action.new_stop is not None:
                assert type(action.new_stop) is Decimal
                assert action.new_stop % _TICK == 0
            if action.rule == "raise_stop":
                assert action.new_stop == raised_stop(
                    entry_low=pos.entry_low,
                    last_close=pos.last_close,
                    stop=pos.stop,
                    config=CFG,
                )
                assert action.approval == "tap"
                assert action.broker_step == "patch_stops"
                assert action.sell_qty == 0
            elif action.rule == "t1_half_sell":
                assert pos.half_sold is False and pos.qty >= 2
                assert pos.session_high >= pos.t1
                assert action.approval == "plan"
                assert action.broker_step == "oco_breakeven"
                assert action.sell_qty == pos.qty // 2
                assert action.protect_qty == pos.qty - action.sell_qty
                assert action.new_stop == be
            elif action.rule == "day3_sell_half":
                assert pos.half_sold is False and pos.qty >= 2
                assert pos.closes_after_entry >= _DAY3
                assert pos.last_close > pos.avg_fill
                assert pos.session_high < pos.t1
                assert action.approval == "tap"
                assert action.broker_step == "day3_sell_half"
                assert action.sell_qty == pos.qty // 2
            elif action.rule == "trail_exit":
                assert pos.last_close < selected
                assert action.trail_period == period
                assert action.trail_ema == selected
                assert action.approval == "tap"
                assert action.broker_step == "market_exit"
                assert action.protect_qty == 0
                assert pos.half_sold or "t1_half_sell" in rules
            else:
                assert action.rule == "exit_before_earnings"
                assert pos.sessions_to_earnings is not None
                assert pos.sessions_to_earnings <= _EARN
                assert (not pos.half_sold) or pos.stop < be
                assert action.sell_qty == pos.qty
                assert action.approval == "tap"
                assert action.broker_step == "market_exit"

    def _apply(self, actions: tuple[object, ...]) -> None:
        raises = [action for action in actions if action.rule == "raise_stop"]
        sells = [action for action in actions if action.rule in _SELLS]
        pos = self.pos
        if len(raises) == 1 and raises[0].new_stop is not None:
            pos = replace(pos, stop=raises[0].new_stop)
        if len(sells) == 1:
            action = sells[0]
            if action.rule in {"t1_half_sell", "day3_sell_half"}:
                pos = replace(
                    pos,
                    qty=pos.qty - action.sell_qty,
                    half_sold=True,
                    stop=action.new_stop if action.new_stop is not None else pos.stop,
                )
            else:
                pos = replace(pos, qty=0)
        self.pos = pos

    def _step(self) -> None:
        actions = evaluate_management(self.pos, config=CFG)
        if self.pos.qty == 0:
            assert actions == ()
            return
        self._check(actions)
        before = self.pos.qty
        self._apply(actions)
        assert self.pos.qty <= before
        assert self.pos.qty >= 0

    @rule(low=_cents(4000, 7000), close=_cents(4000, 7000), high=_cents(4000, 8000))
    def nudge_prices(self, low: Decimal, close: Decimal, high: Decimal) -> None:
        if self.pos.qty == 0:
            return
        self.pos = replace(self.pos, entry_low=low, last_close=close, session_high=high)
        self._step()

    @rule(above=st.booleans())
    def count_a_close(self, above: bool) -> None:
        if self.pos.qty == 0 or self.pos.half_sold:
            return
        close = self.pos.avg_fill + D("0.01") if above else self.pos.avg_fill
        self.pos = replace(
            self.pos,
            closes_after_entry=self.pos.closes_after_entry + 1,
            last_close=close,
            session_high=min(self.pos.session_high, self.pos.t1 - D("0.01")),
        )
        self._step()

    @rule(n=st.one_of(st.none(), st.integers(min_value=0, max_value=6)))
    def set_earnings(self, n: int | None) -> None:
        if self.pos.qty == 0:
            return
        self.pos = replace(self.pos, sessions_to_earnings=n)
        self._step()

    @rule(adr=st.sampled_from((D("5.90"), D("5.99"), D("6"), D("6.01"))))
    def freeze_trail_inputs(self, adr: Decimal) -> None:
        if self.pos.qty == 0:
            return
        self.pos = replace(
            self.pos,
            half_sold=True,
            adr_pct_at_entry=adr,
            last_close=D("35"),
            session_high=D("51"),
        )
        self._step()

    @invariant()
    def money_fields_stay_decimal(self) -> None:
        assert isinstance(self.pos.stop, Decimal)
        assert isinstance(self.pos.avg_fill, Decimal)
        assert isinstance(self.pos.ema9_at_entry, Decimal)
        assert isinstance(self.pos.ema21_at_entry, Decimal)
        assert self.pos.qty >= 0


ManagementMachine.TestCase.settings = settings(
    max_examples=15,
    stateful_step_count=12,
    deadline=None,
    derandomize=True,
)
TestManagementLifecycle = ManagementMachine.TestCase
