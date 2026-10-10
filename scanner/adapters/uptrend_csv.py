"""Uptrend-ratio cross-check (SPEC §5): the public CSV used by the uptrend-analyzer skill.

Display only. Any failure returns None, shown as "uptrend n/a".
"""

from __future__ import annotations

import csv
import io
import random
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation

import requests

from scanner.adapters.http import HttpError, RetryPolicy, request_with_retry

_PERCENT = Decimal(100)


class UptrendCsv:
    def __init__(
        self,
        session: requests.Session,
        *,
        url: str,
        worksheet: str,
        policy: RetryPolicy,
        sleep: Callable[[float], None],
        rng: random.Random,
        timeout: float,
    ) -> None:
        self._session = session
        self._url = url
        self._worksheet = worksheet
        self._policy = policy
        self._sleep = sleep
        self._rng = rng
        self._timeout = timeout

    def uptrend_ratio(self, as_of: date) -> Decimal | None:
        try:
            response = request_with_retry(
                self._session,
                "GET",
                self._url,
                policy=self._policy,
                sleep=self._sleep,
                rng=self._rng,
                timeout=self._timeout,
            )
        except HttpError:
            return None
        if response.status_code != 200:
            return None
        best: tuple[date, Decimal] | None = None
        try:
            for row in csv.DictReader(io.StringIO(response.text)):
                if (row.get("worksheet") or "").strip() != self._worksheet:
                    continue
                row_date = date.fromisoformat((row.get("date") or "").strip()[:10])
                if row_date > as_of:
                    continue
                ratio = Decimal((row.get("ratio") or "").strip())
                if best is None or row_date > best[0]:
                    best = (row_date, ratio)
        except (ValueError, InvalidOperation):
            return None
        return None if best is None else best[1] * _PERCENT
