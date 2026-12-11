"""T1 audit findings 15-18: Massive adapter edge cases."""

from __future__ import annotations

import random
from datetime import UTC, date, datetime

import pandas as pd
import pytest
import requests
import responses

from scanner.adapters.http import HttpError, RetryPolicy
from scanner.adapters.massive import MASSIVE_BASE, MassiveClient

KEY = "a" * 22  # Synthetic value; requests are mocked.


def client() -> MassiveClient:
    return MassiveClient(
        requests.Session(),
        KEY,
        policy=RetryPolicy(3, 1.0, 8.0),
        sleep=lambda _s: None,
        rng=random.Random(0),
        timeout=30,
        page_limit=1000,
    )


def test_page_two_403_raises_without_retry_or_key() -> None:
    page2 = f"{MASSIVE_BASE}/v3/reference/tickers?cursor=abc"
    with responses.RequestsMock() as rsps:
        first = {"status": "OK", "results": [{"ticker": "AAA"}], "next_url": page2}
        rsps.get(f"{MASSIVE_BASE}/v3/reference/tickers", json=first)
        rsps.get(page2, status=403, json={"status": "NOT_AUTHORIZED", "message": KEY})
        with pytest.raises(HttpError) as exc:
            client().list_tickers()
        assert len(rsps.calls) == 2  # page 2 not retried
    assert exc.value.status == 403
    assert KEY not in str(exc.value)


def test_float_info_404_is_none() -> None:
    with responses.RequestsMock() as rsps:
        rsps.get(f"{MASSIVE_BASE}/stocks/vX/float", status=404, json={"status": "NOT_FOUND"})
        assert client().float_info("NOPE") is None
        assert len(rsps.calls) == 1


def test_grouped_row_without_vwap_uses_close() -> None:
    body = {"status": "OK", "results": [{"T": "X", "o": 10, "h": 11, "l": 9, "c": 10.5, "v": 100}]}
    with responses.RequestsMock() as rsps:
        rsps.get(f"{MASSIVE_BASE}/v2/aggs/grouped/locale/us/market/stocks/2026-09-25", json=body)
        df = client().grouped_daily(date(2026, 9, 25))
    assert df["vwap"].tolist() == [10.5]


def test_empty_grouped_frame_has_numeric_dtypes() -> None:
    with responses.RequestsMock() as rsps:
        rsps.get(f"{MASSIVE_BASE}/v2/aggs/grouped/locale/us/market/stocks/2026-09-25",
                 json={"status": "OK", "resultsCount": 0})  # fmt: skip
        df = client().grouped_daily(date(2026, 9, 25))
    assert df.empty
    for col in ("open", "high", "low", "close", "vwap"):
        assert df[col].dtype == "float64"
    assert df["volume"].dtype == "int64"
    assert isinstance(df, pd.DataFrame)


def test_news_insight_without_sentiment_is_ignored() -> None:
    body = {
        "status": "OK",
        "results": [
            {"id": "n1", "tickers": ["UBER"], "published_utc": "2026-09-25T12:00:00Z",
             "title": "t", "insights": [{"ticker": "UBER"}]}
        ],
    }  # fmt: skip
    with responses.RequestsMock() as rsps:
        rsps.get(f"{MASSIVE_BASE}/v2/reference/news", json=body)
        items = client().news("UBER", datetime(2026, 9, 25, tzinfo=UTC))
    assert items[0].sentiments == {}
