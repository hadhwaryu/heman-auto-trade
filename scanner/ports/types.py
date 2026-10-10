"""Data records exchanged across ports (SPEC §2.2). Money and ratios are Decimal."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal


@dataclass(frozen=True)
class TickerInfo:
    ticker: str
    cik: str | None
    name: str
    type: str
    exchange: str | None  # Massive primary_exchange MIC, e.g. "XNAS"
    market_cap: Decimal | None
    sic: str | None
    active: bool


@dataclass(frozen=True)
class Split:
    id: str
    ticker: str
    execution_date: date
    split_from: Decimal
    split_to: Decimal

    @property
    def ratio(self) -> Decimal:
        """New shares per old share: a 2-for-1 split has ratio 2."""
        return self.split_to / self.split_from


@dataclass(frozen=True)
class TickerChange:
    cik: str | None
    old_ticker: str
    new_ticker: str
    date: date  # the new ticker is in effect from this date


@dataclass(frozen=True)
class EarningsEvent:
    symbol: str
    date: date
    hour: str  # "bmo", "amc", "dmh" or ""
    eps_actual: Decimal | None
    eps_estimate: Decimal | None
    revenue_actual: Decimal | None
    revenue_estimate: Decimal | None


@dataclass(frozen=True)
class Growth:
    eps_yoy_pct: Decimal | None
    revenue_yoy_pct: Decimal | None


@dataclass(frozen=True)
class NewsItem:
    id: str
    tickers: tuple[str, ...]
    published_utc: datetime
    title: str
    description: str
    url: str
    publisher: str
    sentiments: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Text8K:
    accession_number: str
    cik: str
    ticker: str
    filing_date: date
    form_type: str
    items_text: str
    url: str


@dataclass(frozen=True)
class Disclosure8K:
    accession_number: str
    cik: str
    tickers: tuple[str, ...]
    filing_date: date
    primary_category: str
    secondary_category: str
    tertiary_category: str
    supporting_text: str
    url: str


@dataclass(frozen=True)
class FloatInfo:
    ticker: str
    free_float: int
    free_float_percent: Decimal
    effective_date: date


@dataclass(frozen=True)
class Snapshot:
    ticker: str
    last_price: Decimal | None
    updated: datetime | None
