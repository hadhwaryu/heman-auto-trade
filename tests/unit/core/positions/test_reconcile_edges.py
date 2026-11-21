"""Edge coverage for reconcile / fills (money module 100% branches)."""

from __future__ import annotations

from decimal import Decimal

from scanner.core.positions import (
    BrokerPosition,
    FillActivity,
    OpenOrder,
    PositionRecord,
    apply_broker_fills,
    reconcile,
)


def test_sell_fill_with_no_existing_position_is_ignored() -> None:
    out = apply_broker_fills(
        positions=(),
        fills=(
            FillActivity(
                symbol="QBRK",
                side="sell",
                qty=10,
                price=Decimal("55.00"),
                order_id="x",
            ),
        ),
        recorded_stop=Decimal("55.00"),
        recorded_t1=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    assert out == ()


def test_buy_fill_preserves_existing_optional_fields() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=10,
        avg_price=Decimal("58.00"),
        stop_price=Decimal("55.00"),
        stop_order_id="stop-1",
        t1_price=None,
        half_sold=False,
        split_done=False,
        strategy="",
        approval_id="",
    )
    out = apply_broker_fills(
        positions=(pos,),
        fills=(
            FillActivity(
                symbol="QBRK",
                side="buy",
                qty=5,
                price=Decimal("59.00"),
                order_id="e2",
            ),
        ),
        recorded_stop=Decimal("55.00"),
        recorded_t1=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    assert out[0].qty == 15
    assert out[0].t1_price == Decimal("62.00")
    assert out[0].strategy == "breakout.brk"
    assert out[0].approval_id == "apr-1"
    assert out[0].stop_order_id == "stop-1"


def test_non_t1_partial_sell_keeps_half_sold_false() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=100,
        avg_price=Decimal("58.00"),
        stop_price=Decimal("55.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    out = apply_broker_fills(
        positions=(pos,),
        fills=(
            FillActivity(
                symbol="QBRK",
                side="sell",
                qty=10,
                price=Decimal("60.00"),
                order_id="s1",
                is_t1=False,
            ),
        ),
        recorded_stop=Decimal("55.00"),
        recorded_t1=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    assert out[0].qty == 90
    assert out[0].half_sold is False


def test_open_stop_qty_skips_other_symbol_buys_and_terminals() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=10,
        avg_price=Decimal("58.00"),
        stop_price=Decimal("55.00"),
        stop_order_id="stop-1",
        t1_price=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    orders = (
        OpenOrder(
            order_id="other",
            symbol="OTHER",
            side="sell",
            qty=99,
            order_type="stop",
            status="open",
            plan_ref="apr-1",
        ),
        OpenOrder(
            order_id="buy",
            symbol="QBRK",
            side="buy",
            qty=1,
            order_type="stop",
            status="open",
            plan_ref="apr-1",
        ),
        OpenOrder(
            order_id="dead",
            symbol="QBRK",
            side="sell",
            qty=10,
            order_type="stop",
            status="canceled",
            plan_ref="apr-1",
        ),
        OpenOrder(
            order_id="lim",
            symbol="QBRK",
            side="sell",
            qty=10,
            order_type="limit",
            status="open",
            plan_ref="apr-1",
            parent_order_id="oco-parent",  # child leg — skipped by working_sell_qty
        ),
        OpenOrder(
            order_id="stop-1",
            symbol="QBRK",
            side="sell",
            qty=10,
            order_type="stop",
            status="open",
            stop_price=Decimal("55.00"),
            plan_ref="apr-1",
        ),
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 10, Decimal("58.00")),),
        orders=orders,
    )
    assert outcome.mismatch_open is False


def test_broker_qty_mismatch_and_orphan_terminal_ignored() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=10,
        avg_price=Decimal("58.00"),
        stop_price=Decimal("55.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 9, Decimal("58.00")),),
        orders=(
            OpenOrder(
                order_id="dead",
                symbol="QBRK",
                side="sell",
                qty=9,
                order_type="stop",
                status="filled",
                plan_ref=None,
            ),
            OpenOrder(
                order_id="stop",
                symbol="QBRK",
                side="sell",
                qty=9,
                order_type="stop",
                status="open",
                plan_ref="apr-1",
            ),
        ),
    )
    assert outcome.mismatch_open is True
    assert any("qty state" in d for d in outcome.mismatches)


def test_broker_only_position_is_mismatch() -> None:
    outcome = reconcile(
        state_positions=(),
        broker_positions=(BrokerPosition("QBRK", 5, Decimal("58.00")),),
        orders=(),
    )
    assert outcome.mismatch_open is True
    assert any("missing in state" in d for d in outcome.mismatches)


def test_recent_fill_t1_dedupes_ticker() -> None:
    fills = (
        FillActivity(
            symbol="QBRK",
            side="sell",
            qty=5,
            price=Decimal("62.00"),
            order_id="a",
            is_t1=True,
        ),
        FillActivity(
            symbol="QBRK",
            side="sell",
            qty=5,
            price=Decimal("62.00"),
            order_id="b",
            is_t1=True,
        ),
    )
    outcome = reconcile(
        state_positions=(),
        broker_positions=(),
        orders=(),
        recent_fills=fills,
    )
    assert outcome.t1_hit_tickers == ("QBRK",)




def test_clear_mismatch_true_when_repairs_present() -> None:
    from scanner.core.positions import clear_mismatch_if_clean

    outcome = reconcile(
        state_positions=(
            PositionRecord(
                ticker="QBRK",
                qty=10,
                avg_price=Decimal("58.00"),
                stop_price=Decimal("55.00"),
                approval_id="apr-1",
                strategy="breakout.brk",
            ),
        ),
        broker_positions=(BrokerPosition("QBRK", 10, Decimal("58.00")),),
        orders=(),
    )
    assert outcome.repairs
    assert clear_mismatch_if_clean(outcome) is True
