"""Reconcile job entrypoint (SPEC §14). Broker = source of truth.

Orchestration only: adapters + core. Protective stop auto-repair is the only
broker write this job may initiate without a new trader tap.
"""

from __future__ import annotations

import hashlib
import os
import random
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import requests

from scanner.adapters.alpaca_paper import AlpacaPaper
from scanner.adapters.http import RetryPolicy
from scanner.core.events.guard import run_with_event
from scanner.core.events.redact import redact_event
from scanner.core.events.schema import Actor, Event, EventType, event_log_path, to_jsonl_line
from scanner.core.positions import (
    BrokerPosition,
    FillActivity,
    OpenOrder,
    PositionRecord,
    ReconcileOutcome,
    RepairStop,
    reconcile,
)


def _decimal(value: Any) -> Decimal:
    return Decimal(str(value))


def orders_from_broker(raw: Sequence[Mapping[str, Any]]) -> tuple[OpenOrder, ...]:
    out: list[OpenOrder] = []
    for row in raw:
        client = str(row.get("client_order_id") or "")
        plan = None
        if client.startswith("ms-"):
            plan = client
        elif row.get("plan_ref") is not None:
            plan = str(row["plan_ref"])
        stop = row.get("stop_price")
        limit = row.get("limit_price")
        out.append(
            OpenOrder(
                order_id=str(row.get("id") or row.get("order_id") or ""),
                symbol=str(row.get("symbol") or ""),
                side=str(row.get("side") or "").lower(),
                qty=int(Decimal(str(row.get("qty") or "0"))),
                filled_qty=int(Decimal(str(row.get("filled_qty") or "0"))),
                order_type=str(row.get("type") or row.get("order_type") or "").lower(),
                status=str(row.get("status") or "open").lower(),
                stop_price=_decimal(stop) if stop is not None else None,
                limit_price=_decimal(limit) if limit is not None else None,
                client_order_id=client,
                plan_ref=plan,
            )
        )
    return tuple(out)


def positions_from_broker(raw: Sequence[Mapping[str, Any]]) -> tuple[BrokerPosition, ...]:
    return tuple(
        BrokerPosition(
            symbol=str(row.get("symbol") or ""),
            qty=int(Decimal(str(row.get("qty") or "0"))),
            avg_entry_price=_decimal(row.get("avg_entry_price") or "0"),
        )
        for row in raw
    )


def fills_from_broker(raw: Sequence[Mapping[str, Any]]) -> tuple[FillActivity, ...]:
    out: list[FillActivity] = []
    for row in raw:
        out.append(
            FillActivity(
                symbol=str(row.get("symbol") or ""),
                side=str(row.get("side") or "").lower(),
                qty=int(Decimal(str(row.get("qty") or "0"))),
                price=_decimal(row.get("price") or row.get("transaction_price") or "0"),
                order_id=str(row.get("order_id") or row.get("id") or ""),
                activity_type=str(row.get("activity_type") or "FILL"),
                is_t1=bool(row.get("is_t1", False)),
            )
        )
    return tuple(out)


def apply_repairs(
    broker: AlpacaPaper,
    repairs: Sequence[RepairStop],
    *,
    session_key: str,
) -> list[str]:
    notices: list[str] = []
    for repair in repairs:
        digest = hashlib.sha256(
            f"{repair.ticker}|repair_stop|{session_key}|{repair.stop_price}".encode()
        ).hexdigest()[:24]
        client_order_id = f"ms-{digest}"
        result = broker.place_stop_market(
            symbol=repair.ticker,
            qty=repair.qty,
            stop_price=repair.stop_price,
            client_order_id=client_order_id,
        )
        notices.append(f"🚨 PROTECTION RESTORED {repair.ticker}" if result.order_id else "")
    return [n for n in notices if n]


def run_reconcile(
    *,
    state_positions: Sequence[PositionRecord],
    broker_positions: Sequence[BrokerPosition],
    orders: Sequence[OpenOrder],
    fills: Sequence[FillActivity] = (),
    secrets: Sequence[str] = (),
    append_event_line: Any | None = None,
    now: datetime | None = None,
) -> ReconcileOutcome:
    """Pure-ish orchestration used by tests and the workflow wrapper."""
    outcome = reconcile(
        state_positions=state_positions,
        broker_positions=broker_positions,
        orders=orders,
        recent_fills=fills,
    )
    ts = now or datetime.now(tz=UTC)
    event_type = (
        EventType.RECONCILE_MISMATCH if outcome.mismatch_open else EventType.RECONCILE_OK
    )
    if outcome.repairs and not outcome.mismatch_open:
        event_type = EventType.PROTECTION_RESTORED

    event = redact_event(
        Event(
            event_id=f"reconcile-{ts.strftime('%Y%m%d%H%M%S')}",
            ts=ts,
            actor=Actor.SYSTEM,
            type=event_type,
            inputs={"position_count": len(state_positions)},
            computed={
                "mismatches": list(outcome.mismatches),
                "repairs": [r.ticker for r in outcome.repairs],
            },
        ),
        secrets,
    )

    def _write(e: Event) -> None:
        if append_event_line is None:
            return
        append_event_line(event_log_path(e.ts), to_jsonl_line(e))

    def _action() -> ReconcileOutcome:
        return outcome

    return run_with_event(write=_write, event=event, action=_action)


def main() -> int:
    """GitHub Actions entry: load keys from env, pull broker, reconcile."""
    key = os.environ.get("ALPACA_API_KEY_ID", "")
    secret = os.environ.get("ALPACA_API_SECRET_KEY", "")
    if not key or not secret:
        print("reconcile: missing Alpaca paper keys")
        return 1
    session = requests.Session()
    policy = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=8.0)
    broker = AlpacaPaper(
        session,
        key,
        secret,
        policy=policy,
        sleep=lambda _s: None,
        rng=random.Random(0),  # noqa: S311 - jitter seed for retries only

        timeout=30.0,
    )
    raw_positions = broker.list_positions()
    raw_orders = broker.list_orders(status="all")
    raw_fills = broker.list_fills()
    # State positions are empty until T10 persists them; broker-only check still runs.
    outcome = run_reconcile(
        state_positions=(),
        broker_positions=positions_from_broker(raw_positions),
        orders=orders_from_broker(raw_orders),
        fills=fills_from_broker(raw_fills),
        secrets=(key, secret),
    )
    for notice in outcome.notices:
        print(notice)
    if outcome.repairs:
        apply_repairs(
            broker,
            outcome.repairs,
            session_key=datetime.now(tz=UTC).strftime("%Y%m%d"),
        )
    return 1 if outcome.mismatch_open else 0


if __name__ == "__main__":
    raise SystemExit(main())
