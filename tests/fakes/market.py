"""A hand-written fake MarketData (Massive) for app-level data-layer tests (T1).

Every method call is recorded in `calls` as (method_name, args) so tests can assert that
nothing was fetched (holidays) or that only missing days were fetched (resumable cache).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any

import pandas as pd

from scanner.ports.types import (
    Disclosure8K,
    FloatInfo,
    NewsItem,
    Snapshot,
    Split,
    Text8K,
    TickerChange,
    TickerInfo,
)

GROUPED_COLUMNS = ["date", "ticker", "open", "high", "low", "close", "volume", "vwap"]


def bar(day: date, ticker: str, close: float, volume: int = 1_000_000) -> dict[str, Any]:
    """One raw grouped-daily row: open/high/low derived from close, vwap = close."""
    return {
        "date": day,
        "ticker": ticker,
        "open": close,
        "high": close * 1.02,
        "low": close * 0.98,
        "close": close,
        "volume": volume,
        "vwap": close,
    }


def frame(rows: Sequence[Mapping[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(list(rows), columns=GROUPED_COLUMNS)
    return df.astype(
        {
            "open": "float64",
            "high": "float64",
            "low": "float64",
            "close": "float64",
            "volume": "int64",
            "vwap": "float64",
        }
    )


def info(ticker: str, cik: str | None, type_: str = "CS", exchange: str = "XNAS") -> TickerInfo:
    return TickerInfo(
        ticker=ticker,
        cik=cik,
        name=f"{ticker} Inc.",
        type=type_,
        exchange=exchange,
        market_cap=None,
        sic=None,
        active=True,
    )


class FakeMarket:
    """Scripted MarketData. `days` maps a session to its grouped-daily rows."""

    def __init__(
        self,
        days: Mapping[date, Sequence[Mapping[str, Any]]] | None = None,
        tickers: Sequence[TickerInfo] = (),
        splits: Sequence[Split] = (),
        changes: Mapping[str, Sequence[TickerChange]] | None = None,
        default_tickers: Sequence[str] = ("AAA", "BBB"),
    ) -> None:
        self.days = dict(days or {})
        self.tickers = list(tickers)
        self.split_list = list(splits)
        self.changes = dict(changes or {})
        self.default_tickers = tuple(default_tickers)
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    # ---------------------------------------------------------------- helpers
    def calls_to(self, name: str) -> list[tuple[Any, ...]]:
        return [args for (n, args) in self.calls if n == name]

    def grouped_days(self) -> list[date]:
        return [args[0] for args in self.calls_to("grouped_daily")]

    # ---------------------------------------------------------------- MarketData
    def grouped_daily(self, day: date) -> pd.DataFrame:
        self.calls.append(("grouped_daily", (day,)))
        if day in self.days:
            return frame(self.days[day])
        # Default: a deterministic bar for every default ticker.
        return frame([bar(day, t, 50.0 + i) for i, t in enumerate(self.default_tickers)])

    def list_tickers(self) -> list[TickerInfo]:
        self.calls.append(("list_tickers", ()))
        return list(self.tickers)

    def ticker_overview(self, ticker: str) -> TickerInfo | None:
        self.calls.append(("ticker_overview", (ticker,)))
        return next((t for t in self.tickers if t.ticker == ticker), None)

    def splits(self, since: date) -> list[Split]:
        self.calls.append(("splits", (since,)))
        # Returns every scripted split regardless of `since`: the caller must dedupe by id.
        return list(self.split_list)

    def ticker_changes(self, ticker: str) -> list[TickerChange]:
        self.calls.append(("ticker_changes", (ticker,)))
        return list(self.changes.get(ticker, ()))

    def news(self, ticker: str, since: datetime) -> list[NewsItem]:
        self.calls.append(("news", (ticker, since)))
        return []

    def filings_8k_text(self, ticker: str, since: date) -> list[Text8K]:
        self.calls.append(("filings_8k_text", (ticker, since)))
        return []

    def disclosures_8k(self, ticker: str, since: date) -> list[Disclosure8K]:
        self.calls.append(("disclosures_8k", (ticker, since)))
        return []

    def float_info(self, ticker: str) -> FloatInfo | None:
        self.calls.append(("float_info", (ticker,)))
        return None

    def snapshot(self, ticker: str) -> Snapshot | None:
        self.calls.append(("snapshot", (ticker,)))
        return None
