"""verify_apis: Massive, Finnhub, Anthropic, Telegram, Cloudflare and GitHub checks (SPEC §25.1).

Recorded-shape bodies are inline; every call is matched on URL, query and auth header.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import date

import pytest
import requests
import responses
from responses import matchers

from scanner.app.setup.verify_apis import (
    ANTHROPIC_BASE,
    CLOUDFLARE_BASE,
    FINNHUB_BASE,
    GITHUB_BASE,
    MASSIVE_BASE,
    TELEGRAM_BASE,
    check_anthropic,
    check_cloudflare,
    check_finnhub,
    check_github,
    check_massive,
    check_telegram,
    send_telegram,
)

MASSIVE_KEY = "msvFakeKey000111222333"
FINNHUB_KEY = "fhFakeKey444555666777"
ANTHROPIC_KEY = "sk-ant-fake-888999000"
TG_TOKEN = "123456789:AAFakeTelegramToken_abcdefghij"
CF_TOKEN = "cfFakeToken1234567890abcdef"
CF_ACCOUNT = "0123456789abcdef0123456789abcdef"
GH_TOKEN = "github_pat_FAKE0000000000000000"
REPO = "hadhwaryu/heman_scan_auto"
REF = date(2026, 9, 25)


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


def test_base_urls() -> None:
    assert MASSIVE_BASE == "https://api.massive.com"
    assert FINNHUB_BASE == "https://finnhub.io/api/v1"
    assert ANTHROPIC_BASE == "https://api.anthropic.com"
    assert TELEGRAM_BASE == "https://api.telegram.org"
    assert CLOUDFLARE_BASE == "https://api.cloudflare.com/client/v4"
    assert GITHUB_BASE == "https://api.github.com"


# =========================================================================== Massive

# (check name, path, required query params)
MASSIVE_ENDPOINTS: list[tuple[str, str, dict[str, str]]] = [
    ("massive:grouped_daily", "/v2/aggs/grouped/locale/us/market/stocks/2026-09-25", {}),
    ("massive:ticker_overview", "/v3/reference/tickers/AAPL", {}),
    ("massive:splits", "/stocks/v1/splits", {"ticker": "AAPL"}),
    ("massive:ticker_events", "/vX/reference/tickers/AAPL/events", {}),
    ("massive:float", "/stocks/vX/float", {"ticker": "AAPL"}),
    ("massive:news", "/v2/reference/news", {"ticker": "AAPL"}),
    ("massive:8k_text", "/stocks/filings/8-K/vX/text", {"ticker": "AAPL"}),
    ("massive:8k_disclosures", "/stocks/filings/8-K/vX/disclosures", {"tickers": "AAPL"}),
    ("massive:snapshot", "/v2/snapshot/locale/us/markets/stocks/tickers/AAPL", {}),
]
MASSIVE_NAMES = [name for name, _, _ in MASSIVE_ENDPOINTS]


def _massive(
    rsps: responses.RequestsMock, overrides: dict[str, int | Exception] | None = None
) -> None:
    overrides = overrides or {}
    for name, path, query in MASSIVE_ENDPOINTS:
        match = [matchers.header_matcher({"Authorization": f"Bearer {MASSIVE_KEY}"})]
        if query:
            match.append(matchers.query_param_matcher(query, strict_match=False))
        outcome = overrides.get(name, 200)
        if isinstance(outcome, Exception):
            rsps.get(MASSIVE_BASE + path, body=outcome, match=match)
        elif outcome == 200:
            rsps.get(
                MASSIVE_BASE + path,
                json={"status": "OK", "request_id": "6a7e4", "results": []},
                match=match,
            )
        else:
            rsps.get(
                MASSIVE_BASE + path,
                status=outcome,
                json={
                    "status": "NOT_AUTHORIZED",
                    "request_id": "6a7e5",
                    "message": "You are not entitled to this data. Please upgrade your plan.",
                },
                match=match,
            )


def _by_name(checks: list) -> dict:
    return {c.name: c for c in checks}


def test_massive_all_endpoints_pass_and_plan_is_starter(rsps: responses.RequestsMock) -> None:
    _massive(rsps)
    checks = check_massive(requests.Session(), MASSIVE_KEY, REF, "AAPL")
    assert [c.name for c in checks] == [*MASSIVE_NAMES, "massive:plan"]
    assert all(c.status == "PASS" for c in checks)
    assert "Stocks Starter or higher" in _by_name(checks)["massive:plan"].detail
    # one GET per endpoint, key only in the header
    assert len(rsps.calls) == 9
    for call in rsps.calls:
        assert call.request.method == "GET"
        assert MASSIVE_KEY not in call.request.url


@pytest.mark.parametrize("status", [401, 403])
def test_massive_auth_error_names_plan_tier(rsps: responses.RequestsMock, status: int) -> None:
    _massive(rsps, {"massive:float": status})
    by = _by_name(check_massive(requests.Session(), MASSIVE_KEY, REF, "AAPL"))
    assert by["massive:float"].status == "FAIL"
    assert "plan" in by["massive:float"].detail.lower()
    assert by["massive:plan"].status == "FAIL"
    assert "massive:float" in by["massive:plan"].detail
    for name in MASSIVE_NAMES:
        if name != "massive:float":
            assert by[name].status == "PASS"


def test_massive_other_status_reports_status(rsps: responses.RequestsMock) -> None:
    _massive(rsps, {"massive:news": 500, "massive:8k_text": 404})
    by = _by_name(check_massive(requests.Session(), MASSIVE_KEY, REF, "AAPL"))
    assert by["massive:news"].status == "FAIL"
    assert "500" in by["massive:news"].detail
    assert by["massive:8k_text"].status == "FAIL"
    assert "404" in by["massive:8k_text"].detail
    assert by["massive:plan"].status == "FAIL"
    assert "massive:news" in by["massive:plan"].detail
    assert "massive:8k_text" in by["massive:plan"].detail


def test_massive_connection_error_fails_that_endpoint(rsps: responses.RequestsMock) -> None:
    _massive(rsps, {"massive:snapshot": requests.ConnectionError("connection reset")})
    by = _by_name(check_massive(requests.Session(), MASSIVE_KEY, REF, "AAPL"))
    assert by["massive:snapshot"].status == "FAIL"
    assert by["massive:plan"].status == "FAIL"
    assert by["massive:grouped_daily"].status == "PASS"


# =========================================================================== Finnhub

CAL_ENTRY = {
    "date": "2026-09-24",
    "epsActual": 1.21,
    "epsEstimate": 1.05,
    "hour": "amc",
    "quarter": 3,
    "revenueActual": 1250000000,
    "revenueEstimate": 1180000000,
    "symbol": "QNEG",
    "year": 2026,
}
METRIC_BODY = {
    "metric": {
        "epsGrowthQuarterlyYoy": 112.4,
        "revenueGrowthQuarterlyYoy": 31.7,
        "52WeekHigh": 260.1,
    },
    "metricType": "all",
    "series": {},
    "symbol": "AAPL",
}


def _finnhub(
    rsps: responses.RequestsMock,
    calendar: dict | None = None,
    metric: dict | None = None,
    cal_status: int = 200,
    metric_status: int = 200,
) -> None:
    auth = matchers.header_matcher({"X-Finnhub-Token": FINNHUB_KEY})
    rsps.get(
        FINNHUB_BASE + "/calendar/earnings",
        status=cal_status,
        json=calendar if calendar is not None else {"earningsCalendar": [CAL_ENTRY]},
        match=[
            auth,
            matchers.query_param_matcher(
                {"from": "2026-09-22", "to": "2026-09-26"}, strict_match=False
            ),
        ],
    )
    rsps.get(
        FINNHUB_BASE + "/stock/metric",
        status=metric_status,
        json=metric if metric is not None else METRIC_BODY,
        match=[
            auth,
            matchers.query_param_matcher({"symbol": "AAPL", "metric": "all"}, strict_match=False),
        ],
    )


def _finnhub_run() -> dict:
    return _by_name(
        check_finnhub(requests.Session(), FINNHUB_KEY, date(2026, 9, 22), date(2026, 9, 26), "AAPL")
    )


def test_finnhub_fields_present_pass(rsps: responses.RequestsMock) -> None:
    _finnhub(rsps)
    by = _finnhub_run()
    assert set(by) == {"finnhub:earnings_calendar", "finnhub:basic_financials"}
    assert by["finnhub:earnings_calendar"].status == "PASS"
    assert by["finnhub:basic_financials"].status == "PASS"
    for call in rsps.calls:
        assert FINNHUB_KEY not in call.request.url
        assert "token=" not in call.request.url


def test_finnhub_missing_calendar_fields_named(rsps: responses.RequestsMock) -> None:
    entry = {k: v for k, v in CAL_ENTRY.items() if k not in {"hour", "revenueEstimate"}}
    _finnhub(rsps, calendar={"earningsCalendar": [entry]})
    check = _finnhub_run()["finnhub:earnings_calendar"]
    assert check.status == "FAIL"
    assert "hour" in check.detail
    assert "revenueEstimate" in check.detail


@pytest.mark.parametrize(
    "field", ["symbol", "date", "hour", "epsActual", "epsEstimate", "revenueActual",
              "revenueEstimate"],
)  # fmt: skip
def test_finnhub_each_calendar_field_required(rsps: responses.RequestsMock, field: str) -> None:
    entry = {k: v for k, v in CAL_ENTRY.items() if k != field}
    _finnhub(rsps, calendar={"earningsCalendar": [entry]})
    check = _finnhub_run()["finnhub:earnings_calendar"]
    assert check.status == "FAIL"
    assert field in check.detail


def test_finnhub_null_values_still_count_as_present(rsps: responses.RequestsMock) -> None:
    # Upcoming reports carry null actuals; the field exists, so the check passes.
    entry = {**CAL_ENTRY, "epsActual": None, "revenueActual": None}
    _finnhub(rsps, calendar={"earningsCalendar": [entry]})
    assert _finnhub_run()["finnhub:earnings_calendar"].status == "PASS"


def test_finnhub_empty_calendar_passes_with_note(rsps: responses.RequestsMock) -> None:
    _finnhub(rsps, calendar={"earningsCalendar": []})
    check = _finnhub_run()["finnhub:earnings_calendar"]
    assert check.status == "PASS"
    assert "no entries in window" in check.detail


@pytest.mark.parametrize("missing", ["epsGrowthQuarterlyYoy", "revenueGrowthQuarterlyYoy"])
def test_finnhub_missing_growth_metric_named(rsps: responses.RequestsMock, missing: str) -> None:
    metric = {**METRIC_BODY, "metric": {k: v for k, v in METRIC_BODY["metric"].items()
                                        if k != missing}}  # fmt: skip
    _finnhub(rsps, metric=metric)
    check = _finnhub_run()["finnhub:basic_financials"]
    assert check.status == "FAIL"
    assert missing in check.detail


def test_finnhub_http_errors_fail(rsps: responses.RequestsMock) -> None:
    _finnhub(rsps, calendar={"error": "Invalid API key"}, cal_status=401,
             metric={"error": "Invalid API key"}, metric_status=401)  # fmt: skip
    by = _finnhub_run()
    assert by["finnhub:earnings_calendar"].status == "FAIL"
    assert by["finnhub:basic_financials"].status == "FAIL"


# =========================================================================== Anthropic


def test_anthropic_key_ok(rsps: responses.RequestsMock) -> None:
    rsps.get(
        ANTHROPIC_BASE + "/v1/models",
        json={"data": [{"id": "claude-x", "type": "model"}], "has_more": False},
        match=[
            matchers.header_matcher({"x-api-key": ANTHROPIC_KEY, "anthropic-version": "2023-06-01"})
        ],
    )
    checks = check_anthropic(requests.Session(), ANTHROPIC_KEY)
    assert [(c.name, c.status) for c in checks] == [("anthropic:key", "PASS")]


@pytest.mark.parametrize("status", [401, 403, 500])
def test_anthropic_key_bad(rsps: responses.RequestsMock, status: int) -> None:
    rsps.get(
        ANTHROPIC_BASE + "/v1/models",
        status=status,
        json={"type": "error", "error": {"type": "authentication_error",
                                         "message": "invalid x-api-key"}},
    )  # fmt: skip
    checks = check_anthropic(requests.Session(), ANTHROPIC_KEY)
    assert [(c.name, c.status) for c in checks] == [("anthropic:key", "FAIL")]
    assert ANTHROPIC_KEY not in checks[0].detail


# =========================================================================== Telegram


def test_telegram_get_me_ok(rsps: responses.RequestsMock) -> None:
    rsps.get(
        f"{TELEGRAM_BASE}/bot{TG_TOKEN}/getMe",
        json={
            "ok": True,
            "result": {"id": 123456789, "is_bot": True, "first_name": "Scanner",
                       "username": "heman_scan_bot"},
        },
    )  # fmt: skip
    checks = check_telegram(requests.Session(), TG_TOKEN)
    assert [(c.name, c.status) for c in checks] == [("telegram:bot", "PASS")]
    assert "heman_scan_bot" in checks[0].detail
    assert TG_TOKEN not in checks[0].detail


def test_telegram_unauthorized(rsps: responses.RequestsMock) -> None:
    rsps.get(
        f"{TELEGRAM_BASE}/bot{TG_TOKEN}/getMe",
        status=401,
        json={"ok": False, "error_code": 401, "description": "Unauthorized"},
    )
    checks = check_telegram(requests.Session(), TG_TOKEN)
    assert [(c.name, c.status) for c in checks] == [("telegram:bot", "FAIL")]
    assert TG_TOKEN not in checks[0].detail


def test_telegram_ok_false_fails(rsps: responses.RequestsMock) -> None:
    rsps.get(f"{TELEGRAM_BASE}/bot{TG_TOKEN}/getMe", json={"ok": False, "description": "x"})
    assert check_telegram(requests.Session(), TG_TOKEN)[0].status == "FAIL"


def test_telegram_connection_error_never_leaks_token(rsps: responses.RequestsMock) -> None:
    # requests puts the full URL (which contains the token) into connection errors.
    rsps.get(
        f"{TELEGRAM_BASE}/bot{TG_TOKEN}/getMe",
        body=requests.ConnectionError(
            f"HTTPSConnectionPool: Max retries exceeded with url: /bot{TG_TOKEN}/getMe"
        ),
    )
    checks = check_telegram(requests.Session(), TG_TOKEN)
    assert checks[0].status == "FAIL"
    assert TG_TOKEN not in checks[0].detail
    assert TG_TOKEN not in json.dumps(dict(checks[0].data), default=str)


def test_send_telegram_posts_chat_and_text(rsps: responses.RequestsMock) -> None:
    rsps.post(
        f"{TELEGRAM_BASE}/bot{TG_TOKEN}/sendMessage",
        json={"ok": True, "result": {"message_id": 7}},
        match=[matchers.json_params_matcher({"chat_id": "-1001234567890", "text": "hello"},
                                            strict_match=False)],
    )  # fmt: skip
    send_telegram(requests.Session(), TG_TOKEN, "-1001234567890", "hello")
    assert len(rsps.calls) == 1


def test_send_telegram_raises_without_leaking_token(rsps: responses.RequestsMock) -> None:
    rsps.post(
        f"{TELEGRAM_BASE}/bot{TG_TOKEN}/sendMessage",
        status=400,
        json={"ok": False, "error_code": 400, "description": "Bad Request: chat not found"},
    )
    with pytest.raises(Exception) as excinfo:
        send_telegram(requests.Session(), TG_TOKEN, "-1", "hello")
    assert TG_TOKEN not in str(excinfo.value)
    assert TG_TOKEN not in repr(excinfo.value.args)


# =========================================================================== Cloudflare


def _cf(rsps: responses.RequestsMock, verify_status: str = "active", verify_http: int = 200,
        workers_http: int = 200) -> None:  # fmt: skip
    bearer = matchers.header_matcher({"Authorization": f"Bearer {CF_TOKEN}"})
    rsps.get(
        CLOUDFLARE_BASE + "/user/tokens/verify",
        status=verify_http,
        json={"result": {"id": "f267e341", "status": verify_status}, "success": True,
              "errors": [], "messages": [{"code": 10000, "message": "This API Token is valid"}]},
        match=[bearer],
    )  # fmt: skip
    rsps.get(
        f"{CLOUDFLARE_BASE}/accounts/{CF_ACCOUNT}/workers/scripts",
        status=workers_http,
        json={"result": [], "success": workers_http == 200, "errors": [], "messages": []},
        match=[bearer],
    )


def test_cloudflare_ok(rsps: responses.RequestsMock) -> None:
    _cf(rsps)
    by = _by_name(check_cloudflare(requests.Session(), CF_TOKEN, CF_ACCOUNT))
    assert by["cloudflare:token"].status == "PASS"
    assert by["cloudflare:workers"].status == "PASS"


@pytest.mark.parametrize("status", ["disabled", "expired"])
def test_cloudflare_inactive_token_fails(rsps: responses.RequestsMock, status: str) -> None:
    _cf(rsps, verify_status=status)
    by = _by_name(check_cloudflare(requests.Session(), CF_TOKEN, CF_ACCOUNT))
    assert by["cloudflare:token"].status == "FAIL"


def test_cloudflare_http_errors_fail(rsps: responses.RequestsMock) -> None:
    _cf(rsps, verify_http=401, workers_http=403)
    by = _by_name(check_cloudflare(requests.Session(), CF_TOKEN, CF_ACCOUNT))
    assert by["cloudflare:token"].status == "FAIL"
    assert by["cloudflare:workers"].status == "FAIL"
    for c in by.values():
        assert CF_TOKEN not in c.detail


# =========================================================================== GitHub


def test_github_dispatch_token_ok(rsps: responses.RequestsMock) -> None:
    rsps.get(
        f"{GITHUB_BASE}/repos/{REPO}",
        json={"id": 1, "full_name": REPO, "private": True},
        match=[matchers.header_matcher({"Authorization": f"Bearer {GH_TOKEN}"})],
    )
    checks = check_github(requests.Session(), GH_TOKEN, REPO)
    assert [(c.name, c.status) for c in checks] == [("github:dispatch_token", "PASS")]


@pytest.mark.parametrize("status", [401, 403, 404])
def test_github_dispatch_token_bad(rsps: responses.RequestsMock, status: int) -> None:
    rsps.get(
        f"{GITHUB_BASE}/repos/{REPO}",
        status=status,
        json={"message": "Bad credentials", "documentation_url": "https://docs.github.com"},
    )
    checks = check_github(requests.Session(), GH_TOKEN, REPO)
    assert [(c.name, c.status) for c in checks] == [("github:dispatch_token", "FAIL")]
    assert GH_TOKEN not in checks[0].detail
