"""SPEC §14 steps 2–3 and §12.3 b/c: fills update state; split and T1 triggers."""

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


def _stop(qty: int, order_id: str = "stop-1") -> OpenOrder:
    return OpenOrder(
        order_id=order_id,
        symbol="QBRK",
        side="sell",
        qty=qty,
        order_type="stop",
        status="open",
        stop_price=Decimal("55.52"),
        plan_ref="apr-1",
    )


def test_entry_fill_creates_position_at_actual_average_price() -> None:
    fills = (
        FillActivity(
            symbol="QNEG",
            side="buy",
            qty=50,
            price=Decimal("41.10"),
            order_id="entry-1",
        ),
    )
    positions = apply_broker_fills(
        positions=(),
        fills=fills,
        recorded_stop=Decimal("38.00"),
        recorded_t1=Decimal("45.00"),
        approval_id="apr-9",
        strategy="catalyst.ep2",
    )
    assert len(positions) == 1
    assert positions[0].ticker == "QNEG"
    assert positions[0].qty == 50
    assert positions[0].avg_price == Decimal("41.10")
    assert positions[0].stop_price == Decimal("38.00")


def test_partial_fill_accumulates_qty_and_average() -> None:
    first = (
        FillActivity(
            symbol="QBRK",
            side="buy",
            qty=40,
            price=Decimal("58.00"),
            order_id="e1",
        ),
    )
    mid = apply_broker_fills(
        positions=(),
        fills=first,
        recorded_stop=Decimal("55.00"),
        recorded_t1=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    second = (
        FillActivity(
            symbol="QBRK",
            side="buy",
            qty=60,
            price=Decimal("58.50"),
            order_id="e1",
        ),
    )
    positions = apply_broker_fills(
        positions=mid,
        fills=second,
        recorded_stop=Decimal("55.00"),
        recorded_t1=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    assert positions[0].qty == 100
    assert positions[0].avg_price == Decimal("58.30")


def test_gap_through_stop_closes_at_actual_fill_price() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=100,
        avg_price=Decimal("58.20"),
        stop_price=Decimal("55.52"),
        stop_order_id="stop-1",
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    fills = (
        FillActivity(
            symbol="QBRK",
            side="sell",
            qty=100,
            price=Decimal("54.90"),
            order_id="stop-1",
        ),
    )
    positions = apply_broker_fills(
        positions=(pos,),
        fills=fills,
        recorded_stop=Decimal("55.52"),
        recorded_t1=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    assert positions == ()


def test_qty_ge_2_with_unsplit_stop_flags_split_protection() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=100,
        avg_price=Decimal("58.20"),
        stop_price=Decimal("55.52"),
        stop_order_id="stop-1",
        t1_price=Decimal("62.00"),
        half_sold=False,
        split_done=False,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(_stop(100),),
    )
    assert "QBRK" in outcome.split_protection_tickers


def test_qty_1_does_not_flag_split_protection() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=1,
        avg_price=Decimal("58.20"),
        stop_price=Decimal("55.52"),
        stop_order_id="stop-1",
        t1_price=Decimal("62.00"),
        half_sold=False,
        split_done=False,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 1, Decimal("58.20")),),
        orders=(_stop(1),),
    )
    assert outcome.split_protection_tickers == ()


def test_t1_fill_reduces_qty_sets_half_sold_and_flags_t1_hit() -> None:
    full = PositionRecord(
        ticker="QBRK",
        qty=100,
        avg_price=Decimal("58.20"),
        stop_price=Decimal("55.52"),
        stop_order_id="stop-rem",
        t1_price=Decimal("62.00"),
        half_sold=False,
        split_done=True,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    t1_fill = (
        FillActivity(
            symbol="QBRK",
            side="sell",
            qty=50,
            price=Decimal("62.00"),
            order_id="oco-lim",
            is_t1=True,
        ),
    )
    after = apply_broker_fills(
        positions=(full,),
        fills=t1_fill,
        recorded_stop=Decimal("55.52"),
        recorded_t1=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    assert after[0].qty == 50
    assert after[0].half_sold is True
    outcome = reconcile(
        state_positions=after,
        broker_positions=(BrokerPosition("QBRK", 50, Decimal("58.20")),),
        orders=(_stop(50, order_id="stop-rem"),),
        recent_fills=t1_fill,
    )
    assert "QBRK" in outcome.t1_hit_tickers
