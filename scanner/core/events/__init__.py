"""Append-only event log (SPEC §15)."""

from scanner.core.events.guard import EventWriteError, run_with_event
from scanner.core.events.log import timeline_for_ticker
from scanner.core.events.redact import REDACTED, redact_event, redact_value
from scanner.core.events.schema import (
    SCHEMA_VERSION,
    Actor,
    Event,
    EventType,
    event_from_dict,
    event_log_path,
    event_to_dict,
    to_jsonl_line,
)
from scanner.core.events.store import append_line, read_lines

__all__ = [
    "REDACTED",
    "SCHEMA_VERSION",
    "Actor",
    "Event",
    "EventType",
    "EventWriteError",
    "append_line",
    "event_from_dict",
    "event_log_path",
    "event_to_dict",
    "read_lines",
    "redact_event",
    "redact_value",
    "run_with_event",
    "timeline_for_ticker",
    "to_jsonl_line",
]
