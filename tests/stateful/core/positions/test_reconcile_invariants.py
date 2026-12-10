"""SPEC §11.4 inv. 8 + §14: random fill/partial/cancel/T1 sequences.

After every step, either working sell qty == position qty, or reconcile reports
RECONCILE MISMATCH (Done-when stateful).
"""

from __future__ import annotations

from decimal import Decimal

from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from scanner.core.positions import (
    MISMATCH_NOTICE_PREFIX,
    BrokerPosition,
    FillActivity,
    OpenOrder,
    PositionRecord,
    apply_broker_fills,
    reconcile,
    working_sell_qty,
)

STOP = Decimal("55.52")
T1 = Decimal("62.00")
AVG = Decimal("58.20")


def _open_sells(qty_stop: int, qty_oco_limit: int, qty_oco_stop: int) -> list[OpenOrder]:
    """OCO is one working qty (parent); legs are children and must not double-count."""
    del qty_oco_stop  # same qty as limit leg under one OCO parent
    orders: list[OpenOrder] = []
    if qty_stop > 0:
        orders.append(
            OpenOrder(
                order_id="stop",
                symbol="QBRK",
                side="sell",
                qty=qty_stop,
                order_type="stop",
                status="open",
                stop_price=STOP,
                plan_ref="apr-1",
            )
        )
    if qty_oco_limit > 0:
        orders.append(
            OpenOrder(
                order_id="oco",
                symbol="QBRK",
                side="sell",
                qty=qty_oco_limit,
                order_type="limit",
                status="open",
                limit_price=T1,
                stop_price=STOP,
                plan_ref="apr-1",
                order_class="oco",
            )
        )
        orders.append(
            OpenOrder(
                order_id="oco-lim",
                symbol="QBRK",
                side="sell",
                qty=qty_oco_limit,
                order_type="limit",
                status="open",
                limit_price=T1,
                plan_ref="apr-1",
                parent_order_id="oco",
            )
        )
        orders.append(
            OpenOrder(
                order_id="oco-stop",
                symbol="QBRK",
                side="sell",
                qty=qty_oco_limit,
                order_type="stop",
                status="open",
                stop_price=STOP,
                plan_ref="apr-1",
                parent_order_id="oco",
            )
        )
    return orders


class ReconcileBook(RuleBasedStateMachine):
    """Simulated broker book for one ticker after an entry fill."""

    def __init__(self) -> None:
        super().__init__()
        self.qty = 0
        self.stop_qty = 0
        self.oco_limit_qty = 0
        self.oco_stop_qty = 0
        self.split_done = False
        self.half_sold = False
        self.avg = AVG

    def _position(self) -> tuple[PositionRecord, ...] | tuple[()]:
        if self.qty <= 0:
            return ()
        return (
            PositionRecord(
                ticker="QBRK",
                qty=self.qty,
                avg_price=self.avg,
                stop_price=STOP,
                stop_order_id="stop" if self.stop_qty > 0 else None,
                t1_price=T1,
                half_sold=self.half_sold,
                split_done=self.split_done,
                approval_id="apr-1",
                strategy="breakout.brk",
            ),
        )

    def _orders(self) -> tuple[OpenOrder, ...]:
        return tuple(_open_sells(self.stop_qty, self.oco_limit_qty, self.oco_stop_qty))

    def _broker(self) -> tuple[BrokerPosition, ...] | tuple[()]:
        if self.qty <= 0:
            return ()
        return (BrokerPosition("QBRK", self.qty, self.avg),)

    @rule(qty=st.integers(min_value=1, max_value=20))
    def entry_fill(self, qty: int) -> None:
        if self.qty > 0:
            return
        fills = (
            FillActivity(
                symbol="QBRK", side="buy", qty=qty, price=AVG, order_id="entry"
            ),
        )
        apply_broker_fills(
            positions=(),
            fills=fills,
            recorded_stop=STOP,
            recorded_t1=T1,
            approval_id="apr-1",
            strategy="breakout.brk",
        )
        self.qty = qty
        self.stop_qty = qty
        self.split_done = False
        self.half_sold = False

    @rule()
    def split_protection(self) -> None:
        if self.qty < 2 or self.split_done or self.half_sold:
            return
        half = self.qty // 2
        self.stop_qty = self.qty - half
        self.oco_limit_qty = half
        self.oco_stop_qty = half
        self.split_done = True

    @rule(n=st.integers(min_value=1, max_value=5))
    def partial_entry_add(self, n: int) -> None:
        """Partial buy add while still building (no split yet)."""
        if self.qty == 0 or self.split_done or self.half_sold:
            return
        self.qty += n
        self.stop_qty += n

    @rule()
    def t1_fill(self) -> None:
        if not self.split_done or self.half_sold or self.oco_limit_qty <= 0:
            return
        h = self.oco_limit_qty
        fills = (
            FillActivity(
                symbol="QBRK",
                side="sell",
                qty=h,
                price=T1,
                order_id="oco-lim",
                is_t1=True,
            ),
        )
        pos = self._position()
        apply_broker_fills(
            positions=pos,
            fills=fills,
            recorded_stop=STOP,
            recorded_t1=T1,
            approval_id="apr-1",
            strategy="breakout.brk",
        )
        self.qty -= h
        self.oco_limit_qty = 0
        self.oco_stop_qty = 0  # OCO stop cancelled on T1
        self.stop_qty = self.qty
        self.half_sold = True

    @rule()
    def cancel_oco(self) -> None:
        if not self.split_done or self.half_sold:
            return
        # Cancel OCO; restore full stop (protection continuous).
        freed = self.oco_limit_qty
        self.oco_limit_qty = 0
        self.oco_stop_qty = 0
        self.stop_qty += freed
        self.split_done = False

    @rule()
    def stop_out(self) -> None:
        if self.qty <= 0:
            return
        self.qty = 0
        self.stop_qty = 0
        self.oco_limit_qty = 0
        self.oco_stop_qty = 0
        self.split_done = False
        self.half_sold = False

    @rule()
    def inject_sell_qty_drift(self) -> None:
        """Force a book that violates inv. 8 — must surface as mismatch."""
        if self.qty <= 0 or self.stop_qty <= 0:
            return
        self.stop_qty = max(0, self.stop_qty - 1)

    @invariant()
    def sell_qty_matches_or_mismatch_raised(self) -> None:
        if self.qty <= 0 and not self._orders():
            return
        orders = self._orders()
        sell = working_sell_qty(orders, "QBRK")
        outcome = reconcile(
            state_positions=self._position(),
            broker_positions=self._broker(),
            orders=orders,
        )
        if sell == self.qty and self.qty > 0:
            # Healthy book: no mismatch from sell-qty, may still request split.
            assert outcome.mismatch_open is False or outcome.repairs
            if outcome.mismatch_open:
                assert any(MISMATCH_NOTICE_PREFIX in n for n in outcome.notices)
            return
        if sell == self.qty and self.qty == 0:
            assert outcome.mismatch_open is False
            return
        # Current quantity drift must surface as a mismatch or missing-stop repair.
        if sell == 0 and self.qty > 0 and not any(
            o.order_type == "stop" and o.status == "open" for o in orders
        ):
            assert outcome.repairs or outcome.mismatch_open
            return
        assert outcome.mismatch_open is True
        assert any(MISMATCH_NOTICE_PREFIX in n for n in outcome.notices)


ReconcileBook.TestCase.settings = settings(
    max_examples=40,
    stateful_step_count=25,
    deadline=None,
    derandomize=True,
)
TestReconcileBook = ReconcileBook.TestCase


def test_explicit_sequence_fill_split_t1_keeps_invariant() -> None:
    """Hand-rolled path: entry → split → T1 → working sell == remainder."""
    qty = 10
    half = qty // 2
    pos = PositionRecord(
        ticker="QBRK",
        qty=qty,
        avg_price=AVG,
        stop_price=STOP,
        stop_order_id="stop",
        t1_price=T1,
        half_sold=False,
        split_done=True,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    orders = tuple(_open_sells(qty - half, half, half))
    assert working_sell_qty(orders, "QBRK") == qty
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", qty, AVG),),
        orders=orders,
    )
    assert outcome.mismatch_open is False

    t1 = (
        FillActivity(
            symbol="QBRK", side="sell", qty=half, price=T1, order_id="oco-lim", is_t1=True
        ),
    )
    after = apply_broker_fills(
        positions=(pos,),
        fills=t1,
        recorded_stop=STOP,
        recorded_t1=T1,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    rem_orders = tuple(_open_sells(half, 0, 0))
    assert working_sell_qty(rem_orders, "QBRK") == after[0].qty
    outcome2 = reconcile(
        state_positions=after,
        broker_positions=(BrokerPosition("QBRK", after[0].qty, AVG),),
        orders=rem_orders,
        recent_fills=t1,
    )
    assert outcome2.mismatch_open is False
    assert "QBRK" in outcome2.t1_hit_tickers


def test_split_protection_repairs_prior_quantity_drift() -> None:
    """A repaired book is judged by its current working quantity."""
    state = ReconcileBook()
    state.entry_fill(qty=2)
    state.inject_sell_qty_drift()
    assert working_sell_qty(state._orders(), "QBRK") == 1
    state.sell_qty_matches_or_mismatch_raised()

    state.split_protection()
    assert working_sell_qty(state._orders(), "QBRK") == 2
    state.sell_qty_matches_or_mismatch_raised()
