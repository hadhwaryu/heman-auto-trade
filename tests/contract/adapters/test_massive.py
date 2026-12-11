"""Contract tests: scanner/adapters/massive.py vs recorded-shape Massive bodies (SPEC §2.1, §20.2).

Every call is checked for: base URL, `Authorization: Bearer <key>` header, the key never in
any URL, the exact query parameters. Error paths: 401/403 (no retry), 404 (None / []),
429 with Retry-After, 5xx exhaustion, and error bodies that never leak the key.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pandas as pd
import pytest
import requests
import responses
from responses import matchers

from scanner.adapters.http import HttpError, RetryPolicy
from scanner.adapters.massive import MassiveClient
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
from tests.fakes.retry import CapRng, SleepRecorder

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "contract" / "massive"
BASE = "https://api.massive.com"
KEY = "c" * 27  # Synthetic value; requests are mocked.
POLICY = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=60.0)
DAY = date(2026, 9, 25)
GROUPED_COLUMNS = ["date", "ticker", "open", "high", "low", "close", "volume", "vwap"]


def body(name: str) -> Any:
    return json.loads((FIX / name).read_text(encoding="utf-8"))


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=True) as mock:
        yield mock
        # Every recorded call: right host, bearer header, key never in the URL.
        for call in mock.calls:
            assert KEY not in str(call.request.url), "API key leaked into a URL"
            assert str(call.request.url).startswith(BASE)
            assert call.request.headers.get("Authorization") == f"Bearer {KEY}"


@pytest.fixture
def sleep() -> SleepRecorder:
    return SleepRecorder()


@pytest.fixture
def client(sleep: SleepRecorder) -> MassiveClient:
    return MassiveClient(
        requests.Session(),
        KEY,
        policy=POLICY,
        sleep=sleep,
        rng=CapRng(),
        timeout=30,
        page_limit=2,
    )


def q(params: dict[str, str]) -> Any:
    return matchers.query_param_matcher(params)


def cursor(value: str) -> Any:
    return matchers.query_param_matcher({"cursor": value}, strict_match=False)


# =========================================================================== grouped daily


GROUPED_URL = f"{BASE}/v2/aggs/grouped/locale/us/market/stocks/2026-09-25"
GROUPED_Q = {"adjusted": "false", "include_otc": "false"}


def test_grouped_daily_maps_results(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(GROUPED_URL, json=body("grouped_daily.json"), match=[q(GROUPED_Q)])
    df = client.grouped_daily(DAY)
    assert isinstance(df, pd.DataFrame)
    assert list(df.columns) == GROUPED_COLUMNS
    assert len(df) == 3
    aapl = df[df["ticker"] == "AAPL"].iloc[0]
    assert aapl["date"] == DAY
    assert type(aapl["date"]) is date
    assert aapl["open"] == pytest.approx(253.21)
    assert aapl["high"] == pytest.approx(256.79)
    assert aapl["low"] == pytest.approx(252.94)
    assert aapl["close"] == pytest.approx(255.46)
    assert aapl["volume"] == 70790813  # float 70790813.0 in the body -> int
    assert aapl["vwap"] == pytest.approx(254.8811)
    for col in ("open", "high", "low", "close", "vwap"):
        assert df[col].dtype == "float64"
    assert df["volume"].dtype == "int64"
    assert set(df["ticker"]) == {"AAPL", "MSFT", "TINY"}


def test_grouped_daily_passes_timeout(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(GROUPED_URL, json=body("grouped_daily.json"))
    client.grouped_daily(DAY)
    assert rsps.calls[0].request.req_kwargs["timeout"] == 30  # type: ignore[attr-defined]


def test_grouped_daily_no_results_is_empty_frame(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    rsps.get(GROUPED_URL, json=body("grouped_daily_empty.json"), match=[q(GROUPED_Q)])
    df = client.grouped_daily(DAY)
    assert df.empty
    assert list(df.columns) == GROUPED_COLUMNS


def test_grouped_daily_empty_results_list_is_empty_frame(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    rsps.get(GROUPED_URL, json={"status": "OK", "resultsCount": 0, "results": []})
    df = client.grouped_daily(DAY)
    assert df.empty
    assert list(df.columns) == GROUPED_COLUMNS


# =========================================================================== tickers


TICKERS_URL = f"{BASE}/v3/reference/tickers"


def test_list_tickers_paginates(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(
        TICKERS_URL,
        json=body("tickers_page2.json"),
        match=[cursor("YWN0aXZlPXRydWUmZGF0ZT0yMDI2LTA5LTI1")],
    )
    rsps.get(
        TICKERS_URL,
        json=body("tickers_page1.json"),
        match=[q({"market": "stocks", "active": "true", "limit": "2"})],
    )
    out = client.list_tickers()
    assert [t.ticker for t in out] == ["AAPL", "SPY", "TSM"]
    assert len(rsps.calls) == 2
    assert out[0] == TickerInfo(
        ticker="AAPL",
        cik="0000320193",
        name="Apple Inc.",
        type="CS",
        exchange="XNAS",
        market_cap=None,
        sic=None,
        active=True,
    )
    assert out[1].cik is None  # ETF without cik
    assert out[1].type == "ETF"
    assert out[1].exchange == "ARCX"
    assert out[2].type == "ADRC"
    assert out[2].exchange == "XNYS"
    assert all(t.market_cap is None for t in out)


def test_ticker_overview(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{TICKERS_URL}/AAPL", json=body("ticker_overview.json"))
    info = client.ticker_overview("AAPL")
    assert info == TickerInfo(
        ticker="AAPL",
        cik="0000320193",
        name="Apple Inc.",
        type="CS",
        exchange="XNAS",
        market_cap=Decimal("3791234567890.25"),
        sic="3571",
        active=True,
    )
    assert isinstance(info.market_cap, Decimal)


def test_ticker_overview_without_market_cap(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    rsps.get(f"{TICKERS_URL}/TSM", json=body("ticker_overview_no_cap.json"))
    info = client.ticker_overview("TSM")
    assert info is not None
    assert info.market_cap is None
    assert info.type == "ADRC"
    assert info.sic == "3674"


def test_ticker_overview_404_is_none(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{TICKERS_URL}/NOPE", json=body("not_found.json"), status=404)
    assert client.ticker_overview("NOPE") is None
    assert len(rsps.calls) == 1


# =========================================================================== splits


SPLITS_URL = f"{BASE}/stocks/v1/splits"


def test_splits_paginates_and_maps(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(SPLITS_URL, json=body("splits_page2.json"), match=[cursor("c3BsaXRzX3BhZ2VfMg")])
    rsps.get(
        SPLITS_URL,
        json=body("splits_page1.json"),
        match=[q({"execution_date.gte": "2026-09-21", "limit": "2"})],
    )
    out = client.splits(since=date(2026, 9, 21))
    assert out == [
        Split(
            "E36416cce743c3964c5da63e1ef1626c0aece30fb47302eea5a49c0055c04e8d0",
            "NVDQ",
            date(2026, 9, 22),
            Decimal("1"),
            Decimal("2"),
        ),
        Split(
            "E90a77bdf742661741ed7c8fc086415f0457c2816c45899d73aaa88bdc8ff6025",
            "REVS",
            date(2026, 9, 24),
            Decimal("10"),
            Decimal("1"),
        ),
        Split(
            "Eaaa77bdf742661741ed7c8fc086415f0457c2816c45899d73aaa88bdc8ff6026",
            "THRE",
            date(2026, 9, 25),
            Decimal("2"),
            Decimal("3"),
        ),
    ]
    assert out[0].ratio == Decimal("2")
    assert out[1].ratio == Decimal("0.1")
    assert out[2].ratio == Decimal("1.5")


# =========================================================================== ticker events


def test_ticker_changes_pairs_sorted_events(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    rsps.get(
        f"{BASE}/vX/reference/tickers/META/events",
        json=body("ticker_events.json"),
        match=[q({"types": "ticker_change"})],
    )
    # Events arrive newest first; sorted: FB (2012-05-18), META (2022-06-09).
    assert client.ticker_changes("META") == [
        TickerChange(cik="0001326801", old_ticker="FB", new_ticker="META", date=date(2022, 6, 9)),
    ]


def test_ticker_changes_three_events(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{BASE}/vX/reference/tickers/CCC/events", json=body("ticker_events_three.json"))
    # sorted: AAA 2019-01-02, BBB 2024-03-01, CCC 2026-09-23 -> two consecutive pairs
    assert client.ticker_changes("CCC") == [
        TickerChange("0000123456", "AAA", "BBB", date(2024, 3, 1)),
        TickerChange("0000123456", "BBB", "CCC", date(2026, 9, 23)),
    ]


def test_ticker_changes_single_event_is_empty(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    rsps.get(f"{BASE}/vX/reference/tickers/AAPL/events", json=body("ticker_events_single.json"))
    assert client.ticker_changes("AAPL") == []


def test_ticker_changes_404_is_empty(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{BASE}/vX/reference/tickers/GONE/events", json=body("not_found.json"), status=404)
    assert client.ticker_changes("GONE") == []


# =========================================================================== news


NEWS_URL = f"{BASE}/v2/reference/news"


def test_news_paginates_and_maps(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(NEWS_URL, json=body("news_page2.json"), match=[cursor("bmV3c19wYWdlXzI")])
    rsps.get(
        NEWS_URL,
        json=body("news_page1.json"),
        match=[
            q(
                {
                    "ticker": "UBER",
                    "published_utc.gte": "2026-09-24T06:00:00Z",
                    "order": "asc",
                    "sort": "published_utc",
                    "limit": "2",
                }
            )
        ],
    )
    out = client.news("UBER", since=datetime(2026, 9, 24, 6, 0, tzinfo=UTC))
    assert len(out) == 2
    first = out[0]
    assert isinstance(first, NewsItem)
    assert first.id == "8ec638777ca03b553ae516761c2a22ba2fdd2f37befae3ab6fdab74e9e5193eb"
    assert first.tickers == ("UBER", "LYFT")
    assert first.published_utc == datetime(2026, 9, 24, 18, 33, 53, tzinfo=UTC)
    assert first.title == "Markets are underestimating Fed cuts: UBS"
    assert first.description.startswith("UBS analysts warn")
    assert first.url == (
        "https://uk.investing.com/news/stock-market-news/markets-are-underestimating-fed-cuts-ubs-3559968"
    )
    assert first.publisher == "Investing.com"
    assert dict(first.sentiments) == {"UBER": "positive", "LYFT": "neutral"}
    second = out[1]
    assert second.publisher == "Example Wire"
    assert dict(second.sentiments) == {}  # no insights in the body
    assert second.url == "https://www.example.invalid/uber-guidance"


# =========================================================================== 8-K


TEXT_URL = f"{BASE}/stocks/filings/8-K/vX/text"
DISC_URL = f"{BASE}/stocks/filings/8-K/vX/disclosures"


def test_filings_8k_text_paginates_and_maps(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    rsps.get(TEXT_URL, json=body("filings_8k_text_page2.json"), match=[cursor("OGtfdGV4dF8y")])
    rsps.get(
        TEXT_URL,
        json=body("filings_8k_text_page1.json"),
        match=[
            q(
                {
                    "ticker": "AAPL",
                    "filing_date.gte": "2026-07-01",
                    "limit": "100",
                }
            )
        ],
    )
    out = client.filings_8k_text("AAPL", since=date(2026, 7, 1))
    assert out[0] == Text8K(
        accession_number="0000320193-26-000091",
        cik="0000320193",
        ticker="AAPL",
        filing_date=date(2026, 7, 31),
        form_type="8-K",
        items_text=(
            "Item 2.02 Results of Operations and Financial Condition. On July 31, 2026, "
            "Apple Inc. issued a press release regarding its financial results."
        ),
        url=(
            "https://www.sec.gov/Archives/edgar/data/320193/000032019326000091/"
            "0000320193-26-000091-index.htm"
        ),
    )
    assert out[1].form_type == "8-K/A"
    assert out[1].filing_date == date(2026, 9, 9)
    assert len(out) == 2


def test_disclosures_8k_paginates_and_maps(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    rsps.get(DISC_URL, json=body("disclosures_8k_page2.json"), match=[cursor("ZGlzY2xfMg")])
    rsps.get(
        DISC_URL,
        json=body("disclosures_8k_page1.json"),
        match=[
            q(
                {
                    "tickers": "AAPL",
                    "filing_date.gte": "2026-07-01",
                    "limit": "2",
                }
            )
        ],
    )
    out = client.disclosures_8k("AAPL", since=date(2026, 7, 1))
    assert out[0] == Disclosure8K(
        accession_number="0000320193-26-000091",
        cik="0000320193",
        tickers=("AAPL",),
        filing_date=date(2026, 7, 31),
        primary_category="Financial Results",
        secondary_category="Quarterly Earnings",
        tertiary_category="Earnings Release",
        supporting_text=(
            "Apple Inc. issued a press release regarding its financial results "
            "for its fiscal third quarter."
        ),
        url=(
            "https://www.sec.gov/Archives/edgar/data/320193/000032019326000091/"
            "0000320193-26-000091-index.htm"
        ),
    )
    assert out[1].tickers == ("AAPL", "AAPL.WS")
    assert out[1].primary_category == "Corporate Governance"


# =========================================================================== float, snapshot


def test_float_info(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{BASE}/stocks/vX/float", json=body("float.json"), match=[q({"ticker": "AAPL"})])
    assert client.float_info("AAPL") == FloatInfo(
        ticker="AAPL",
        free_float=14781212345,
        free_float_percent=Decimal("99.6"),
        effective_date=date(2026, 8, 14),
    )


def test_float_info_empty_is_none(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{BASE}/stocks/vX/float", json=body("float_empty.json"))
    assert client.float_info("ZZZZ") is None


SNAP_URL = f"{BASE}/v2/snapshot/locale/us/markets/stocks/tickers"


def test_snapshot(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{SNAP_URL}/AAPL", json=body("snapshot.json"))
    snap = client.snapshot("AAPL")
    # updated 1605195918306274000 ns = 1605195918 s + 306274000 ns = 2020-11-12 15:45:18.306274Z
    assert snap == Snapshot(
        ticker="AAPL",
        last_price=Decimal("160.3"),
        updated=datetime(2020, 11, 12, 15, 45, 18, 306274, tzinfo=UTC),
    )
    assert snap is not None and snap.updated is not None
    assert snap.updated.utcoffset() is not None


def test_snapshot_without_last_trade(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{SNAP_URL}/NEWCO", json=body("snapshot_no_trade.json"))
    snap = client.snapshot("NEWCO")
    assert snap is not None
    assert snap.ticker == "NEWCO"
    assert snap.last_price is None
    assert snap.updated is None


def test_snapshot_404_is_none(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(f"{SNAP_URL}/NOPE", json=body("not_found.json"), status=404)
    assert client.snapshot("NOPE") is None


# =========================================================================== errors


@pytest.mark.parametrize(("status", "fixture"), [(401, "error_401.json"), (403, "error_403.json")])
def test_auth_errors_raise_without_retry(
    rsps: responses.RequestsMock,
    client: MassiveClient,
    sleep: SleepRecorder,
    status: int,
    fixture: str,
) -> None:
    rsps.get(GROUPED_URL, json=body(fixture), status=status)
    with pytest.raises(HttpError) as ei:
        client.grouped_daily(DAY)
    assert ei.value.status == status
    assert len(rsps.calls) == 1
    assert sleep.delays == []
    assert KEY not in str(ei.value)


def test_404_on_grouped_daily_raises(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    # None/[] on 404 applies only to overview, ticker events and snapshot.
    rsps.get(GROUPED_URL, json=body("not_found.json"), status=404)
    with pytest.raises(HttpError) as ei:
        client.grouped_daily(DAY)
    assert ei.value.status == 404


def test_404_on_list_endpoints_raises(rsps: responses.RequestsMock, client: MassiveClient) -> None:
    rsps.get(SPLITS_URL, json=body("not_found.json"), status=404)
    with pytest.raises(HttpError):
        client.splits(since=DAY)


def test_429_with_retry_after_then_success(
    rsps: responses.RequestsMock, client: MassiveClient, sleep: SleepRecorder
) -> None:
    rsps.get(GROUPED_URL, json=body("error_429.json"), status=429, headers={"Retry-After": "2"})
    rsps.get(GROUPED_URL, json=body("grouped_daily.json"))
    df = client.grouped_daily(DAY)
    assert len(df) == 3
    assert sleep.delays == [2]
    assert len(rsps.calls) == 2


def test_429_on_second_page_is_retried(
    rsps: responses.RequestsMock, client: MassiveClient, sleep: SleepRecorder
) -> None:
    page2 = cursor("YWN0aXZlPXRydWUmZGF0ZT0yMDI2LTA5LTI1")
    rsps.get(
        TICKERS_URL,
        json=body("error_429.json"),
        status=429,
        headers={"Retry-After": "1"},
        match=[page2],
    )
    rsps.get(TICKERS_URL, json=body("tickers_page2.json"), match=[page2])
    rsps.get(
        TICKERS_URL,
        json=body("tickers_page1.json"),
        match=[q({"market": "stocks", "active": "true", "limit": "2"})],
    )
    out = client.list_tickers()
    assert [t.ticker for t in out] == ["AAPL", "SPY", "TSM"]
    assert sleep.delays == [1]


def test_500_every_attempt_raises(
    rsps: responses.RequestsMock, client: MassiveClient, sleep: SleepRecorder
) -> None:
    rsps.get(GROUPED_URL, json=body("error_500.json"), status=500)
    with pytest.raises(HttpError) as ei:
        client.grouped_daily(DAY)
    assert ei.value.status == 500
    assert len(rsps.calls) == POLICY.max_attempts
    assert len(sleep.delays) == POLICY.max_attempts - 1


def test_error_body_never_leaks_the_key(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    # A hostile/echoing error body that contains the key must not reach the exception text.
    rsps.get(
        f"{TICKERS_URL}/AAPL",
        status=400,
        json={"status": "ERROR", "error": f"bad request for apiKey={KEY}"},
    )
    with pytest.raises(HttpError) as ei:
        client.ticker_overview("AAPL")
    assert KEY not in str(ei.value)
    assert KEY not in repr(ei.value)
    assert all(KEY not in str(a) for a in ei.value.args)


def test_connection_error_exhaustion_raises_status_none(
    rsps: responses.RequestsMock, client: MassiveClient
) -> None:
    rsps.get(f"{SNAP_URL}/AAPL", body=requests.ConnectionError("reset"))
    with pytest.raises(HttpError) as ei:
        client.snapshot("AAPL")
    assert ei.value.status is None
    assert len(rsps.calls) == POLICY.max_attempts
