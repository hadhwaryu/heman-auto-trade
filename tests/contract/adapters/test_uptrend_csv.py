"""Contract tests: scanner/adapters/uptrend_csv.py (SPEC §2.1, §5 uptrend cross-check).

`ratio` in the CSV is a fraction; the adapter returns percent as Decimal. Latest row for the
worksheet with date <= as_of (no look-ahead). Any failure -> None ("uptrend n/a"), never raises.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
import requests
import responses

from scanner.adapters.http import RetryPolicy
from scanner.adapters.uptrend_csv import UptrendCsv
from scanner.app.config import load_config
from tests.fakes.retry import CapRng, SleepRecorder

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "contract" / "uptrend"
URL = "https://raw.example.invalid/data/uptrend_ratio_timeseries.csv"
POLICY = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=60.0)


def csv(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def make(worksheet: str = "all", sleep: SleepRecorder | None = None) -> UptrendCsv:
    return UptrendCsv(
        requests.Session(),
        url=URL,
        worksheet=worksheet,
        policy=POLICY,
        sleep=sleep if sleep is not None else SleepRecorder(),
        rng=CapRng(),
        timeout=30,
    )


def test_config_url_is_the_tradermonty_csv() -> None:
    cfg = load_config()["data"]
    assert cfg["uptrend_csv_url"].endswith("/uptrend_ratio_timeseries.csv")
    assert cfg["uptrend_worksheet"] == "all"


@pytest.mark.parametrize(
    ("as_of", "expected"),
    [
        (date(2026, 9, 23), Decimal("28.8")),  # row 2026-09-23 ratio 0.288 -> 28.8%
        (date(2026, 9, 24), Decimal("30")),  # row 2026-09-24 ratio 0.3 -> 30%
        (date(2026, 9, 25), Decimal("30")),  # no 09-25 row: latest <= as_of is 09-24
        (date(2026, 9, 27), Decimal("30")),  # 09-28 row is after as_of: ignored
        (date(2026, 9, 28), Decimal("34.15")),  # 0.3415 -> 34.15%
        (date(2026, 9, 21), Decimal("26.83")),  # first 'all' row
    ],
)
def test_latest_row_on_or_before_as_of(
    rsps: responses.RequestsMock, as_of: date, expected: Decimal
) -> None:
    rsps.get(URL, body=csv("uptrend_ratio_timeseries.csv"), content_type="text/csv")
    got = make().uptrend_ratio(as_of)
    assert isinstance(got, Decimal)
    assert got == expected


def test_other_worksheet(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, body=csv("uptrend_ratio_timeseries.csv"))
    # sec_technology rows: 09-21 0.3333, 09-24 0.35. as_of 09-23 -> 33.33
    assert make("sec_technology").uptrend_ratio(date(2026, 9, 23)) == Decimal("33.33")


def test_no_row_on_or_before_as_of_is_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, body=csv("uptrend_ratio_timeseries.csv"))
    assert make().uptrend_ratio(date(2026, 9, 20)) is None


def test_unknown_worksheet_is_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, body=csv("uptrend_ratio_timeseries.csv"))
    assert make("sec_nothing").uptrend_ratio(date(2026, 9, 28)) is None


def test_missing_ratio_value_is_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, body=csv("uptrend_missing_ratio.csv"))
    assert make().uptrend_ratio(date(2026, 9, 23)) is None


def test_missing_ratio_column_is_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, body=csv("uptrend_no_ratio_column.csv"))
    assert make().uptrend_ratio(date(2026, 9, 23)) is None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<html><body>404: Not Found</body></html>",
        "\x00\x01garbage\n,,,\n",
        "worksheet,date,ratio\nall,not-a-date,0.3\n",
        "worksheet,date,ratio\nall,2026-09-23,abc\n",
    ],
)
def test_unparsable_csv_is_none(rsps: responses.RequestsMock, text: str) -> None:
    rsps.get(URL, body=text)
    assert make().uptrend_ratio(date(2026, 9, 23)) is None


def test_http_failure_after_retries_is_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=503)
    sleep = SleepRecorder()
    assert make(sleep=sleep).uptrend_ratio(date(2026, 9, 23)) is None
    assert len(rsps.calls) == POLICY.max_attempts
    assert len(sleep.delays) == POLICY.max_attempts - 1


def test_404_is_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=404, body="404: Not Found")
    assert make().uptrend_ratio(date(2026, 9, 23)) is None
    assert len(rsps.calls) == 1


def test_connection_error_is_none(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, body=requests.ConnectionError("dns"))
    assert make().uptrend_ratio(date(2026, 9, 23)) is None


def test_429_then_success(rsps: responses.RequestsMock) -> None:
    rsps.get(URL, status=429, headers={"Retry-After": "3"})
    rsps.get(URL, body=csv("uptrend_ratio_timeseries.csv"))
    sleep = SleepRecorder()
    assert make(sleep=sleep).uptrend_ratio(date(2026, 9, 23)) == Decimal("28.8")
    assert sleep.delays == [3]
