"""Kill mutmut survivors in core/positions (SPEC §14). Exact fields and control flow."""

from __future__ import annotations

from decimal import Decimal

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


def test_new_entry_fill_sets_every_recorded_field() -> None:
    out = apply_broker_fills(
        positions=(),
        fills=(
            FillActivity(
                symbol="QBRK", side="buy", qty=10, price=AVG, order_id="e1"
            ),
        ),
        recorded_stop=STOP,
        recorded_t1=T1,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    p = out[0]
    assert p.ticker == "QBRK"
    assert p.qty == 10
    assert p.avg_price == AVG
    assert p.stop_price == STOP
    assert p.t1_price == T1
    assert p.approval_id == "apr-1"
    assert p.strategy == "breakout.brk"
    assert p.half_sold is False
    assert p.split_done is False


def test_buy_add_preserves_flags_and_stop_and_processes_all_fills() -> None:
    existing = PositionRecord(
        ticker="QBRK",
        qty=10,
        avg_price=AVG,
        stop_price=STOP,
        stop_order_id="stop-1",
        t1_price=T1,
        half_sold=False,
        split_done=True,
        strategy="breakout.brk",
        approval_id="apr-1",
    )
    # Two buys: continue-vs-break must process both.
    out = apply_broker_fills(
        positions=(existing,),
        fills=(
            FillActivity(symbol="QBRK", side="buy", qty=5, price=Decimal("59.00"), order_id="a"),
            FillActivity(symbol="QBRK", side="buy", qty=5, price=Decimal("59.00"), order_id="b"),
        ),
        recorded_stop=STOP,
        recorded_t1=T1,
        approval_id="apr-9",
        strategy="other",
    )
    p = out[0]
    assert p.qty == 20
    assert p.stop_price == STOP
    assert p.stop_order_id == "stop-1"
    assert p.t1_price == T1
    assert p.half_sold is False
    assert p.split_done is True
    assert p.strategy == "breakout.brk"
    assert p.approval_id == "apr-1"


def test_partial_sell_preserves_book_fields_and_closes_exactly_at_zero() -> None:
    existing = PositionRecord(
        ticker="QBRK",
        qty=10,
        avg_price=AVG,
        stop_price=STOP,
        stop_order_id="stop-1",
        t1_price=T1,
        half_sold=False,
        split_done=True,
        strategy="breakout.brk",
        approval_id="apr-1",
    )
    mid = apply_broker_fills(
        positions=(existing,),
        fills=(
            FillActivity(
                symbol="QBRK", side="sell", qty=9, price=Decimal("60"), order_id="s1", is_t1=False
            ),
        ),
        recorded_stop=STOP,
        recorded_t1=T1,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    assert mid[0].qty == 1
    assert mid[0].avg_price == AVG
    assert mid[0].stop_price == STOP
    assert mid[0].stop_order_id == "stop-1"
    assert mid[0].t1_price == T1
    assert mid[0].half_sold is False
    assert mid[0].split_done is True
    assert mid[0].strategy == "breakout.brk"
    assert mid[0].approval_id == "apr-1"
    # Closing the last share: new_qty <= 0 must remove (not <= 1 leaving orphans).
    closed = apply_broker_fills(
        positions=mid,
        fills=(
            FillActivity(
                symbol="QBRK", side="sell", qty=1, price=Decimal("60"), order_id="s2"
            ),
        ),
        recorded_stop=STOP,
        recorded_t1=T1,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    assert closed == ()


def test_sell_then_buy_across_fills_uses_continue_not_break() -> None:
    """A sell that closes, then a buy for another ticker — both must run."""
    held = PositionRecord(
        ticker="QBRK",
        qty=5,
        avg_price=AVG,
        stop_price=STOP,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    out = apply_broker_fills(
        positions=(held,),
        fills=(
            FillActivity(symbol="QBRK", side="sell", qty=5, price=AVG, order_id="c"),
            FillActivity(symbol="QNEG", side="buy", qty=3, price=Decimal("40"), order_id="n"),
        ),
        recorded_stop=Decimal("38"),
        recorded_t1=Decimal("45"),
        approval_id="apr-2",
        strategy="catalyst.ep2",
    )
    assert len(out) == 1
    assert out[0].ticker == "QNEG"
    assert out[0].qty == 3
    assert out[0].t1_price == Decimal("45")
    assert out[0].approval_id == "apr-2"
    assert out[0].strategy == "catalyst.ep2"


def test_open_stop_qty_skips_foreign_then_counts_target() -> None:
    """continue (not break) after a non-matching symbol; .lower() for status."""
    pos = PositionRecord(
        ticker="QBRK",
        qty=10,
        avg_price=AVG,
        stop_price=STOP,
        stop_order_id="stop",
        t1_price=T1,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    matched = (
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
            qty=50,
            order_type="stop",
            status="Canceled",  # mixed case — requires .lower()
            plan_ref="apr-1",
        ),
        OpenOrder(
            order_id="stop",
            symbol="QBRK",
            side="sell",
            qty=10,
            order_type="stop",
            status="open",
            stop_price=STOP,
            plan_ref="apr-1",
        ),
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 10, AVG),),
        orders=matched,
    )
    assert outcome.mismatch_open is False
    assert outcome.event_types == ("RECONCILE_OK",)
    assert "RECONCILE_OK" in outcome.notices
    assert working_sell_qty(matched, "QBRK") == 10


def test_qty_exactly_2_flags_split_protection() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=2,
        avg_price=AVG,
        stop_price=STOP,
        stop_order_id="stop",
        t1_price=T1,
        half_sold=False,
        split_done=False,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    orders = (
        OpenOrder(
            order_id="stop",
            symbol="QBRK",
            side="sell",
            qty=2,
            order_type="stop",
            status="open",
            stop_price=STOP,
            plan_ref="apr-1",
        ),
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 2, AVG),),
        orders=orders,
    )
    assert outcome.split_protection_tickers == ("QBRK",)


def test_qty_1_missing_stop_still_repairs() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=1,
        avg_price=AVG,
        stop_price=STOP,
        stop_order_id=None,
        t1_price=T1,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 1, AVG),),
        orders=(),
    )
    assert len(outcome.repairs) == 1
    assert outcome.repairs[0].qty == 1
    assert outcome.repairs[0].stop_price == STOP
    assert outcome.mismatch_open is False
    assert outcome.event_types == ("UNPROTECTED",)
    assert any("UNPROTECTED QBRK" in n for n in outcome.notices)


def test_mismatch_notice_separator_and_event_type_exact() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=10,
        avg_price=AVG,
        stop_price=STOP,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 10, AVG),),
        orders=(
            OpenOrder(
                order_id="stop",
                symbol="QBRK",
                side="sell",
                qty=3,
                order_type="stop",
                status="open",
                stop_price=STOP,
                plan_ref="apr-1",
            ),
            OpenOrder(
                order_id="orphan",
                symbol="QNEG",
                side="sell",
                qty=1,
                order_type="stop",
                status="open",
                plan_ref=None,
            ),
        ),
    )
    assert outcome.mismatch_open is True
    assert outcome.event_types == ("RECONCILE_MISMATCH",)
    assert len(outcome.notices) == 1
    notice = outcome.notices[0]
    assert notice.startswith(MISMATCH_NOTICE_PREFIX)
    assert "; " in notice
    assert "XX; XX" not in notice
    assert outcome.positions == (pos,)


def test_orphan_scan_continues_after_terminal_order() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=10,
        avg_price=AVG,
        stop_price=STOP,
        stop_order_id="stop",
        t1_price=T1,
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 10, AVG),),
        orders=(
            OpenOrder(
                order_id="dead",
                symbol="QBRK",
                side="sell",
                qty=10,
                order_type="stop",
                status="filled",
                plan_ref=None,  # would be orphan if not terminal
            ),
            OpenOrder(
                order_id="live-orphan",
                symbol="QNEG",
                side="sell",
                qty=1,
                order_type="stop",
                status="open",
                plan_ref=None,
            ),
            OpenOrder(
                order_id="stop",
                symbol="QBRK",
                side="sell",
                qty=10,
                order_type="stop",
                status="open",
                stop_price=STOP,
                plan_ref="apr-1",
            ),
        ),
    )
    assert outcome.mismatch_open is True
    assert any("live-orphan" in d or "QNEG" in d for d in outcome.mismatches)


