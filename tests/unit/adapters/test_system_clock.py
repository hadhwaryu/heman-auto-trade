"""scanner/adapters/system_clock.py: the real Clock adapter (SPEC §2.2)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from scanner.adapters.system_clock import SystemClock
from scanner.ports.clock import Clock


def test_system_clock_satisfies_clock_port() -> None:
    assert isinstance(SystemClock(), Clock)


def test_system_clock_now_is_utc_and_current() -> None:
    # The one place a test reads the real clock: bracket the adapter's answer.
    before = datetime.now(UTC)
    now = SystemClock().now()
    after = datetime.now(UTC)
    assert now.tzinfo is not None
    assert now.utcoffset() == timedelta(0)
    assert before <= now <= after
