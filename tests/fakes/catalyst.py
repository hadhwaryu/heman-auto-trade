"""Hand-built bars and port records for the T5 catalyst tests (SPEC §7).

Records are already fetched: tests never call Finnhub, Massive or the classifier.
`None` for a source means that call failed. An empty list means the call succeeded
and returned nothing. Prices on a gap day set `open` separately from `close`
(the breakout fake's `bars` copies close into open).
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from scanner.app.config import load_config
from scanner.ports.types import Disclosure8K, EarningsEvent, Growth, NewsItem, Text8K
from tests.fakes.breakout import AS_OF

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"

CFG = load_config()
ET = ZoneInfo("America/New_York")
# News window anchor: the scan session's close. SPEC §7.2 says "the last 18h" and
# names no clock; core has no Clock. See PROGRESS open question 11.
AS_OF_TS = datetime(AS_OF.year, AS_OF.month, AS_OF.day, 16, 0, tzinfo=ET)


def gap_frame(
    ticker: str,
    *,
    prev: float = 100.0,
    open_: float = 110.0,
    high: float = 120.0,
    low: float = 104.0,
    close: float = 115.0,
    volume: float = 9_000_000.0,
    prior_n: int = 30,
    prior_volume: float = 1_000_000.0,
    prior_closes: list[float] | None = None,
    as_of: date = AS_OF,
) -> pd.DataFrame:
    """`prior_n` flat sessions at `prev`, then one gap session on `as_of`.

    Pass `prior_closes` (oldest first, its last value is the prior close) to control
    the pre-gap path. The gap session is not part of that path.
    """
    closes = list(prior_closes) if prior_closes is not None else [prev] * prior_n
    n = len(closes) + 1
    dates = [d.date() for d in pd.bdate_range(end=as_of, periods=n)]
    opens = [*closes, open_]
    highs = [*closes, high]
    lows = [*closes, low]
    all_closes = [*closes, close]
    volumes = [prior_volume] * (n - 1) + [volume]
    return pd.DataFrame(
        {
            "date": dates,
            "key": ticker,
            "ticker": ticker,
            "open": opens,
            "high": highs,
            "low": lows,
            "close": all_closes,
            "volume": volumes,
        }
    )


def add_bar(
    frame: pd.DataFrame,
    when: date,
    open_: float,
    high: float,
    low: float,
    close: float,
    volume: float = 1_000_000.0,
) -> pd.DataFrame:
    row = frame.iloc[-1]
    extra = pd.DataFrame(
        {
            "date": [when],
            "key": [row["key"]],
            "ticker": [row["ticker"]],
            "open": [open_],
            "high": [high],
            "low": [low],
            "close": [close],
            "volume": [volume],
        }
    )
    return pd.concat([frame, extra], ignore_index=True)


def ohlcv(
    ticker: str,
    rows: list[tuple[float, float, float, float, float]],
    *,
    as_of: date = AS_OF,
) -> pd.DataFrame:
    """Rows are (open, high, low, close, volume), oldest first, last bar on `as_of`."""
    n = len(rows)
    dates = [d.date() for d in pd.bdate_range(end=as_of, periods=n)]
    return pd.DataFrame(
        {
            "date": dates,
            "key": ticker,
            "ticker": ticker,
            "open": [r[0] for r in rows],
            "high": [r[1] for r in rows],
            "low": [r[2] for r in rows],
            "close": [r[3] for r in rows],
            "volume": [r[4] for r in rows],
        }
    )


def earn(
    symbol: str,
    when: date,
    hour: str,
    actual: str | None = "1.20",
    estimate: str | None = "1.00",
) -> EarningsEvent:
    return EarningsEvent(
        symbol=symbol,
        date=when,
        hour=hour,
        eps_actual=None if actual is None else Decimal(actual),
        eps_estimate=None if estimate is None else Decimal(estimate),
        revenue_actual=None,
        revenue_estimate=None,
    )


def text_8k(
    ticker: str,
    filing_date: date,
    items: str = "2.02",
    accession: str = "acc-1",
) -> Text8K:
    return Text8K(
        accession_number=accession,
        cik="0000000001",
        ticker=ticker,
        filing_date=filing_date,
        form_type="8-K",
        items_text=items,
        url="https://example.test/8k",
    )


def disclosure(
    ticker: str,
    filing_date: date,
    category: str = "Results of Operations and Financial Condition",
    accession: str = "acc-d",
) -> Disclosure8K:
    return Disclosure8K(
        accession_number=accession,
        cik="0000000001",
        tickers=(ticker,),
        filing_date=filing_date,
        primary_category=category,
        secondary_category="",
        tertiary_category="",
        supporting_text="",
        url="https://example.test/disclosure",
    )


def news_item(
    ticker: str,
    published: datetime,
    *,
    item_id: str = "n1",
    title: str = "Headline",
) -> NewsItem:
    return NewsItem(
        id=item_id,
        tickers=(ticker,),
        published_utc=published,
        title=title,
        description="",
        url="https://example.test/news",
        publisher="Wire",
    )


def growth(eps: str | None = None, revenue: str | None = None) -> Growth:
    return Growth(
        None if eps is None else Decimal(eps),
        None if revenue is None else Decimal(revenue),
    )


def hours_before(ts: datetime, hours: int) -> datetime:
    return ts - timedelta(hours=hours)


def _dec(value: object) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def load_synthetic_catalyst() -> dict[str, object]:
    """Port records from the synthetic fixture JSON. Read-only; nothing here is written back."""
    earnings = [
        EarningsEvent(
            symbol=e["symbol"],
            date=date.fromisoformat(e["date"]),
            hour=e["hour"],
            eps_actual=_dec(e["epsActual"]),
            eps_estimate=_dec(e["epsEstimate"]),
            revenue_actual=_dec(e["revenueActual"]),
            revenue_estimate=_dec(e["revenueEstimate"]),
        )
        for e in json.loads((FIX / "earnings.json").read_text())
    ]
    filings: list[Text8K] = []
    disclosures: list[Disclosure8K] = []
    for raw in json.loads((FIX / "filings_8k.json").read_text()):
        filings.append(
            Text8K(
                accession_number=raw["accession_number"],
                cik=raw["cik"],
                ticker=raw["tickers"][0],
                filing_date=date.fromisoformat(raw["filing_date"]),
                form_type="8-K",
                items_text=" ".join(raw["items"]),
                url="https://example.test/8k",
            )
        )
        disclosures.append(
            Disclosure8K(
                accession_number=raw["accession_number"],
                cik=raw["cik"],
                tickers=tuple(raw["tickers"]),
                filing_date=date.fromisoformat(raw["filing_date"]),
                primary_category=raw["primary_category"],
                secondary_category="",
                tertiary_category="",
                supporting_text=raw.get("supporting_text", ""),
                url="https://example.test/disclosure",
            )
        )
    news = []
    for raw in json.loads((FIX / "news.json").read_text()):
        published = datetime.fromisoformat(raw["published_utc"].replace("Z", "+00:00"))
        news.append(
            NewsItem(
                id=raw["id"],
                tickers=tuple(raw["tickers"]),
                published_utc=published,
                title=raw["title"],
                description=raw["description"],
                url="https://example.test/news",
                publisher="Wire",
                sentiments={i["ticker"]: i["sentiment"] for i in raw.get("insights", [])},
            )
        )
    growths = {
        ticker: Growth(_dec(raw["epsGrowthQuarterlyYoy"]), _dec(raw["revenueGrowthQuarterlyYoy"]))
        for ticker, raw in json.loads((FIX / "financials.json").read_text()).items()
    }
    classifier: dict[str, dict[str, object]] = {}
    for key, raw in json.loads((FIX / "classifier.json").read_text()).items():
        numbers = {name: Decimal(str(val)) for name, val in raw.get("numbers", {}).items()}
        classifier[key] = {"label": raw["label"], "guidance": raw["guidance"], "numbers": numbers}
    return {
        "earnings": earnings,
        "filings": filings,
        "disclosures": disclosures,
        "news": news,
        "growth": growths,
        "classifier": classifier,
    }
