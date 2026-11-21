"""Secret redaction for the append-only event log (SPEC §15, §2.3)."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from scanner.core.events.schema import Event

REDACTED = "***"


def redact_value(value: Any, secrets: Collection[str]) -> Any:
    secret_set = {s for s in secrets if s}
    if isinstance(value, str):
        return REDACTED if value in secret_set else value
    if isinstance(value, Mapping):
        return {str(k): redact_value(v, secret_set) for k, v in value.items()}
    if isinstance(value, list | tuple):
        seq = [redact_value(v, secret_set) for v in value]
        return seq if isinstance(value, list) else tuple(seq)
    return value


def redact_event(event: Event, secrets: Collection[str]) -> Event:
    return Event(
        event_id=event.event_id,
        ts=event.ts,
        actor=event.actor,
        type=event.type,
        ticker=event.ticker,
        strategy=event.strategy,
        approval_id=event.approval_id,
        order_ids=event.order_ids,
        inputs=redact_value(dict(event.inputs), secrets),
        computed=redact_value(dict(event.computed), secrets),
        payload=redact_value(dict(event.payload), secrets),
        response=redact_value(dict(event.response), secrets),
        schema_version=event.schema_version,
    )
