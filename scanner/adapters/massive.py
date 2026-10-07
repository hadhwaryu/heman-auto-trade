"""Massive (formerly Polygon.io) Stocks Starter adapter (SPEC §2.1).

The API key travels only in the Authorization header, never in a URL. Every call goes
through request_with_retry. Pagination follows `next_url`.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal
from itertools import pairwise
from typing import Any

import pandas as pd
import requests

from scanner.adapters.http import HttpError, RetryPolicy, request_with_retry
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

MASSIVE_BASE = "https://api.massive.com"
BAR_COLUMNS = ["date", "ticker", "open", "high", "low", "close", "volume", "vwap"]
_TEXT_8K_PAGE_MAX = 100  # endpoint maximum


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


def _day(value: str) -> date:
    return date.fromisoformat(value[:10])


def _iso_z(ts: datetime) -> str:
    return ts.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class MassiveClient:
    def __init__(
        self,
        session: requests.Session,
        api_key: str,
        *,
        policy: RetryPolicy,
        sleep: Callable[[float], None],
        rng: random.Random,
        timeout: float,
        page_limit: int,
    ) -> None:
        self._session = session
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._policy = policy
        self._sleep = sleep
        self._rng = rng
        self._timeout = timeout
        self._page_limit = page_limit

    # ------------------------------------------------------------------ plumbing

    def _get(self, url: str, params: Mapping[str, Any] | None = None) -> requests.Response:
        return request_with_retry(
            self._session,
            "GET",
            url,
            policy=self._policy,
            sleep=self._sleep,
            rng=self._rng,
            timeout=self._timeout,
            headers=self._headers,
            params=params,
        )

    def _json(
        self, path: str, params: Mapping[str, Any] | None = None, *, none_on_404: bool = False
    ) -> dict[str, Any] | None:
        response = self._get(MASSIVE_BASE + path, params)
        if response.status_code == 404 and none_on_404:
            return None
        if response.status_code != 200:
            raise HttpError("GET", MASSIVE_BASE + path, response.status_code)
        body: dict[str, Any] = response.json()
        return body

    def _paged(self, path: str, params: Mapping[str, Any]) -> Iterator[dict[str, Any]]:
        body = self._json(path, params)
        while body is not None:
            yield from body.get("results") or []
            next_url = body.get("next_url")
            if not next_url:
                return
            response = self._get(str(next_url))
            if response.status_code != 200:
                raise HttpError("GET", str(next_url), response.status_code)
            body = response.json()

    # ------------------------------------------------------------------ endpoints

    def grouped_daily(self, day: date) -> pd.DataFrame:
        body = self._json(
            f"/v2/aggs/grouped/locale/us/market/stocks/{day.isoformat()}",
            {"adjusted": "false", "include_otc": "false"},
        )
        results = (body or {}).get("results") or []
        if not results:
            return pd.DataFrame(
                {
                    "date": pd.Series(dtype="object"),
                    "ticker": pd.Series(dtype="object"),
                    "open": pd.Series(dtype="float64"),
                    "high": pd.Series(dtype="float64"),
                    "low": pd.Series(dtype="float64"),
                    "close": pd.Series(dtype="float64"),
                    "volume": pd.Series(dtype="int64"),
                    "vwap": pd.Series(dtype="float64"),
                }
            )[BAR_COLUMNS]
        frame = pd.DataFrame(
            {
                "date": [day] * len(results),
                "ticker": [r["T"] for r in results],
                "open": [float(r["o"]) for r in results],
                "high": [float(r["h"]) for r in results],
                "low": [float(r["l"]) for r in results],
                "close": [float(r["c"]) for r in results],
                "volume": [round(float(r["v"])) for r in results],
                "vwap": [float(r.get("vw", r["c"])) for r in results],
            }
        )
        frame["volume"] = frame["volume"].astype("int64")
        return frame[BAR_COLUMNS]

    @staticmethod
    def _ticker_info(r: Mapping[str, Any]) -> TickerInfo:
        return TickerInfo(
            ticker=str(r["ticker"]),
            cik=r.get("cik") or None,
            name=str(r.get("name", "")),
            type=str(r.get("type", "")),
            exchange=r.get("primary_exchange") or None,
            market_cap=_dec(r.get("market_cap")),
            sic=r.get("sic_code") or None,
            active=bool(r.get("active", True)),
        )

    def list_tickers(self) -> list[TickerInfo]:
        rows = self._paged(
            "/v3/reference/tickers",
            {"market": "stocks", "active": "true", "limit": self._page_limit},
        )
        return [self._ticker_info({**r, "market_cap": None}) for r in rows]

    def ticker_overview(self, ticker: str) -> TickerInfo | None:
        body = self._json(f"/v3/reference/tickers/{ticker}", none_on_404=True)
        if body is None or not body.get("results"):
            return None
        return self._ticker_info(body["results"])

    def splits(self, since: date) -> list[Split]:
        rows = self._paged(
            "/stocks/v1/splits",
            {"execution_date.gte": since.isoformat(), "limit": self._page_limit},
        )
        return [
            Split(
                id=str(r["id"]),
                ticker=str(r["ticker"]),
                execution_date=_day(str(r["execution_date"])),
                split_from=Decimal(str(r["split_from"])),
                split_to=Decimal(str(r["split_to"])),
            )
            for r in rows
        ]

    def ticker_changes(self, ticker: str) -> list[TickerChange]:
        body = self._json(
            f"/vX/reference/tickers/{ticker}/events",
            {"types": "ticker_change"},
            none_on_404=True,
        )
        if body is None:
            return []
        results = body.get("results") or {}
        cik = results.get("cik") or None
        events = sorted(
            (e for e in results.get("events") or [] if e.get("type") == "ticker_change"),
            key=lambda e: str(e["date"]),
        )
        return [
            TickerChange(
                cik=cik,
                old_ticker=str(prev["ticker_change"]["ticker"]),
                new_ticker=str(cur["ticker_change"]["ticker"]),
                date=_day(str(cur["date"])),
            )
            for prev, cur in pairwise(events)
        ]

    def news(self, ticker: str, since: datetime) -> list[NewsItem]:
        rows = self._paged(
            "/v2/reference/news",
            {
                "ticker": ticker,
                "published_utc.gte": _iso_z(since),
                "order": "asc",
                "sort": "published_utc",
                "limit": self._page_limit,
            },
        )
        return [
            NewsItem(
                id=str(r["id"]),
                tickers=tuple(r.get("tickers") or ()),
                published_utc=datetime.fromisoformat(str(r["published_utc"])),
                title=str(r.get("title", "")),
                description=str(r.get("description", "")),
                url=str(r.get("article_url", "")),
                publisher=str((r.get("publisher") or {}).get("name", "")),
                sentiments={
                    str(i["ticker"]): str(i["sentiment"])
                    for i in r.get("insights") or []
                    if "ticker" in i and "sentiment" in i
                },
            )
            for r in rows
        ]

    def filings_8k_text(self, ticker: str, since: date) -> list[Text8K]:
        rows = self._paged(
            "/stocks/filings/8-K/vX/text",
            {"ticker": ticker, "filing_date.gte": since.isoformat(), "limit": _TEXT_8K_PAGE_MAX},
        )
        return [
            Text8K(
                accession_number=str(r["accession_number"]),
                cik=str(r.get("cik", "")),
                ticker=str(r.get("ticker", ticker)),
                filing_date=_day(str(r["filing_date"])),
                form_type=str(r.get("form_type", "")),
                items_text=str(r.get("items_text", "")),
                url=str(r.get("filing_url", "")),
            )
            for r in rows
        ]

    def disclosures_8k(self, ticker: str, since: date) -> list[Disclosure8K]:
        rows = self._paged(
            "/stocks/filings/8-K/vX/disclosures",
            {"tickers": ticker, "filing_date.gte": since.isoformat(), "limit": self._page_limit},
        )
        return [
            Disclosure8K(
                accession_number=str(r["accession_number"]),
                cik=str(r.get("cik", "")),
                tickers=tuple(r.get("tickers") or ()),
                filing_date=_day(str(r["filing_date"])),
                primary_category=str(r.get("primary_category", "")),
                secondary_category=str(r.get("secondary_category", "")),
                tertiary_category=str(r.get("tertiary_category", "")),
                supporting_text=str(r.get("supporting_text", "")),
                url=str(r.get("filing_url", "")),
            )
            for r in rows
        ]

    def float_info(self, ticker: str) -> FloatInfo | None:
        body = self._json("/stocks/vX/float", {"ticker": ticker}, none_on_404=True)
        results = (body or {}).get("results") or []
        if not results:
            return None
        r = results[0]
        return FloatInfo(
            ticker=str(r["ticker"]),
            free_float=int(r["free_float"]),
            free_float_percent=Decimal(str(r["free_float_percent"])),
            effective_date=_day(str(r["effective_date"])),
        )

    def snapshot(self, ticker: str) -> Snapshot | None:
        body = self._json(
            f"/v2/snapshot/locale/us/markets/stocks/tickers/{ticker}", none_on_404=True
        )
        if body is None or not body.get("ticker"):
            return None
        t = body["ticker"]
        updated = t.get("updated")
        return Snapshot(
            ticker=str(t.get("ticker", ticker)),
            last_price=_dec((t.get("lastTrade") or {}).get("p")),
            updated=None
            if updated is None
            else datetime.fromtimestamp(int(updated) / 1_000_000_000, tz=UTC),
        )
