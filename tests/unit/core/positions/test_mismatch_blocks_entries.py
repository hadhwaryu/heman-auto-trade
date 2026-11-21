"""SPEC §14 / §12.7: entries are blocked while a reconcile mismatch is open."""

from __future__ import annotations

from decimal import Decimal

from scanner.core.execution import revalidate
from scanner.core.positions import (
    BrokerPosition,
    OpenOrder,
    PositionRecord,
    entries_blocked,
    reconcile,
)
from tests.fakes.t7 import revalidate_kwargs


def test_entries_blocked_matches_reconcile_mismatch_flag() -> None:
    assert entries_blocked(True) is True
    result = revalidate(**revalidate_kwargs(reconcile_mismatch=True))
    assert result.ok is False
    assert result.reason == "RECONCILE MISMATCH"


def test_open_mismatch_from_reconcile_sets_block() -> None:
    pos = PositionRecord(
        ticker="QBRK",
        qty=100,
        avg_price=Decimal("58.20"),
        stop_price=Decimal("55.52"),
        stop_order_id="stop-1",
        approval_id="apr-1",
        strategy="breakout.brk",
    )
    outcome = reconcile(
        state_positions=(pos,),
        broker_positions=(BrokerPosition("QBRK", 100, Decimal("58.20")),),
        orders=(
            OpenOrder(
                order_id="stop-1",
                symbol="QBRK",
                side="sell",
                qty=10,
                order_type="stop",
                status="open",
                stop_price=Decimal("55.52"),
                plan_ref="apr-1",
            ),
        ),
    )
    assert outcome.mismatch_open is True
    assert entries_blocked(outcome.mismatch_open) is True
    assert revalidate(**revalidate_kwargs(reconcile_mismatch=outcome.mismatch_open)).ok is False
