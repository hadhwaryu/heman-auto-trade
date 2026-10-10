"""Finnhub free-tier adapter: earnings calendar and quarterly growth (SPEC §2.1)."""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any

import requests

from scanner.adapters.http import HttpError, RetryPolicy, request_with_retry
from scanner.ports.types import EarningsEvent, Growth

FINNHUB_BASE = "https://finnhub.io/api/v1"


def _dec(value: Any) -> Decimal | None:
    return None if value is None else Decimal(str(value))


class FinnhubClient:
    def __init__(
        self,
        session: requests.Session,
        api_key: str,
        *,
        policy: RetryPolicy,
        sleep: Callable[[float], None],
        rng: random.Random,
        timeout: float,
    ) -> None:
        self._session = session
        self._headers = {"X-Finnhub-Token": api_key}
        self._policy = policy
        self._sleep = sleep
        self._rng = rng
        self._timeout = timeout

    def _json(self, path: str, params: Mapping[str, Any]) -> dict[str, Any]:
        url = FINNHUB_BASE + path
        response = request_with_retry(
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
        if response.status_code != 200:
            raise HttpError("GET", url, response.status_code)
        body: dict[str, Any] = response.json()
        return body

    def earnings_calendar(self, start: date, end: date) -> list[EarningsEvent]:
        body = self._json("/calendar/earnings", {"from": start.isoformat(), "to": end.isoformat()})
        return [
            EarningsEvent(
                symbol=str(e["symbol"]),
                date=date.fromisoformat(str(e["date"])),
                hour=str(e.get("hour") or ""),
                eps_actual=_dec(e.get("epsActual")),
                eps_estimate=_dec(e.get("epsEstimate")),
                revenue_actual=_dec(e.get("revenueActual")),
                revenue_estimate=_dec(e.get("revenueEstimate")),
            )
            for e in body.get("earningsCalendar") or []
        ]

    def growth(self, ticker: str) -> Growth:
        body = self._json("/stock/metric", {"symbol": ticker, "metric": "all"})
        metric = body.get("metric") or {}
        return Growth(
            eps_yoy_pct=_dec(metric.get("epsGrowthQuarterlyYoy")),
            revenue_yoy_pct=_dec(metric.get("revenueGrowthQuarterlyYoy")),
        )
