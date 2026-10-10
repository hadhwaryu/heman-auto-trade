"""Live smoke test against the real Massive and Finnhub APIs (T1).

Marked `live`; skipped unless MASSIVE_API_KEY / FINNHUB_API_KEY are set. Asserts shapes only.
"""

from __future__ import annotations

import os
import random
import time as _time
from datetime import timedelta

import pytest
import requests

from scanner.adapters.finnhub import FinnhubClient
from scanner.adapters.http import RetryPolicy
from scanner.adapters.market_calendar import XnysCalendar
from scanner.adapters.massive import MassiveClient
from scanner.adapters.system_clock import SystemClock

pytestmark = [pytest.mark.live, pytest.mark.enable_socket]

POLICY = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=10.0)
GROUPED_COLUMNS = ["date", "ticker", "open", "high", "low", "close", "volume", "vwap"]


def _key(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        pytest.skip(f"{name} not set")
    return value


def test_massive_grouped_daily_previous_session() -> None:
    key = _key("MASSIVE_API_KEY")
    client = MassiveClient(
        requests.Session(),
        key,
        policy=POLICY,
        sleep=_time.sleep,
        rng=random.Random(0),
        timeout=30,
        page_limit=1000,
    )
    today = SystemClock().now().date()
    day = XnysCalendar().previous_session(today)
    df = client.grouped_daily(day)
    assert list(df.columns) == GROUPED_COLUMNS
    assert len(df) > 1000
    assert (df["date"] == day).all()


def test_finnhub_earnings_calendar_next_week() -> None:
    key = _key("FINNHUB_API_KEY")
    client = FinnhubClient(
        requests.Session(),
        key,
        policy=POLICY,
        sleep=_time.sleep,
        rng=random.Random(0),
        timeout=30,
    )
    start = SystemClock().now().date()
    events = client.earnings_calendar(start, start + timedelta(days=7))
    assert isinstance(events, list)
    for ev in events[:20]:
        assert ev.symbol
        assert start <= ev.date <= start + timedelta(days=7)
