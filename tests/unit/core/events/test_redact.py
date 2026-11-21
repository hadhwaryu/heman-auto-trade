"""SPEC §15 / §2.3: secrets are redacted from events."""

from __future__ import annotations

from datetime import UTC, datetime

from scanner.core.events.redact import REDACTED, redact_event, redact_value
from scanner.core.events.schema import Actor, Event, EventType

TS = datetime(2026, 9, 25, 22, 0, tzinfo=UTC)


def test_redact_value_replaces_exact_secret_string() -> None:
    assert redact_value("token-abc", {"token-abc"}) == REDACTED
    assert redact_value("safe", {"token-abc"}) == "safe"


def test_redact_value_walks_nested_structures() -> None:
    secrets = {"sekrit"}
    payload = {"a": "sekrit", "b": ["x", "sekrit"], "c": {"d": "sekrit"}}
    out = redact_value(payload, secrets)
    assert out == {"a": REDACTED, "b": ["x", REDACTED], "c": {"d": REDACTED}}


def test_redact_event_scrubs_all_map_fields() -> None:
    e = Event(
        event_id="e1",
        ts=TS,
        actor=Actor.SYSTEM,
        type=EventType.SUBMIT,
        ticker="QBRK",
        inputs={"key": "ALPACA_SECRET_VALUE"},
        computed={"nested": {"k": "ALPACA_SECRET_VALUE"}},
        payload={"Authorization": "ALPACA_SECRET_VALUE"},
        response={"echo": "ALPACA_SECRET_VALUE"},
    )
    scrubbed = redact_event(e, {"ALPACA_SECRET_VALUE"})
    assert scrubbed.inputs["key"] == REDACTED
    assert scrubbed.computed["nested"]["k"] == REDACTED
    assert scrubbed.payload["Authorization"] == REDACTED
    assert scrubbed.response["echo"] == REDACTED
    assert scrubbed.event_id == "e1"
    assert scrubbed.ticker == "QBRK"
