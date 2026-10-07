"""Ports (SPEC §2.2): Protocols that core and app depend on; adapters implement them.

T0 provides the skeletons. Each port gains its methods in the task that first needs them:
MarketData/Earnings/Breadth (T1), Classifier (T5), Broker (T8), StateStore (T9),
Messenger (T10).
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from scanner.ports.clock import Clock

__all__ = [
    "Breadth",
    "Broker",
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


@runtime_checkable
class Earnings(Protocol):
    """Earnings calendar and quarterly growth (Finnhub)."""


@runtime_checkable
class Breadth(Protocol):
    """Uptrend-ratio CSV cross-check (display only, SPEC §5)."""


@runtime_checkable
class Broker(Protocol):
    """Alpaca paper trading (SPEC §12)."""


@runtime_checkable
class Messenger(Protocol):
    """Telegram messages and notifications (SPEC §16)."""


@runtime_checkable
class StateStore(Protocol):
    """The `state` branch: cache, approvals, positions, event log, reports."""


@runtime_checkable
class Classifier(Protocol):
    """Catalyst text classification (Claude, strict JSON, SPEC §7.2)."""
