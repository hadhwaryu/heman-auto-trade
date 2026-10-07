"""setup-verify-apis (SPEC §25 item 1): checks every key, the Massive plan and endpoints,
the Finnhub fields, the Alpaca paper account and the four Alpaca behaviors that decide the
execution plan (§12.3 a vs a′, OCO, PATCH of OCO legs, after-hours queuing), plus
duplicate client_order_id handling (§12.6).

The Alpaca probes place only 1-share orders far from the market and cancel them. A probe
share is bought only during market hours when no position exists, and is sold back at the
end. Paper only: the broker base URL is a constant and the paper-account guard runs first.

Results go to state/verify_report.json and the test chat. Every output is redacted.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path
from typing import Any, Literal

import pandas_market_calendars as mcal
import requests

from scanner.adapters.system_clock import SystemClock
from scanner.app.config import load_config
from scanner.ports.clock import Clock

ALPACA_PAPER_BASE = "https://paper-api.alpaca.markets"
ALPACA_DATA_BASE = "https://data.alpaca.markets"
MASSIVE_BASE = "https://api.massive.com"
FINNHUB_BASE = "https://finnhub.io/api/v1"
ANTHROPIC_BASE = "https://api.anthropic.com"
TELEGRAM_BASE = "https://api.telegram.org"
CLOUDFLARE_BASE = "https://api.cloudflare.com/client/v4"
GITHUB_BASE = "https://api.github.com"

REQUIRED_SECRETS: tuple[str, ...] = (
    "MASSIVE_API_KEY",
    "FINNHUB_API_KEY",
    "ANTHROPIC_API_KEY",
    "ALPACA_API_KEY_ID",
    "ALPACA_API_SECRET_KEY",
    "TELEGRAM_BOT_TOKEN",
    "APPROVAL_HMAC_SECRET",
    "TELEGRAM_WEBHOOK_SECRET",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_ACCOUNT_ID",
    "GH_DISPATCH_TOKEN",
)
_RANDOM_SECRETS = ("APPROVAL_HMAC_SECRET", "TELEGRAM_WEBHOOK_SECRET")
_RANDOM_SECRET_RE = re.compile(r"[A-Za-z0-9]{64}")  # SETUP Step 2: 64 letters and digits

ANSWER_KEYS = (
    "oto_stop_limit",
    "oco_on_position",
    "patch_oco_stop_leg",
    "after_hours_day_queue",
    "duplicate_client_order_id",
)
_QUEUED_STATUSES = {"accepted", "new", "pending_new"}
_CENT = Decimal("0.01")
_TIMEOUT = 30
REPORT_SCHEMA_VERSION = 1

Status = Literal["PASS", "FAIL", "SKIP"]


@dataclass(frozen=True)
class Check:
    name: str
    status: Status
    detail: str
    data: Mapping[str, Any] = field(default_factory=dict)


# --------------------------------------------------------------------------- helpers


def _ceil_cent(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_CEILING)


def _floor_cent(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_FLOOR)


def _iso_z(ts: datetime) -> str:
    return ts.astimezone(UTC).replace(tzinfo=None).isoformat() + "Z"


def _get(
    session: requests.Session, url: str, *, headers: Mapping[str, str], **kw: Any
) -> requests.Response:
    return session.get(url, headers=dict(headers), timeout=_TIMEOUT, **kw)


def _http_check(
    name: str, fn: Callable[[], requests.Response], ok: Callable[[requests.Response], Check]
) -> Check:
    """Run one HTTP call; a connection error becomes a FAIL that names only its type."""
    try:
        response = fn()
    except requests.RequestException as exc:
        return Check(name, "FAIL", f"request failed: {type(exc).__name__}")
    return ok(response)


def redact(text: str, secrets: Iterable[str]) -> str:
    """Replace every non-empty secret value with *** (longest first, until none remain)."""
    values = sorted({s for s in secrets if s}, key=len, reverse=True)
    changed = True
    while changed:
        changed = False
        for value in values:
            if value in text:
                text = text.replace(value, "***")
                changed = True
    return text


# --------------------------------------------------------------------------- secrets


def check_secrets(env: Mapping[str, str]) -> list[Check]:
    checks: list[Check] = []
    for name in REQUIRED_SECRETS:
        value = env.get(name, "")
        if not value:
            checks.append(Check(f"secret:{name}", "FAIL", "missing or empty"))
        elif name in _RANDOM_SECRETS and not _RANDOM_SECRET_RE.fullmatch(value):
            checks.append(Check(f"secret:{name}", "FAIL", "must be exactly 64 letters and digits"))
        else:
            checks.append(Check(f"secret:{name}", "PASS", "present"))
    return checks


# --------------------------------------------------------------------------- Massive


def check_massive(
    session: requests.Session, api_key: str, ref_date: date, ticker: str
) -> list[Check]:
    headers = {"Authorization": f"Bearer {api_key}"}
    endpoints: list[tuple[str, str, dict[str, str]]] = [
        ("massive:grouped_daily", f"/v2/aggs/grouped/locale/us/market/stocks/{ref_date}", {}),
        ("massive:ticker_overview", f"/v3/reference/tickers/{ticker}", {}),
        ("massive:splits", "/stocks/v1/splits", {"ticker": ticker}),
        ("massive:ticker_events", f"/vX/reference/tickers/{ticker}/events", {}),
        ("massive:float", "/stocks/vX/float", {"ticker": ticker}),
        ("massive:news", "/v2/reference/news", {"ticker": ticker, "limit": "1"}),
        ("massive:8k_text", "/stocks/filings/8-K/vX/text", {"ticker": ticker, "limit": "1"}),
        (
            "massive:8k_disclosures",
            "/stocks/filings/8-K/vX/disclosures",
            {"tickers": ticker, "limit": "1"},
        ),
        ("massive:snapshot", f"/v2/snapshot/locale/us/markets/stocks/tickers/{ticker}", {}),
    ]

    def verdict(name: str) -> Callable[[requests.Response], Check]:
        def ok(response: requests.Response) -> Check:
            if response.status_code == 200:
                return Check(name, "PASS", "HTTP 200")
            if response.status_code in (401, 403):
                return Check(
                    name,
                    "FAIL",
                    f"HTTP {response.status_code}: not authorized; check the plan tier "
                    "(Stocks Starter or higher is required)",
                    {"status": response.status_code},
                )
            return Check(
                name, "FAIL", f"HTTP {response.status_code}", {"status": response.status_code}
            )

        return ok

    checks = [
        _http_check(
            name,
            lambda path=path, params=params: _get(  # type: ignore[misc]
                session, MASSIVE_BASE + path, headers=headers, params=params
            ),
            verdict(name),
        )
        for name, path, params in endpoints
    ]
    failing = [c.name for c in checks if c.status != "PASS"]
    if failing:
        checks.append(Check("massive:plan", "FAIL", "endpoints failing: " + ", ".join(failing)))
    else:
        checks.append(Check("massive:plan", "PASS", "Stocks Starter or higher: all endpoints OK"))
    return checks


# --------------------------------------------------------------------------- Finnhub

_CALENDAR_FIELDS = (
    "symbol",
    "date",
    "hour",
    "epsActual",
    "epsEstimate",
    "revenueActual",
    "revenueEstimate",
)
_GROWTH_FIELDS = ("epsGrowthQuarterlyYoy", "revenueGrowthQuarterlyYoy")


def check_finnhub(
    session: requests.Session, api_key: str, from_date: date, to_date: date, ticker: str
) -> list[Check]:
    headers = {"X-Finnhub-Token": api_key}

    def calendar(response: requests.Response) -> Check:
        name = "finnhub:earnings_calendar"
        if response.status_code != 200:
            return Check(name, "FAIL", f"HTTP {response.status_code}")
        entries = response.json().get("earningsCalendar")
        if not isinstance(entries, list):
            return Check(name, "FAIL", "response has no earningsCalendar list")
        if not entries:
            return Check(name, "PASS", "no entries in window")
        missing = [f for f in _CALENDAR_FIELDS if f not in entries[0]]
        if missing:
            return Check(name, "FAIL", "missing fields: " + ", ".join(missing))
        return Check(name, "PASS", f"{len(entries)} entries; all fields present")

    def financials(response: requests.Response) -> Check:
        name = "finnhub:basic_financials"
        if response.status_code != 200:
            return Check(name, "FAIL", f"HTTP {response.status_code}")
        metric = response.json().get("metric") or {}
        missing = [f for f in _GROWTH_FIELDS if f not in metric]
        if missing:
            return Check(name, "FAIL", "missing fields: " + ", ".join(missing))
        return Check(name, "PASS", "growth fields present")

    return [
        _http_check(
            "finnhub:earnings_calendar",
            lambda: _get(
                session,
                FINNHUB_BASE + "/calendar/earnings",
                headers=headers,
                params={"from": from_date.isoformat(), "to": to_date.isoformat()},
            ),
            calendar,
        ),
        _http_check(
            "finnhub:basic_financials",
            lambda: _get(
                session,
                FINNHUB_BASE + "/stock/metric",
                headers=headers,
                params={"symbol": ticker, "metric": "all"},
            ),
            financials,
        ),
    ]


# --------------------------------------------------------------------------- other services


def _status_check(name: str, response: requests.Response, detail: str = "HTTP 200") -> Check:
    if response.status_code == 200:
        return Check(name, "PASS", detail)
    return Check(name, "FAIL", f"HTTP {response.status_code}", {"status": response.status_code})


def check_anthropic(session: requests.Session, api_key: str) -> list[Check]:
    headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    return [
        _http_check(
            "anthropic:key",
            lambda: _get(session, ANTHROPIC_BASE + "/v1/models", headers=headers),
            lambda r: _status_check("anthropic:key", r),
        )
    ]


def check_telegram(session: requests.Session, token: str) -> list[Check]:
    def ok(response: requests.Response) -> Check:
        if response.status_code != 200:
            return Check("telegram:bot", "FAIL", f"HTTP {response.status_code}")
        body = response.json()
        if not body.get("ok"):
            return Check("telegram:bot", "FAIL", "getMe returned ok=false")
        username = body.get("result", {}).get("username", "?")
        return Check("telegram:bot", "PASS", f"bot @{username}")

    return [
        _http_check(
            "telegram:bot",
            lambda: _get(session, f"{TELEGRAM_BASE}/bot{token}/getMe", headers={}),
            ok,
        )
    ]


def send_telegram(session: requests.Session, token: str, chat_id: str, text: str) -> None:
    try:
        response = session.post(
            f"{TELEGRAM_BASE}/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=_TIMEOUT,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"telegram sendMessage failed: {type(exc).__name__}") from None
    if response.status_code != 200:
        raise RuntimeError(f"telegram sendMessage failed: HTTP {response.status_code}")


def check_cloudflare(session: requests.Session, token: str, account_id: str) -> list[Check]:
    headers = {"Authorization": f"Bearer {token}"}

    def token_ok(response: requests.Response) -> Check:
        if response.status_code != 200:
            return Check("cloudflare:token", "FAIL", f"HTTP {response.status_code}")
        status = response.json().get("result", {}).get("status")
        if status != "active":
            return Check("cloudflare:token", "FAIL", f"token status is {status}")
        return Check("cloudflare:token", "PASS", "token active")

    return [
        _http_check(
            "cloudflare:token",
            lambda: _get(session, CLOUDFLARE_BASE + "/user/tokens/verify", headers=headers),
            token_ok,
        ),
        _http_check(
            "cloudflare:workers",
            lambda: _get(
                session,
                f"{CLOUDFLARE_BASE}/accounts/{account_id}/workers/scripts",
                headers=headers,
            ),
            lambda r: _status_check("cloudflare:workers", r, "Workers API reachable"),
        ),
    ]


def check_github(session: requests.Session, token: str, repo: str) -> list[Check]:
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    return [
        _http_check(
            "github:dispatch_token",
            lambda: _get(session, f"{GITHUB_BASE}/repos/{repo}", headers=headers),
            lambda r: _status_check("github:dispatch_token", r, "repo readable"),
        )
    ]


# --------------------------------------------------------------------------- Alpaca


class _Alpaca:
    """Minimal paper-only HTTP helper for the probes. The base URL is a constant."""

    def __init__(self, session: requests.Session, key_id: str, secret: str) -> None:
        self._session = session
        self._headers = {"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret}

    def request(
        self, method: str, path: str, *, json_body: Any = None, params: Any = None
    ) -> requests.Response:
        return self._session.request(
            method,
            ALPACA_PAPER_BASE + path,
            headers=self._headers,
            json=json_body,
            params=params,
            timeout=_TIMEOUT,
        )

    def last_price(self, symbol: str) -> Decimal:
        response = self._session.get(
            f"{ALPACA_DATA_BASE}/v2/stocks/{symbol}/trades/latest",
            headers=self._headers,
            params={"feed": "iex"},
            timeout=_TIMEOUT,
        )
        if response.status_code != 200:
            raise RuntimeError(f"latest trade: HTTP {response.status_code}")
        return Decimal(str(response.json()["trade"]["p"]))


@dataclass
class _Probe:
    """What the probes left at the broker; cleanup undoes all of it, even after an error."""

    api: _Alpaca
    symbol: str
    prefix: str
    sleep: Callable[[float], None]
    wait_seconds: int
    open_orders: list[str] = field(default_factory=list)
    bought: bool = False

    def place(self, body: Mapping[str, Any]) -> requests.Response:
        response = self.api.request("POST", "/v2/orders", json_body=dict(body))
        if response.status_code == 200:
            self.open_orders.append(str(response.json()["id"]))
        return response

    def cancel(self, order_id: str) -> bool:
        response = self.api.request("DELETE", f"/v2/orders/{order_id}")
        if response.status_code in (200, 204):
            self.open_orders.remove(order_id)
            return True
        return False

    def _sell_back(self) -> int:
        """Sell the probe share. Alpaca cancels OCO legs asynchronously, so the shares can
        still be held for a moment: retry once a second within the wait budget."""
        status = 0
        for attempt in range(max(self.wait_seconds, 1)):
            if attempt:
                self.sleep(1)
            status = self.api.request(
                "POST",
                "/v2/orders",
                json_body={
                    "symbol": self.symbol,
                    "qty": "1",
                    "side": "sell",
                    "type": "market",
                    "time_in_force": "day",
                    "client_order_id": f"{self.prefix}-sell",
                },
            ).status_code
            if status == 200:
                break
        return status

    def cleanup(self) -> list[Check]:
        problems = [oid for oid in list(self.open_orders) if not self.cancel(oid)]
        if self.bought:
            status = self._sell_back()
            if status != 200:
                problems.append(f"probe share not sold (HTTP {status})")
        if problems:
            return [
                Check(
                    "alpaca:cleanup",
                    "FAIL",
                    "probe leftovers need manual cleanup: " + ", ".join(problems),
                )
            ]
        return []


def _message(response: requests.Response) -> str:
    try:
        return str(response.json().get("message", ""))
    except ValueError:
        return ""


def check_alpaca(
    session: requests.Session,
    key_id: str,
    secret: str,
    symbol: str,
    far_mult: Decimal,
    run_id: str,
    clock: Clock,
    sleep: Callable[[float], None],
    fill_wait_seconds: int,
) -> tuple[list[Check], dict[str, Any]]:
    del clock  # timing comes from the broker clock (SPEC §2.1); kept for the port contract
    api = _Alpaca(session, key_id, secret)
    answers: dict[str, Any] = dict.fromkeys(ANSWER_KEYS)
    checks: list[Check] = []

    # 1. Paper-account guard: nothing else runs unless this is an active paper account.
    account = api.request("GET", "/v2/account")
    if account.status_code != 200:
        checks.append(
            Check("alpaca:paper_account", "FAIL", f"HTTP {account.status_code}; no orders sent")
        )
        return checks, answers
    body = account.json()
    number = str(body.get("account_number", ""))
    if not number.startswith("PA") or body.get("status") != "ACTIVE":
        checks.append(
            Check(
                "alpaca:paper_account",
                "FAIL",
                "not an active paper account; refusing to continue (no orders sent)",
            )
        )
        return checks, answers
    checks.append(Check("alpaca:paper_account", "PASS", "active paper account"))

    probe = _Probe(api, symbol, f"ms-verify-{run_id}", sleep, fill_wait_seconds)
    try:
        _run_probes(probe, far_mult, sleep, fill_wait_seconds, checks, answers)
    except Exception as exc:
        checks.append(Check("alpaca:error", "FAIL", f"{type(exc).__name__}: {exc}"))
    finally:
        checks.extend(probe.cleanup())
    return checks, answers


def _run_probes(
    probe: _Probe,
    far_mult: Decimal,
    sleep: Callable[[float], None],
    fill_wait_seconds: int,
    checks: list[Check],
    answers: dict[str, Any],
) -> None:
    api, symbol, prefix = probe.api, probe.symbol, probe.prefix

    # 2-3. Broker clock and a price to stay far from.
    clock_response = api.request("GET", "/v2/clock")
    if clock_response.status_code != 200:
        raise RuntimeError(f"broker clock: HTTP {clock_response.status_code}")
    is_open = bool(clock_response.json().get("is_open"))
    price = api.last_price(symbol)
    far_up = _ceil_cent(price * far_mult)
    far_down = _floor_cent(price / far_mult)

    # 4. Is a stop_limit entry accepted inside order_class=oto? (§12.3 a vs a′)
    oto = probe.place(
        {
            "symbol": symbol,
            "qty": "1",
            "side": "buy",
            "type": "stop_limit",
            "time_in_force": "day",
            "stop_price": str(far_up),
            "limit_price": str(far_up + _CENT),
            "order_class": "oto",
            "stop_loss": {"stop_price": str(far_down)},
            "client_order_id": f"{prefix}-oto",
        }
    )
    if oto.status_code == 200:
        answers["oto_stop_limit"] = True
        checks.append(Check("alpaca:oto_stop_limit", "PASS", "accepted: use plan step a"))
        probe.cancel(oto.json()["id"])
    elif oto.status_code == 422:
        answers["oto_stop_limit"] = False
        checks.append(
            Check(
                "alpaca:oto_stop_limit",
                "PASS",
                f"rejected ({_message(oto)}): the §12.3 a′ fallback is needed",
            )
        )
    else:
        checks.append(Check("alpaca:oto_stop_limit", "FAIL", f"HTTP {oto.status_code}"))

    # 5. Duplicate client_order_id (§12.6).
    dup_body = {
        "symbol": symbol,
        "qty": "1",
        "side": "buy",
        "type": "limit",
        "time_in_force": "day",
        "limit_price": str(far_down),
        "client_order_id": f"{prefix}-dup",
    }
    first = probe.place(dup_body)
    if first.status_code != 200:
        raise RuntimeError(f"probe limit order: HTTP {first.status_code}")
    order_a = first.json()
    second = api.request("POST", "/v2/orders", json_body=dup_body)
    if second.status_code == 422:
        answers["duplicate_client_order_id"] = "rejected_422"
    elif second.status_code == 200 and second.json().get("id") == order_a["id"]:
        answers["duplicate_client_order_id"] = "returned_existing"
    elif second.status_code == 200:
        answers["duplicate_client_order_id"] = "created_duplicate"
        probe.open_orders.append(str(second.json()["id"]))
    if answers["duplicate_client_order_id"] is None:
        checks.append(
            Check("alpaca:duplicate_client_order_id", "FAIL", f"HTTP {second.status_code}")
        )
    else:
        checks.append(
            Check(
                "alpaca:duplicate_client_order_id",
                "PASS",
                str(answers["duplicate_client_order_id"]),
                {"status": second.status_code, "message": _message(second)},
            )
        )

    # 6. After-hours tif=day queuing.
    if is_open:
        checks.append(
            Check("alpaca:after_hours_queue", "SKIP", "market open; rerun outside market hours")
        )
    else:
        status = str(order_a.get("status"))
        answers["after_hours_day_queue"] = status in _QUEUED_STATUSES
        checks.append(Check("alpaca:after_hours_queue", "PASS", f"order status {status}"))
    for order_id in list(probe.open_orders):
        probe.cancel(order_id)

    # 7-10. OCO on a position, then PATCH its stop leg.
    checks.extend(_probe_oco(probe, far_up, far_down, is_open, sleep, fill_wait_seconds, answers))


def _probe_oco(
    probe: _Probe,
    far_up: Decimal,
    far_down: Decimal,
    is_open: bool,
    sleep: Callable[[float], None],
    fill_wait_seconds: int,
    answers: dict[str, Any],
) -> list[Check]:
    api, symbol, prefix = probe.api, probe.symbol, probe.prefix
    position = api.request("GET", f"/v2/positions/{symbol}")
    if position.status_code == 200:
        free = Decimal(str(position.json().get("qty_available", "0")))
        if free < 1:
            # Every existing share is held by working orders; an OCO would be rejected for
            # quantity, which says nothing about OCO support.
            detail = "existing position has no free shares (held by working orders)"
            return [
                Check("alpaca:oco_on_position", "SKIP", detail),
                Check("alpaca:patch_oco_stop_leg", "SKIP", detail),
            ]
    elif not is_open:
        detail = "needs an open market to hold a position"
        return [
            Check("alpaca:oco_on_position", "SKIP", detail),
            Check("alpaca:patch_oco_stop_leg", "SKIP", detail),
        ]
    else:
        buy = probe.place(
            {
                "symbol": symbol,
                "qty": "1",
                "side": "buy",
                "type": "market",
                "time_in_force": "day",
                "client_order_id": f"{prefix}-buy",
            }
        )
        if buy.status_code != 200:
            raise RuntimeError(f"probe buy: HTTP {buy.status_code}")
        buy_id = str(buy.json()["id"])
        filled = False
        for attempt in range(fill_wait_seconds):
            if attempt:
                sleep(1)
            if api.request("GET", f"/v2/orders/{buy_id}").json().get("status") == "filled":
                filled = True
                break
        if not filled:
            probe.cancel(buy_id)
            detail = "probe buy did not fill"
            return [
                Check("alpaca:oco_on_position", "FAIL", detail),
                Check("alpaca:patch_oco_stop_leg", "FAIL", detail),
            ]
        probe.open_orders.remove(buy_id)
        probe.bought = True

    checks: list[Check] = []
    oco = probe.place(
        {
            "symbol": symbol,
            "qty": "1",
            "side": "sell",
            "type": "limit",
            "time_in_force": "day",
            "order_class": "oco",
            "take_profit": {"limit_price": str(far_up)},
            "stop_loss": {"stop_price": str(far_down)},
            "client_order_id": f"{prefix}-oco",
        }
    )
    oco_id: str | None = None
    if oco.status_code == 200:
        oco_id = str(oco.json()["id"])
        answers["oco_on_position"] = True
        checks.append(Check("alpaca:oco_on_position", "PASS", "accepted"))
    elif oco.status_code == 422:
        answers["oco_on_position"] = False
        checks.append(Check("alpaca:oco_on_position", "PASS", f"rejected ({_message(oco)})"))
    else:
        checks.append(Check("alpaca:oco_on_position", "FAIL", f"HTTP {oco.status_code}"))

    if oco_id is None:
        checks.append(Check("alpaca:patch_oco_stop_leg", "SKIP", "no OCO to patch"))
        return checks
    nested = api.request("GET", f"/v2/orders/{oco_id}", params={"nested": "true"}).json()
    stop_legs = [leg for leg in nested.get("legs") or [] if leg.get("type") == "stop"]
    if not stop_legs:
        checks.append(Check("alpaca:patch_oco_stop_leg", "FAIL", "OCO has no stop leg"))
    else:
        patch = api.request(
            "PATCH",
            f"/v2/orders/{stop_legs[0]['id']}",
            json_body={"stop_price": str(far_down + _CENT)},
        )
        if patch.status_code == 200:
            answers["patch_oco_stop_leg"] = True
            checks.append(Check("alpaca:patch_oco_stop_leg", "PASS", "stop leg replaced"))
        elif patch.status_code == 422:
            answers["patch_oco_stop_leg"] = False
            checks.append(
                Check("alpaca:patch_oco_stop_leg", "PASS", f"rejected ({_message(patch)})")
            )
        else:
            checks.append(Check("alpaca:patch_oco_stop_leg", "FAIL", f"HTTP {patch.status_code}"))
    probe.cancel(oco_id)
    return checks


# --------------------------------------------------------------------------- report


def build_report(
    checks: Sequence[Check], answers: Mapping[str, Any], generated_at: datetime
) -> dict[str, Any]:
    statuses = [c.status for c in checks]
    return {
        "schema_version": REPORT_SCHEMA_VERSION,
        "generated_at": _iso_z(generated_at),
        "ok": "FAIL" not in statuses,
        "summary": {s: statuses.count(s) for s in ("PASS", "FAIL", "SKIP")},
        "checks": [
            {"name": c.name, "status": c.status, "detail": c.detail, "data": dict(c.data)}
            for c in checks
        ],
        "alpaca_answers": dict(answers),
    }


def _answer_text(value: Any) -> str:
    if value is True:
        return "yes"
    if value is False:
        return "no"
    if value is None:
        return "n/a"
    return str(value)


def render_summary(report: Mapping[str, Any]) -> str:
    summary = report["summary"]
    lines = [
        f"verify_apis: {summary['PASS']} pass · {summary['FAIL']} fail · {summary['SKIP']} skip"
    ]
    for check in report["checks"]:
        if check["status"] != "PASS":
            lines.append(f"{check['status']} {check['name']}: {check['detail']}")
    for key, value in report["alpaca_answers"].items():
        lines.append(f"{key}: {_answer_text(value)}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- main


def _previous_session(today: date) -> date:
    schedule = mcal.get_calendar("XNYS").schedule(
        start_date=today - timedelta(days=10), end_date=today - timedelta(days=1)
    )
    return date.fromisoformat(str(schedule.index[-1].date()))


def _section(name: str, run: Callable[[], list[Check]]) -> list[Check]:
    try:
        return run()
    except Exception as exc:
        return [Check(f"{name}:error", "FAIL", f"{type(exc).__name__}: {exc}")]


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    session: requests.Session | None = None,
    clock: Clock | None = None,
    sleep: Callable[[float], None] | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="SPEC §25 setup-verify-apis")
    parser.add_argument("--out", type=Path, default=Path("state/verify_report.json"))
    args = parser.parse_args(argv)

    env = dict(os.environ if env is None else env)
    session = requests.Session() if session is None else session
    clock = SystemClock() if clock is None else clock
    if sleep is None:
        import time

        sleep = time.sleep

    setup = load_config()["setup"]
    symbol = str(setup["verify_probe_symbol"])
    ticker = str(setup["verify_reference_ticker"])
    far_mult = Decimal(str(setup["verify_far_mult"]))
    fill_wait = int(setup["verify_fill_wait_seconds"])

    now = clock.now()
    today = now.astimezone(UTC).date()
    run_id = f"{now.astimezone(UTC):%Y%m%d%H%M%S}"

    def has(*names: str) -> bool:
        return all(env.get(n) for n in names)

    checks = check_secrets(env)
    answers: dict[str, Any] = dict.fromkeys(ANSWER_KEYS)
    if has("MASSIVE_API_KEY"):
        checks += _section(
            "massive",
            lambda: check_massive(session, env["MASSIVE_API_KEY"], _previous_session(today),
                                  ticker),
        )  # fmt: skip
    if has("FINNHUB_API_KEY"):
        checks += _section(
            "finnhub",
            lambda: check_finnhub(session, env["FINNHUB_API_KEY"], today - timedelta(days=7),
                                  today + timedelta(days=7), ticker),
        )  # fmt: skip
    if has("ANTHROPIC_API_KEY"):
        checks += _section("anthropic", lambda: check_anthropic(session, env["ANTHROPIC_API_KEY"]))
    if has("TELEGRAM_BOT_TOKEN"):
        checks += _section("telegram", lambda: check_telegram(session, env["TELEGRAM_BOT_TOKEN"]))
    if has("CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID"):
        checks += _section(
            "cloudflare",
            lambda: check_cloudflare(session, env["CLOUDFLARE_API_TOKEN"],
                                     env["CLOUDFLARE_ACCOUNT_ID"]),
        )  # fmt: skip
    if has("GH_DISPATCH_TOKEN"):
        repo = env.get("GITHUB_REPOSITORY", "")
        if repo:
            checks += _section(
                "github", lambda: check_github(session, env["GH_DISPATCH_TOKEN"], repo)
            )
        else:
            checks.append(Check("github:dispatch_token", "SKIP", "GITHUB_REPOSITORY not set"))
    if has("ALPACA_API_KEY_ID", "ALPACA_API_SECRET_KEY"):

        def alpaca() -> list[Check]:
            alpaca_checks, alpaca_answers = check_alpaca(
                session, env["ALPACA_API_KEY_ID"], env["ALPACA_API_SECRET_KEY"], symbol,
                far_mult, run_id, clock, sleep, fill_wait,
            )  # fmt: skip
            answers.update(alpaca_answers)
            return alpaca_checks

        checks += _section("alpaca", alpaca)

    secrets = [env.get(name, "") for name in REQUIRED_SECRETS]
    report = json.loads(redact(json.dumps(build_report(checks, answers, now)), secrets))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    summary = redact(render_summary(report), secrets)
    chat_id = env.get("TELEGRAM_TEST_CHAT_ID", "")
    if chat_id and has("TELEGRAM_BOT_TOKEN"):
        try:
            send_telegram(session, env["TELEGRAM_BOT_TOKEN"], chat_id, summary)
        except Exception as exc:
            print(redact(f"could not post to the test chat: {exc}", secrets))
    else:
        print("TELEGRAM_TEST_CHAT_ID not set; summary printed only")
    print(summary)
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
