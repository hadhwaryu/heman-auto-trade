"""Contract tests: scanner/adapters/finnhub.py against recorded-shape Finnhub bodies (SPEC §2.1).

Header `X-Finnhub-Token`; the key never appears in a URL. Numbers become Decimal via str;
null becomes None. Error paths: 401 body, free-tier 429 then success, 5xx exhaustion.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import requests
import responses
from responses import matchers

from scanner.adapters.finnhub import FinnhubClient
from scanner.adapters.http import HttpError, RetryPolicy
from scanner.ports.types import EarningsEvent, Growth
from tests.fakes.retry import CapRng, SleepRecorder

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "contract" / "finnhub"
BASE = "https://finnhub.io/api/v1"
KEY = "b" * 26  # Synthetic value; requests are mocked.
POLICY = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=60.0)


def body(name: str) -> Any:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=True) as mock:
        yield mock
        for call in mock.calls:
            assert KEY not in str(call.request.url), "API key leaked into a URL"
            assert str(call.request.url).startswith(BASE)
            assert call.request.headers.get("X-Finnhub-Token") == KEY


@pytest.fixture
def sleep() -> SleepRecorder:
    return SleepRecorder()


@pytest.fixture
def client(sleep: SleepRecorder) -> FinnhubClient:
    return FinnhubClient(
        requests.Session(), KEY, policy=POLICY, sleep=sleep, rng=CapRng(), timeout=30
    )


CAL_URL = f"{BASE}/calendar/earnings"
CAL_Q = matchers.query_param_matcher({"from": "2026-10-26", "to": "2026-10-30"})
METRIC_URL = f"{BASE}/stock/metric"


def test_earnings_calendar_maps_rows(rsps: responses.RequestsMock, client: FinnhubClient) -> None:
    rsps.get(CAL_URL, json=body("earnings_calendar.json"), match=[CAL_Q])
    out = client.earnings_calendar(date(2026, 10, 26), date(2026, 10, 30))
    assert out == [
        EarningsEvent(
            "AAPL", date(2026, 10, 29), "amc", None, Decimal("1.62"), None, Decimal("101234000000")
        ),
        EarningsEvent(
            "QERN",
            date(2026, 10, 27),
            "bmo",
            Decimal("2.15"),
            Decimal("1.9"),
            Decimal("512300000.5"),
            Decimal("498000000"),
        ),
        EarningsEvent("NOEST", date(2026, 10, 28), "", Decimal("-0.12"), None, None, None),
        EarningsEvent(
            "MIDD", date(2026, 10, 30), "dmh", None, Decimal("0.4"), None, Decimal("2000000")
        ),
    ]
    for ev in out:
        for v in (ev.eps_actual, ev.eps_estimate, ev.revenue_actual, ev.revenue_estimate):
            assert v is None or isinstance(v, Decimal)


def test_earnings_calendar_decimal_is_exact(
    rsps: responses.RequestsMock, client: FinnhubClient
) -> None:
    # Decimal(str(1.9)) == Decimal("1.9"); Decimal(1.9) would be 1.899999999999999911...
    rsps.get(CAL_URL, json=body("earnings_calendar.json"))
    out = client.earnings_calendar(date(2026, 10, 26), date(2026, 10, 30))
    assert str(out[1].eps_estimate) == "1.9"


def test_earnings_calendar_empty(rsps: responses.RequestsMock, client: FinnhubClient) -> None:
    rsps.get(CAL_URL, json=body("earnings_calendar_empty.json"), match=[CAL_Q])
    assert client.earnings_calendar(date(2026, 10, 26), date(2026, 10, 30)) == []


def test_growth(rsps: responses.RequestsMock, client: FinnhubClient) -> None:
    rsps.get(
        METRIC_URL,
        json=body("metric.json"),
        match=[matchers.query_param_matcher({"symbol": "AAPL", "metric": "all"})],
    )
    assert client.growth("AAPL") == Growth(
        eps_yoy_pct=Decimal("12.47"), revenue_yoy_pct=Decimal("6.07")
    )


def test_growth_null_and_missing_are_none(
    rsps: responses.RequestsMock, client: FinnhubClient
) -> None:
    rsps.get(METRIC_URL, json=body("metric_partial.json"))
    assert client.growth("NEWCO") == Growth(eps_yoy_pct=None, revenue_yoy_pct=None)


def test_growth_empty_metric(rsps: responses.RequestsMock, client: FinnhubClient) -> None:
    rsps.get(METRIC_URL, json=body("metric_empty.json"))
    assert client.growth("ZZZZ") == Growth(None, None)


def test_401_raises_without_retry(
    rsps: responses.RequestsMock, client: FinnhubClient, sleep: SleepRecorder
) -> None:
    rsps.get(CAL_URL, json=body("error_401.json"), status=401)
    with pytest.raises(HttpError) as ei:
        client.earnings_calendar(date(2026, 10, 26), date(2026, 10, 30))
    assert ei.value.status == 401
    assert len(rsps.calls) == 1
    assert sleep.delays == []
    assert KEY not in str(ei.value)


def test_429_free_tier_limit_then_success(
    rsps: responses.RequestsMock, client: FinnhubClient, sleep: SleepRecorder
) -> None:
    # Finnhub free tier answers 429 {"error": "API limit reached..."} without Retry-After.
    rsps.get(METRIC_URL, json=body("error_429.json"), status=429)
    rsps.get(METRIC_URL, json=body("metric.json"))
    assert client.growth("AAPL").eps_yoy_pct == Decimal("12.47")
    assert len(rsps.calls) == 2
    assert sleep.delays == [1.0]  # CapRng returns the first cap: min(60, 1 * 2**0)


def test_429_with_retry_after(
    rsps: responses.RequestsMock, client: FinnhubClient, sleep: SleepRecorder
) -> None:
    rsps.get(CAL_URL, json=body("error_429.json"), status=429, headers={"Retry-After": "5"})
    rsps.get(CAL_URL, json=body("earnings_calendar_empty.json"))
    assert client.earnings_calendar(date(2026, 10, 26), date(2026, 10, 30)) == []
    assert sleep.delays == [5]


def test_429_every_attempt_raises(rsps: responses.RequestsMock, client: FinnhubClient) -> None:
    rsps.get(METRIC_URL, json=body("error_429.json"), status=429)
    with pytest.raises(HttpError) as ei:
        client.growth("AAPL")
    assert ei.value.status == 429
    assert len(rsps.calls) == POLICY.max_attempts


def test_503_every_attempt_raises(rsps: responses.RequestsMock, client: FinnhubClient) -> None:
    rsps.get(CAL_URL, status=503, body="Service Unavailable")
    with pytest.raises(HttpError) as ei:
        client.earnings_calendar(date(2026, 10, 26), date(2026, 10, 30))
    assert ei.value.status == 503
    assert len(rsps.calls) == POLICY.max_attempts


def test_error_body_never_leaks_the_key(
    rsps: responses.RequestsMock, client: FinnhubClient
) -> None:
    rsps.get(METRIC_URL, status=403, json={"error": f"token {KEY} has no access"})
    with pytest.raises(HttpError) as ei:
        client.growth("AAPL")
    assert KEY not in str(ei.value)
    assert KEY not in repr(ei.value)
