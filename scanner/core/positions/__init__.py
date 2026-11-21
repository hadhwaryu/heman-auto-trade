"""Position book + broker reconciliation (SPEC §14, §11.4 inv. 8, §12.3 b/c).

Pure: no network, clock, filesystem or adapters.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

MISMATCH_NOTICE_PREFIX = "🚨 RECONCILE MISMATCH: "

_TERMINAL = frozenset({"canceled", "cancelled", "expired", "filled", "rejected"})


@dataclass(frozen=True)
class OpenOrder:
    order_id: str
    symbol: str
    side: str
    qty: int
    order_type: str
    status: str = "open"
    filled_qty: int = 0
    stop_price: Decimal | None = None
    limit_price: Decimal | None = None
    client_order_id: str = ""
    plan_ref: str | None = None
    order_class: str = ""
    # Child legs of an OCO/OTO are linked; only the parent counts toward inv. 8.
    parent_order_id: str | None = None


@dataclass(frozen=True)
class BrokerPosition:
    symbol: str
    qty: int
    avg_entry_price: Decimal


@dataclass(frozen=True)
class PositionRecord:
    ticker: str
    qty: int
    avg_price: Decimal
    stop_price: Decimal
    stop_order_id: str | None = None
    t1_price: Decimal | None = None
    half_sold: bool = False
    split_done: bool = False
    strategy: str = ""
    approval_id: str = ""


@dataclass(frozen=True)
class FillActivity:
    symbol: str
    side: str
    qty: int
    price: Decimal
    order_id: str
    activity_type: str = "FILL"
    is_t1: bool = False


@dataclass(frozen=True)
class RepairStop:
    ticker: str
    qty: int
    stop_price: Decimal


@dataclass(frozen=True)
class ReconcileOutcome:
    positions: tuple[PositionRecord, ...]
    mismatches: tuple[str, ...]
    repairs: tuple[RepairStop, ...]
    mismatch_open: bool
    notices: tuple[str, ...]
    event_types: tuple[str, ...]
    split_protection_tickers: tuple[str, ...]
    t1_hit_tickers: tuple[str, ...]


def working_sell_qty(orders: Sequence[OpenOrder], symbol: str) -> int:
    """Sum open sell quantity for ``symbol`` (SPEC §11.4 inv. 8).

    An OCO/OTO is one working quantity: child legs (``parent_order_id`` set) are
    skipped so limit+stop legs are not double-counted.
    """
    total = 0
    for order in orders:
        if order.symbol != symbol:
            continue
        if order.side.lower() != "sell":
            continue
        if order.status.lower() in _TERMINAL:
            continue
        if order.parent_order_id is not None:
            continue
        total += int(order.qty)
    return total


def entries_blocked(mismatch_open: bool) -> bool:
    return bool(mismatch_open)


def clear_mismatch_if_clean(outcome: ReconcileOutcome) -> bool:
    """Return the mismatch_open flag after a clean reconcile (False when clean)."""
    return bool(outcome.mismatches or outcome.repairs)


def _avg(old_qty: int, old_avg: Decimal, add_qty: int, add_price: Decimal) -> Decimal:
    total = old_qty + add_qty
    return (old_avg * old_qty + add_price * add_qty) / Decimal(total)


def apply_broker_fills(
    *,
    positions: Sequence[PositionRecord],
    fills: Sequence[FillActivity],
    recorded_stop: Decimal,
    recorded_t1: Decimal,
    approval_id: str,
    strategy: str,
) -> tuple[PositionRecord, ...]:
    by_ticker: dict[str, PositionRecord] = {p.ticker: p for p in positions}
    for fill in fills:
        sym = fill.symbol
        existing = by_ticker.get(sym)
        if fill.side.lower() == "buy":
            if existing is None:
                by_ticker[sym] = PositionRecord(
                    ticker=sym,
                    qty=fill.qty,
                    avg_price=fill.price,
                    stop_price=recorded_stop,
                    t1_price=recorded_t1,
                    approval_id=approval_id,
                    strategy=strategy,
                )
            else:
                by_ticker[sym] = PositionRecord(
                    ticker=sym,
                    qty=existing.qty + fill.qty,
                    avg_price=_avg(existing.qty, existing.avg_price, fill.qty, fill.price),
                    stop_price=existing.stop_price,
                    stop_order_id=existing.stop_order_id,
                    t1_price=existing.t1_price or recorded_t1,
                    half_sold=existing.half_sold,
                    split_done=existing.split_done,
                    strategy=existing.strategy or strategy,
                    approval_id=existing.approval_id or approval_id,
                )
            continue
        # sell
        if existing is None:
            continue
        new_qty = existing.qty - fill.qty
        if new_qty <= 0:
            del by_ticker[sym]
            continue
        by_ticker[sym] = PositionRecord(
            ticker=sym,
            qty=new_qty,
            avg_price=existing.avg_price,
            stop_price=existing.stop_price,
            stop_order_id=existing.stop_order_id,
            t1_price=existing.t1_price,
            half_sold=True if fill.is_t1 else existing.half_sold,
            split_done=existing.split_done,
            strategy=existing.strategy,
            approval_id=existing.approval_id,
        )
    return tuple(by_ticker.values())


def _open_stop_qty(orders: Sequence[OpenOrder], symbol: str) -> int:
    total = 0
    for order in orders:
        if order.symbol != symbol:
            continue
        if order.side.lower() != "sell":
            continue
        if order.status.lower() in _TERMINAL:
            continue
        if order.order_type.lower() != "stop":
            continue
        total += int(order.qty)
    return total


def _has_any_open_stop(orders: Sequence[OpenOrder], symbol: str) -> bool:
    return _open_stop_qty(orders, symbol) > 0


def reconcile(
    *,
    state_positions: Sequence[PositionRecord],
    broker_positions: Sequence[BrokerPosition],
    orders: Sequence[OpenOrder],
    recent_fills: Sequence[FillActivity] = (),
    mismatch_open: bool = False,
    **_ignored: Any,
) -> ReconcileOutcome:
    del mismatch_open  # caller may pass prior flag; outcome recomputes
    broker_by = {p.symbol: p for p in broker_positions}
    mismatches: list[str] = []
    repairs: list[RepairStop] = []
    notices: list[str] = []
    split_tickers: list[str] = []
    t1_tickers: list[str] = []

    for fill in recent_fills:
        if fill.is_t1 and fill.symbol not in t1_tickers:
            t1_tickers.append(fill.symbol)

    for order in orders:
        if order.status.lower() in _TERMINAL:
            continue
        if order.plan_ref is None:
            mismatches.append(f"orphan order {order.order_id} for {order.symbol}")

    for pos in state_positions:
        broker = broker_by.get(pos.ticker)
        if broker is None:
            mismatches.append(f"state position {pos.ticker} missing at broker")
            continue
        if broker.qty != pos.qty:
            mismatches.append(
                f"{pos.ticker} qty state={pos.qty} broker={broker.qty}"
            )

        sell = working_sell_qty(orders, pos.ticker)
        stop_qty = _open_stop_qty(orders, pos.ticker)
        missing_stop = not _has_any_open_stop(orders, pos.ticker) and pos.qty > 0

        if missing_stop:
            repairs.append(
                RepairStop(ticker=pos.ticker, qty=pos.qty, stop_price=pos.stop_price)
            )
        elif sell != pos.qty:
            mismatches.append(
                f"{pos.ticker} working sell qty {sell} != position qty {pos.qty}"
            )

        if (
            pos.qty >= 2
            and not pos.split_done
            and not pos.half_sold
            and pos.t1_price is not None
            and stop_qty == pos.qty
            and sell == pos.qty
        ):
            split_tickers.append(pos.ticker)

    # Broker positions with no state row
    state_tickers = {p.ticker for p in state_positions}
    for broker in broker_positions:
        if broker.symbol not in state_tickers:
            mismatches.append(f"broker position {broker.symbol} missing in state")

    open_mismatch = bool(mismatches)
    if open_mismatch:
        details = "; ".join(mismatches)
        notices.append(f"{MISMATCH_NOTICE_PREFIX}{details}")
        event_types: tuple[str, ...] = ("RECONCILE_MISMATCH",)
    elif repairs:
        # Missing stop is auto-repaired; not a blocking mismatch once repair is queued.
        event_types = ("UNPROTECTED",)
        notices.append(
            "; ".join(f"⚠️ UNPROTECTED {r.ticker}" for r in repairs)
        )
        open_mismatch = False
    else:
        event_types = ("RECONCILE_OK",)
        notices.append("RECONCILE_OK")

    return ReconcileOutcome(
        positions=tuple(state_positions),
        mismatches=tuple(mismatches),
        repairs=tuple(repairs),
        mismatch_open=open_mismatch,
        notices=tuple(notices),
        event_types=event_types,
        split_protection_tickers=tuple(split_tickers),
        t1_hit_tickers=tuple(t1_tickers),
    )
