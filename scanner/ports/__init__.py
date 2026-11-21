"""Ports (SPEC §2.2): Protocols that core and app depend on; adapters implement them.

Each port gains its methods in the task that first needs them: MarketData, Earnings,
Breadth, Calendar (T1); Classifier (T5); Broker (T8); StateStore (T9); Messenger (T10).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Protocol, runtime_checkable

import pandas as pd

from scanner.ports.calendar import Calendar
from scanner.ports.clock import Clock
from scanner.ports.types import (
    Disclosure8K,
    EarningsEvent,
    FloatInfo,
    Growth,
    NewsItem,
    Snapshot,
    Split,
    Text8K,
    TickerChange,
    TickerInfo,
)

__all__ = [
    "Breadth",
    "Broker",
    "Calendar",
    "Classifier",
    "Clock",
    "Earnings",
    "MarketData",
    "Messenger",
    "StateStore",
]


@runtime_checkable
class MarketData(Protocol):
    """Daily bars, reference data, splits, renames, news and 8-K filings (Massive)."""

    def grouped_daily(self, day: date) -> pd.DataFrame: ...

    def list_tickers(self) -> list[TickerInfo]: ...

    def ticker_overview(self, ticker: str) -> TickerInfo | None: ...

    def splits(self, since: date) -> list[Split]: ...

    def ticker_changes(self, ticker: str) -> list[TickerChange]: ...

    def news(self, ticker: str, since: datetime) -> list[NewsItem]: ...

    def filings_8k_text(self, ticker: str, since: date) -> list[Text8K]: ...

    def disclosures_8k(self, ticker: str, since: date) -> list[Disclosure8K]: ...

    def float_info(self, ticker: str) -> FloatInfo | None: ...

    def snapshot(self, ticker: str) -> Snapshot | None: ...


@runtime_checkable
class Earnings(Protocol):
    """Earnings calendar and quarterly growth (Finnhub)."""

    def earnings_calendar(self, start: date, end: date) -> list[EarningsEvent]: ...

    def growth(self, ticker: str) -> Growth: ...


@runtime_checkable
class Breadth(Protocol):
    """Uptrend-ratio CSV cross-check (display only, SPEC §5)."""

    def uptrend_ratio(self, as_of: date) -> Decimal | None:
        """Latest uptrend ratio (percent) on or before as_of; None when unavailable."""
        ...


@runtime_checkable
class Broker(Protocol):
    """Alpaca paper trading (SPEC §12)."""


@runtime_checkable
class Messenger(Protocol):
    """Telegram messages and notifications (SPEC §16)."""


@runtime_checkable
class StateStore(Protocol):
    """The `state` branch: cache, approvals, positions, event log, reports."""

    def append_event(self, path: str, line: str) -> None:
        """Append one JSONL line to the event log path. Never edit prior lines."""
        ...

    def read_event_lines(self, path: str) -> list[str]:
        """Return JSONL lines in append order for ``path``."""
        ...

    def get_mismatch_open(self) -> bool:
        """True while a §14 reconcile mismatch blocks new entries."""
        ...

    def set_mismatch_open(self, open_: bool) -> None: ...

    def report_exists(self, day: date) -> bool:
        """True when ``reports/YYYY-MM-DD.json`` exists on the state branch."""
        ...


@runtime_checkable
class Classifier(Protocol):
    """Catalyst text classification (Claude, strict JSON, SPEC §7.2)."""
