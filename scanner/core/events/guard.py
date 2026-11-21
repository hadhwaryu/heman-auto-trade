"""Write-before-action gate (SPEC §15)."""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

from scanner.core.events.schema import Event

T = TypeVar("T")


class EventWriteError(Exception):
    """Raised when an event could not be appended; the action must not run."""


def run_with_event(
    *,
    write: Callable[[Event], bool | None],
    event: Event,
    action: Callable[[], T],
) -> T:
    """Append ``event`` first. On write failure, abort without calling ``action``."""
    try:
        result = write(event)
    except EventWriteError:
        raise
    except Exception as exc:
        raise EventWriteError(str(exc)) from exc

    if result is False:
        raise EventWriteError("event write returned False")
    return action()
