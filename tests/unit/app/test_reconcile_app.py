"""App reconcile helpers (SPEC §14 orchestration)."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from scanner.app.reconcile import (
    fills_from_broker,
    orders_from_broker,
    positions_from_broker,
    run_reconcile,
)
from scanner.core.events.guard import EventWriteError
from scanner.core.positions import PositionRecord


def test_orders_from_broker_maps_ms_client_id_to_plan_ref() -> None:
    orders = orders_from_broker(
        [
            {
                "id": "1",
                "symbol": "QBRK",
                "side": "sell",
                "qty": "10",
                "type": "stop",
                "status": "open",
                "stop_price": "55.52",
                "client_order_id": "ms-abc",
            }
        ]
    )
    assert orders[0].plan_ref == "ms-abc"
    assert orders[0].stop_price == Decimal("55.52")


def test_positions_and_fills_from_broker() -> None:
    pos = positions_from_broker(
        [{"symbol": "QBRK", "qty": "5", "avg_entry_price": "58.20"}]
    )
    assert pos[0].qty == 5
    fills = fills_from_broker(
        [{"symbol": "QBRK", "side": "buy", "qty": "5", "price": "58.20", "order_id": "e"}]
    )
    assert fills[0].price == Decimal("58.20")


def test_run_reconcile_writes_event_then_returns_outcome() -> None:
    lines: list[tuple[str, str]] = []

    def append(path: str, line: str) -> None:
        lines.append((path, line))

    outcome = run_reconcile(
        state_positions=(),
        broker_positions=(),
        orders=(),
        secrets=("sekrit-token",),
        append_event_line=append,
        now=datetime(2026, 9, 25, 22, 0, tzinfo=UTC),
    )
    assert outcome.mismatch_open is False
    assert lines
    assert "sekrit-token" not in lines[0][1]
    assert "RECONCILE_OK" in lines[0][1] or "reconcile" in lines[0][1]


def test_run_reconcile_aborts_when_event_write_fails() -> None:
    def append(_path: str, _line: str) -> None:
        raise OSError("disk full")

    with pytest.raises(EventWriteError):
        run_reconcile(
            state_positions=(
                PositionRecord(
                    ticker="QBRK",
                    qty=1,
                    avg_price=Decimal("58"),
                    stop_price=Decimal("55"),
                ),
            ),
            broker_positions=(),
            orders=(),
            append_event_line=append,
            now=datetime(2026, 9, 25, 22, 0, tzinfo=UTC),
        )
