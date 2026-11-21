"""SPEC §15: secrets never appear in serialized events (property)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from hypothesis import given
from hypothesis import strategies as st

from scanner.core.events.redact import redact_event
from scanner.core.events.schema import Actor, Event, EventType, to_jsonl_line

_secret = st.text(min_size=8, max_size=24).filter(lambda s: s.strip() != "")
_safe = st.text(max_size=24).filter(lambda s: "\x00" not in s)


@given(_secret, _safe, _safe)
def test_secrets_never_appear_in_jsonl_after_redaction(
    secret: str, label: str, other: str
) -> None:
    # Avoid accidental overlap where the "safe" text contains the secret.
    if secret in other or secret in label:
        other = "ok"
        label = "field"
    e = Event(
        event_id="e",
        ts=datetime(2026, 9, 25, 22, 0, tzinfo=UTC),
        actor=Actor.BROKER,
        type=EventType.ACCEPTED,
        ticker="QBRK",
        inputs={label: secret, "other": other},
        computed={"x": [secret, other]},
        payload={"token": secret},
        response={"body": {"auth": secret, "n": 1}},
    )
    line = to_jsonl_line(redact_event(e, {secret}))
    assert secret not in line
    parsed = json.loads(line)
    assert secret not in json.dumps(parsed)
