"""SPEC §14 reconciliation checks and the single auto-repair (missing stop).

Done-when:
- missing stop is re-placed at the recorded price (only auto-repair)
- entries are blocked while a mismatch is open
- working sell qty / position qty mismatch surfaces as RECONCILE MISMATCH
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from scanner.core.positions import (
    MISMATCH_NOTICE_PREFIX,
    BrokerPosition,
    OpenOrder,
    PositionRecord,
    RepairStop,
    entries_blocked,
    reconcile,
    working_sell_qty,
)


def _pos(
    ticker: str = "QBRK",
    qty: int = 100,
    stop: str = "55.52",
    stop_order_id: str | None = "stop-1",
    **kw: object,
) -> PositionRecord:
    return PositionRecord(
        ticker=ticker,
        qty=qty,
        avg_price=Decimal("58.20"),
        stop_price=Decimal(stop),
        stop_order_id=stop_order_id,
        t1_price=Decimal("62.00"),
        approval_id="apr-1",
        strategy="breakout.brk",
        **kw,  # type: ignore[arg-type]
    )


def _stop(symbol: str = "QBRK", qty: int = 100, order_id: str = "stop-1") -> OpenOrder:
    return OpenOrder(
        order_id=order_id,
        symbol=symbol,
        side="sell",
        qty=qty,
        order_type="stop",
        status="open",
        stop_price=Decimal("55.52"),
        plan_ref="apr-1",
    )


def test_working_sell_qty_sums_open_sells_only() -> None:
    orders = (
        _stop(qty=60),
        OpenOrder(
            order_id="oco",
            symbol="QBRK",
            side="sell",
            qty=40,
            order_type="limit",
            status="open",
            limit_price=Decimal("62.00"),
            plan_ref="apr-1",
            order_class="oco",
        ),
        OpenOrder(
            order_id="oco-lim",
            symbol="QBRK",
            side="sell",
            qty=40,
            order_type="limit",
            status="open",
            limit_price=Decimal("62.00"),
            plan_ref="apr-1",
            parent_order_id="oco",
        ),
        OpenOrder(
            order_id="oco-stop",
            symbol="QBRK",
            side="sell",
            qty=40,
            order_type="stop",
            status="open",
            stop_price=Decimal("55.52"),
            plan_ref="apr-1",
            parent_order_id="oco",
        ),
        OpenOrder(
            order_id="buy-1",
            symbol="QBRK",
            side="buy",
            qty=10,
            order_type="stop_limit",
            status="open",
            plan_ref="apr-1",
        ),
        OpenOrder(
            order_id="dead",
            symbol="QBRK",
            side="sell",
            qty=50,
            order_type="stop",
            status="canceled",
            plan_ref="apr-1",
        ),
        _stop(symbol="OTHER", qty=99, order_id="other"),
    )
    assert working_sell_qty(orders, "QBRK") == 100


def test_matched_books_yield_reconcile_ok_and_no_repairs() -> None:
    pos = _pos()
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(_stop(),),
    )
    assert outcome.mismatches == ()
    assert outcome.repairs == ()
    assert outcome.mismatch_open is False
    assert outcome.event_types == ("RECONCILE_OK",)
    assert outcome.notices == ("RECONCILE_OK",)
    assert not any(MISMATCH_NOTICE_PREFIX in n for n in outcome.notices)


def test_missing_stop_is_the_only_auto_repair_at_recorded_price() -> None:
    pos = _pos(stop_order_id=None)
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(),  # no protective stop working
    )
    assert outcome.repairs == (RepairStop(ticker="QBRK", qty=100, stop_price=Decimal("55.52")),)
    # No other repair kinds exist.
    assert all(isinstance(r, RepairStop) for r in outcome.repairs)


def test_qty_mismatch_that_is_not_missing_stop_is_reconcile_mismatch() -> None:
    pos = _pos(qty=100)
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(_stop(qty=40),),  # stop exists but under-protects and is not "missing"
    )
    assert outcome.repairs == ()
    assert outcome.mismatch_open is True
    assert outcome.mismatches
    assert any(MISMATCH_NOTICE_PREFIX in n for n in outcome.notices)


def test_state_position_missing_at_broker_is_mismatch() -> None:
    outcome = reconcile(
        state_positions=(_pos(),),
        broker_positions=(),
        orders=(_stop(),),
    )
    assert outcome.mismatch_open is True
    assert outcome.repairs == ()
    assert any("QBRK" in d for d in outcome.mismatches)


def test_broker_order_without_plan_ref_is_mismatch() -> None:
    orphan = OpenOrder(
        order_id="orphan",
        symbol="QBRK",
        side="sell",
        qty=100,
        order_type="stop",
        status="open",
        stop_price=Decimal("55.52"),
        plan_ref=None,
    )
    outcome = reconcile(
        state_positions=(_pos(),),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(orphan,),
    )
    assert outcome.mismatch_open is True
    assert outcome.repairs == ()


def test_entries_blocked_while_mismatch_open() -> None:
    assert entries_blocked(True) is True
    assert entries_blocked(False) is False


def test_reconcile_mismatch_notice_format() -> None:
    outcome = reconcile(
        state_positions=(_pos(qty=100),),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(_stop(qty=1),),
    )
    assert outcome.mismatch_open
    assert any(n.startswith(MISMATCH_NOTICE_PREFIX) for n in outcome.notices)


def test_partial_protective_coverage_is_not_auto_repaired() -> None:
    """Only a fully missing stop is auto-repaired — not an under-sized stop."""
    outcome = reconcile(
        state_positions=(_pos(qty=100),),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(_stop(qty=50),),
    )
    assert outcome.repairs == ()
    assert outcome.mismatch_open is True


def test_resolve_clears_mismatch_flag_when_books_match() -> None:
    from scanner.core.positions import clear_mismatch_if_clean

    matched = reconcile(
        state_positions=(_pos(),),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(_stop(),),
        mismatch_open=True,
    )
    assert clear_mismatch_if_clean(matched) is False


@pytest.mark.parametrize(
    ("status",),
    [("canceled",), ("cancelled",), ("expired",), ("filled",)],
)
def test_terminal_sells_do_not_count_toward_working_qty(status: str) -> None:
    orders = (
        OpenOrder(
            order_id="x",
            symbol="QBRK",
            side="sell",
            qty=100,
            order_type="stop",
            status=status,
            plan_ref="apr-1",
        ),
    )
    assert working_sell_qty(orders, "QBRK") == 0
