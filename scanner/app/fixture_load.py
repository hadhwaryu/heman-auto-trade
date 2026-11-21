"""Load the synthetic fixture suite for dry-run / fixture nightly (no network)."""

from __future__ import annotations

import csv
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from scanner.ports.types import Disclosure8K, EarningsEvent, Growth, NewsItem, Text8K

ET = ZoneInfo("America/New_York")


def load_bars(fixture_dir: Path) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for path in sorted((fixture_dir / "bars").glob("*.csv")):
        ticker = path.stem
        with path.open(encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        frames.append(
            pd.DataFrame(
                {
                    "date": [date.fromisoformat(r["date"]) for r in rows],
                    "key": ticker,
                    "ticker": ticker,
                    "open": [float(r["open"]) for r in rows],
                    "high": [float(r["high"]) for r in rows],
                    "low": [float(r["low"]) for r in rows],
                    "close": [float(r["close"]) for r in rows],
                    "volume": [float(r["volume"]) for r in rows],
                }
            )
        )
    if not frames:
        raise FileNotFoundError(f"no bars under {fixture_dir / 'bars'}")
    return pd.concat(frames, ignore_index=True)


def load_reference(fixture_dir: Path, cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    mic = {name: code for code, name in cfg["universe"]["exchange_mics"].items()}
    out: dict[str, dict[str, Any]] = {}
    for row in json.loads((fixture_dir / "universe.json").read_text(encoding="utf-8")):
        out[row["ticker"]] = {
            "cik": row["cik"],
            "type": row["type"],
            "exchange": mic[row["exchange"]],
            "sic": row["sic"],
            "market_cap": None if row["market_cap"] is None else str(row["market_cap"]),
        }
    return out


def _dec(value: object) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def load_catalyst_records(fixture_dir: Path) -> dict[str, Any]:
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
        for e in json.loads((fixture_dir / "earnings.json").read_text(encoding="utf-8"))
    ]
    filings: list[Text8K] = []
    disclosures: list[Disclosure8K] = []
    for raw in json.loads((fixture_dir / "filings_8k.json").read_text(encoding="utf-8")):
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
    news: list[NewsItem] = []
    for raw in json.loads((fixture_dir / "news.json").read_text(encoding="utf-8")):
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
        for ticker, raw in json.loads(
            (fixture_dir / "financials.json").read_text(encoding="utf-8")
        ).items()
    }
    classifier: dict[str, dict[str, object]] = {}
    for key, raw in json.loads(
        (fixture_dir / "classifier.json").read_text(encoding="utf-8")
    ).items():
        numbers = {name: Decimal(str(val)) for name, val in raw.get("numbers", {}).items()}
        classifier[key] = {
            "label": raw["label"],
            "guidance": raw["guidance"],
            "numbers": numbers,
        }
    return {
        "earnings": earnings,
        "filings": filings,
        "disclosures": disclosures,
        "news": news,
        "growth": growths,
        "classifier": classifier,
    }


def scan_date(fixture_dir: Path) -> date:
    expected = json.loads((fixture_dir / "expected.json").read_text(encoding="utf-8"))
    return date.fromisoformat(str(expected["scan_date"]))


def as_of_ts(session: date) -> datetime:
    return datetime(session.year, session.month, session.day, 16, 0, tzinfo=ET)
