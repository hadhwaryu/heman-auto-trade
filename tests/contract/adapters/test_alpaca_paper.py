"""Contract tests for the Alpaca paper adapter (SPEC §2.1, §12.1–§12.3, §12.6, §21, §22).

The import of ``scanner.adapters.alpaca_paper`` fails until that module exists.
That is the correct failure. No live broker call. Keys are the fakes ``test-key``
and ``test-secret``.

Call surface
------------
``PAPER_BASE`` is the constant ``https://paper-api.alpaca.markets``. The
constructor does not take a URL.

``AlpacaPaper(session, key_id, secret, *, policy, sleep, rng, timeout)``
sends ``APCA-API-KEY-ID`` and ``APCA-API-SECRET-KEY``. Every request passes
``timeout``. A 500 is retried; a 401 is not.

``PaperGuardError`` — ``GET /v2/account`` was 200, but ``account_number`` does
not start with ``PA`` or ``status`` is not exactly ``ACTIVE``. No order follows.
A non-200 account response raises ``HttpError`` the same way.

``clock() -> datetime`` — aware UTC, from the clock body's ``timestamp``.

``submit_entry(*, symbol, qty, stop_price, limit_price, stop_loss,
client_order_id, fallback_client_order_id, oto_rejected) -> OrderResult``
checks the account, then ``POST /v2/orders``. ``oto_rejected`` is the one-time
``verify_apis`` decision (SPEC §12.3 a′). False posts the OTO. True posts the
plain stop-limit and returns unprotected. A 422 whose body contains
``client_order_id`` is success (``duplicate=True``). Any other broker error
places no further order.

``submit_oco(*, symbol, qty, limit_price, stop_loss, client_order_id)``

``patch_qty(order_id, qty)`` — ``PATCH /v2/orders/{order_id}``.

``cancel_order(order_id)`` — ``DELETE /v2/orders/{order_id}``.

``market_sell(*, symbol, qty, client_order_id)``

``split_protection(*, symbol, stop_order_id, qty, t1, stop_loss,
oco_client_order_id)`` — ``h = qty // 2``. ``qty < 2`` sends nothing. Otherwise
PATCH the stop to ``qty - h``, then POST the OCO for ``h``. If that OCO fails,
the stop qty is PATCHed back to ``qty`` and ``HttpError`` carries the reason.

``OrderResult`` has ``order_id``, ``client_order_id``, ``unprotected``,
``duplicate``, ``restored``, and ``notice``.
"""

from __future__ import annotations

import inspect
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
import requests
import responses

from scanner.adapters.alpaca_paper import PAPER_BASE, AlpacaPaper, OrderResult, PaperGuardError
from scanner.adapters.http import HttpError, RetryPolicy
from tests.fakes.retry import CapRng, SleepRecorder

# SPEC §20.2 reference ticket. The adapter sends these figures; it does not recompute them.
# Buy stop 58.18, limit 59.52, stop-loss 55.52, 125 shares, T1 63.50.
# h = floor(125 / 2) = 62. Remaining stop qty = 125 - 62 = 63.
BUY_STOP = Decimal("58.18")
LIMIT = Decimal("59.52")
STOP = Decimal("55.52")
T1 = Decimal("63.50")
QTY = 125
HALF = 62
REMAINING = 63

KEY = "test-key"
SECRET = "test-secret"
TIMEOUT = 30.0
PAPER = "https://paper-api.alpaca.markets"
ORDERS = f"{PAPER}/v2/orders"
ACCOUNT = f"{PAPER}/v2/account"
POLICY = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=60.0)

UNPROTECTED = "\u26a0\ufe0f UNPROTECTED QNEG"


def _client(sleep: SleepRecorder, timeout: float = TIMEOUT) -> AlpacaPaper:
    return AlpacaPaper(
        requests.Session(),
        KEY,
        SECRET,
        policy=POLICY,
        sleep=sleep,
        rng=CapRng(),
        timeout=timeout,
    )


def _account(
    rsps: responses.RequestsMock,
    *,
    number: str = "PA123",
    status: str = "ACTIVE",
    http: int = 200,
    body: dict[str, Any] | None = None,
) -> None:
    payload: dict[str, Any] = {"account_number": number, "status": status}
    if body is not None:
        payload = body
    rsps.add(responses.GET, ACCOUNT, json=payload, status=http)


def _accepted(order_id: str, _client_order_id: str) -> dict[str, str]:
    # The broker echoes the order id only. The adapter must keep the id it sent.
    return {"id": order_id, "status": "new"}


def _http(method: str, path: str, status: int) -> str:
    return f"{method} {path} failed: HTTP {status}"


def _entry(broker: AlpacaPaper, **overrides: Any) -> Any:
    fields: dict[str, Any] = {
        "symbol": "QNEG",
        "qty": QTY,
        "stop_price": BUY_STOP,
        "limit_price": LIMIT,
        "stop_loss": STOP,
        "client_order_id": "ms-ref-entry-a",
        "fallback_client_order_id": "ms-ref-entry-aprime",
        "oto_rejected": False,
    }
    fields.update(overrides)
    return broker.submit_entry(**fields)


def _json(call: Any) -> dict[str, Any]:
    raw = call.request.body
    if isinstance(raw, bytes):
        raw = raw.decode()
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


def _assert_no_floats(value: Any) -> None:
    if isinstance(value, dict):
        for item in value.values():
            _assert_no_floats(item)
        return
    if isinstance(value, list):
        for item in value:
            _assert_no_floats(item)
        return
    assert not isinstance(value, float), value


def _check(call: Any, timeout: float = TIMEOUT) -> None:
    # Every request: paper host, both key headers, timeout, keys never in the URL.
    url = str(call.request.url)
    assert urlsplit(url).hostname == "paper-api.alpaca.markets"
    assert url.startswith(PAPER + "/")
    assert "https://api.alpaca.markets" not in url
    assert call.request.headers["APCA-API-KEY-ID"] == KEY
    assert call.request.headers["APCA-API-SECRET-KEY"] == SECRET
    assert KEY not in url
    assert SECRET not in url
    assert call.request.req_kwargs["timeout"] == timeout


def _posts(rsps: responses.RequestsMock) -> list[Any]:
    return [c for c in rsps.calls if c.request.method == "POST"]


def _split(broker: AlpacaPaper, qty: int = QTY) -> Any:
    return broker.split_protection(
        symbol="QNEG",
        stop_order_id="stop-1",
        qty=qty,
        t1=T1,
        stop_loss=STOP,
        oco_client_order_id="ms-oco",
    )


@pytest.fixture
def sleep() -> SleepRecorder:
    return SleepRecorder()


@pytest.fixture
def broker(sleep: SleepRecorder) -> AlpacaPaper:
    return _client(sleep)


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=True) as mock:
        yield mock


# =========================================================================== constant


def test_paper_base_is_the_hard_coded_host() -> None:
    assert PAPER_BASE == "https://paper-api.alpaca.markets"
    source = Path("scanner/adapters/alpaca_paper.py").read_text(encoding="utf-8")
    assert "https://paper-api.alpaca.markets" in source
    assert "https://api.alpaca.markets" not in source
    params = inspect.signature(AlpacaPaper.__init__).parameters
    assert "base_url" not in params
    assert "broker_url" not in params


# =========================================================================== paper guard


@pytest.mark.parametrize("account_number", ["PA", "PA1", "PA123"])
def test_active_paper_account_allows_the_order(
    rsps: responses.RequestsMock, broker: AlpacaPaper, account_number: str
) -> None:
    # "PA" is the shortest number that starts with PA. "PA123" is the decision's example.
    _account(rsps, number=account_number, status="ACTIVE")
    rsps.add(responses.POST, ORDERS, json=_accepted("ord-1", "ms-ref-entry-a"))
    result = _entry(broker)
    assert result.order_id == "ord-1"
    assert result.client_order_id == "ms-ref-entry-a"
    assert result.unprotected is False
    assert result.duplicate is False
    assert result.restored is False
    assert result.notice == ""
    assert rsps.calls[0].request.method == "GET"
    assert urlsplit(rsps.calls[0].request.url).path == "/v2/account"
    assert _posts(rsps)
    for call in rsps.calls:
        _check(call)


@pytest.mark.parametrize("account_number", ["A123", "pa123", "P", "XPA123", ""])
def test_non_paper_account_raises_before_any_order(
    rsps: responses.RequestsMock,
    broker: AlpacaPaper,
    sleep: SleepRecorder,
    account_number: str,
) -> None:
    # Just outside the prefix: "P", "A123", a lowercase "pa", and "PA" not at the start.
    _account(rsps, number=account_number, status="ACTIVE")
    with pytest.raises(PaperGuardError) as ei:
        _entry(broker)
    assert str(ei.value) == "not an active paper account"
    assert KEY not in str(ei.value)
    assert SECRET not in str(ei.value)
    assert [c.request.method for c in rsps.calls] == ["GET"]
    assert sleep.delays == []


@pytest.mark.parametrize("status", ["active", "INACTIVE", "ACCOUNT_CLOSED", "ACTIVE ", ""])
def test_paper_account_that_is_not_active_raises_before_any_order(
    rsps: responses.RequestsMock, broker: AlpacaPaper, status: str
) -> None:
    # Exactly "ACTIVE". A trailing space, a different case, and a closed paper account stop.
    _account(rsps, number="PA123", status=status)
    with pytest.raises(PaperGuardError):
        _entry(broker)
    assert [c.request.method for c in rsps.calls] == ["GET"]


@pytest.mark.parametrize(
    "body",
    [{}, {"account_number": "PA123"}, {"status": "ACTIVE"}],
)
def test_incomplete_account_body_raises_before_any_order(
    rsps: responses.RequestsMock, broker: AlpacaPaper, body: dict[str, str]
) -> None:
    _account(rsps, body=body)
    with pytest.raises(PaperGuardError):
        _entry(broker)
    assert [c.request.method for c in rsps.calls] == ["GET"]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 422])
def test_non_200_account_raises_before_any_order(
    rsps: responses.RequestsMock, broker: AlpacaPaper, sleep: SleepRecorder, status: int
) -> None:
    rsps.add(responses.GET, ACCOUNT, json={"message": "no"}, status=status)
    with pytest.raises(HttpError) as ei:
        _entry(broker)
    assert ei.value.status == status
    assert str(ei.value) == _http("GET", "/v2/account", status)
    assert KEY not in str(ei.value)
    assert SECRET not in str(ei.value)
    assert [c.request.method for c in rsps.calls] == ["GET"]
    assert sleep.delays == []
    _check(rsps.calls[0])


def test_account_500_then_200_allows_the_order(
    rsps: responses.RequestsMock, broker: AlpacaPaper, sleep: SleepRecorder
) -> None:
    rsps.add(responses.GET, ACCOUNT, json={"message": "down"}, status=500)
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_accepted("ord-1", "ms-ref-entry-a"))
    result = _entry(broker)
    assert result.unprotected is False
    assert [c.request.method for c in rsps.calls] == ["GET", "GET", "POST"]
    assert sleep.delays == [1.0]
    for call in rsps.calls:
        _check(call)


def test_account_500_exhausted_raises_before_any_order(
    rsps: responses.RequestsMock, broker: AlpacaPaper, sleep: SleepRecorder
) -> None:
    for _ in range(POLICY.max_attempts):
        rsps.add(responses.GET, ACCOUNT, json={"message": "down"}, status=500)
    with pytest.raises(HttpError) as ei:
        _entry(broker)
    assert ei.value.status == 500
    assert len(rsps.calls) == POLICY.max_attempts
    assert sleep.delays == [1.0, 2.0]
    assert all(c.request.method == "GET" for c in rsps.calls)


def test_non_paper_blocks_split_even_when_qty_is_one(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps, number="A123", status="ACTIVE")
    with pytest.raises(PaperGuardError):
        _split(broker, qty=1)
    assert [c.request.method for c in rsps.calls] == ["GET"]


# =========================================================================== clock


def test_clock_returns_the_broker_timestamp(sleep: SleepRecorder) -> None:
    # 2026-10-12 14:30 America/New_York (EDT, -04:00) is 18:30 UTC.
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        _account(rsps)
        rsps.add(
            responses.GET,
            f"{PAPER}/v2/clock",
            json={
                "timestamp": "2026-10-12T14:30:00-04:00",
                "is_open": True,
                "next_open": "2026-10-13T09:30:00-04:00",
                "next_close": "2026-10-12T16:00:00-04:00",
            },
        )
        got = _client(sleep).clock()
        clock_calls = [c for c in rsps.calls if urlsplit(c.request.url).path == "/v2/clock"]
        assert len(clock_calls) == 1
        _check(clock_calls[0])
    assert got == datetime(2026, 10, 12, 18, 30, tzinfo=UTC)


# =========================================================================== entry


def test_entry_posts_oto_stop_limit_on_the_paper_host(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_accepted("ord-1", "ms-ref-entry-a"))
    result = _entry(broker)
    assert result.order_id == "ord-1"
    assert result.client_order_id == "ms-ref-entry-a"
    assert result.unprotected is False
    assert result.notice == ""
    body = _json(_posts(rsps)[0])
    assert body["symbol"] == "QNEG"
    assert body["qty"] == "125"
    assert body["side"] == "buy"
    assert body["type"] == "stop_limit"
    assert body["time_in_force"] == "day"
    assert body["order_class"] == "oto"
    assert body["stop_price"] == "58.18"
    assert body["limit_price"] == "59.52"
    assert body["stop_loss"] == {"stop_price": "55.52"}
    assert body["client_order_id"] == "ms-ref-entry-a"
    assert _posts(rsps)[0].request.url == ORDERS
    _assert_no_floats(body)
    for call in rsps.calls:
        _check(call)


def test_prices_stay_decimal_strings(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    # Decimal("58.10") must travel as "58.10", not the collapsed float text "58.1".
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_accepted("ord-1", "ms-ref-entry-a"))
    _entry(
        broker,
        stop_price=Decimal("58.10"),
        limit_price=Decimal("59.20"),
        stop_loss=Decimal("55.00"),
    )
    body = _json(_posts(rsps)[0])
    assert body["stop_price"] == "58.10"
    assert body["limit_price"] == "59.20"
    assert body["stop_loss"]["stop_price"] == "55.00"
    assert all(isinstance(body[key], str) for key in ("stop_price", "limit_price", "qty"))


def test_a_rejected_oto_places_no_order(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    # A 422 that is not the one-time verify_apis decision does not fall back.
    _account(rsps)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"message": "stop_limit entry is not supported for oto orders"},
        status=422,
    )
    with pytest.raises(HttpError) as ei:
        _entry(broker)
    assert ei.value.status == 422
    assert str(ei.value) == _http("POST", "/v2/orders", 422)
    posts = _posts(rsps)
    assert len(posts) == 1
    assert _json(posts[0])["order_class"] == "oto"


def test_oto_rejected_posts_the_plain_stop_limit(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    # verify_apis decided once. The only order is the plain stop-limit.
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_accepted("ord-2", "ms-ref-entry-aprime"))
    result = _entry(broker, oto_rejected=True)
    assert result.order_id == "ord-2"
    assert result.client_order_id == "ms-ref-entry-aprime"
    assert result.unprotected is True
    assert result.duplicate is False
    assert result.notice == UNPROTECTED
    posts = _posts(rsps)
    assert len(posts) == 1
    body = _json(posts[0])
    assert "order_class" not in body
    assert "stop_loss" not in body
    assert body["type"] == "stop_limit"
    assert body["time_in_force"] == "day"
    assert body["side"] == "buy"
    assert body["qty"] == "125"
    assert body["stop_price"] == "58.18"
    assert body["limit_price"] == "59.52"
    assert body["symbol"] == "QNEG"
    assert body["client_order_id"] == "ms-ref-entry-aprime"
    _assert_no_floats(body)


def test_second_post_with_the_same_client_order_id_is_success(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_accepted("ord-1", "ms-ref-entry-a"))
    first = _entry(broker)
    assert first.duplicate is False
    _account(rsps)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"id": "dup-1", "code": 40010001, "message": "client_order_id must be unique"},
        status=422,
    )
    second = _entry(broker)
    assert second.order_id == "dup-1"
    assert second.client_order_id == "ms-ref-entry-a"
    assert second.duplicate is True
    assert second.unprotected is False
    assert "UNPROTECTED" not in second.notice
    posts = _posts(rsps)
    assert len(posts) == 2
    assert _json(posts[0])["client_order_id"] == "ms-ref-entry-a"
    assert _json(posts[1])["client_order_id"] == "ms-ref-entry-a"


# =========================================================================== orders


def test_oco_posts_limit_sell_and_stop_market(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    # h = floor(125 / 2) = 62 shares. Limit sell at T1 63.50, stop-market at 55.52.
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_accepted("oco-1", "ms-oco"))
    result = broker.submit_oco(
        symbol="QNEG",
        qty=HALF,
        limit_price=T1,
        stop_loss=STOP,
        client_order_id="ms-oco",
    )
    assert result.order_id == "oco-1"
    assert result.client_order_id == "ms-oco"
    assert result.unprotected is False
    body = _json(_posts(rsps)[0])
    assert body["order_class"] == "oco"
    assert body["symbol"] == "QNEG"
    assert body["qty"] == "62"
    assert body["side"] == "sell"
    assert body["type"] == "limit"
    assert body["time_in_force"] == "day"
    assert body["client_order_id"] == "ms-oco"
    assert body["take_profit"] == {"limit_price": "63.50"}
    assert body["stop_loss"] == {"stop_price": "55.52"}
    _assert_no_floats(body)
    for call in rsps.calls:
        _check(call)


def test_patch_changes_qty(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    # Remaining protection after the half leaves: 125 - 62 = 63.
    _account(rsps)
    rsps.add(
        responses.PATCH,
        f"{ORDERS}/stop-1",
        json={"id": "stop-1", "qty": "63", "status": "new"},
    )
    patched = broker.patch_qty("stop-1", REMAINING)
    assert patched.order_id == "stop-1"
    assert patched.client_order_id == ""
    patches = [c for c in rsps.calls if c.request.method == "PATCH"]
    assert len(patches) == 1
    assert urlsplit(patches[0].request.url).path == "/v2/orders/stop-1"
    assert _json(patches[0])["qty"] == "63"
    for call in rsps.calls:
        _check(call)


def test_patch_can_raise_the_stop_price(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    # Breakeven and a raised stop both PATCH the stop price (SPEC §12.3 c, §13).
    _account(rsps)
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1", "status": "new"})
    broker.patch_qty("stop-1", REMAINING, stop_price=Decimal("58.10"))
    body = _json(next(c for c in rsps.calls if c.request.method == "PATCH"))
    assert body == {"qty": "63", "stop_price": "58.10"}
    _assert_no_floats(body)


def test_cancel_deletes_the_order(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    _account(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/entry-1", status=204)
    broker.cancel_order("entry-1")
    deletes = [c for c in rsps.calls if c.request.method == "DELETE"]
    assert len(deletes) == 1
    assert urlsplit(deletes[0].request.url).path == "/v2/orders/entry-1"
    for call in rsps.calls:
        _check(call)


def test_market_sell_is_day_market(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    # The half that a day-3 sell would send: floor(125 / 2) = 62.
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_accepted("sell-1", "ms-sell"))
    result = broker.market_sell(symbol="QNEG", qty=HALF, client_order_id="ms-sell")
    assert result.order_id == "sell-1"
    assert result.client_order_id == "ms-sell"
    body = _json(_posts(rsps)[0])
    assert body["type"] == "market"
    assert body["side"] == "sell"
    assert body["time_in_force"] == "day"
    assert body["symbol"] == "QNEG"
    assert body["qty"] == "62"
    assert body["client_order_id"] == "ms-sell"
    assert "order_class" not in body
    assert "limit_price" not in body
    assert "stop_price" not in body
    _assert_no_floats(body)


def test_order_401_does_not_retry(
    rsps: responses.RequestsMock, broker: AlpacaPaper, sleep: SleepRecorder
) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json={"message": "unauthorized"}, status=401)
    with pytest.raises(HttpError) as ei:
        _entry(broker)
    assert ei.value.status == 401
    assert str(ei.value) == _http("POST", "/v2/orders", 401)
    assert len(_posts(rsps)) == 1
    assert sleep.delays == []
    assert KEY not in str(ei.value)
    assert SECRET not in str(ei.value)


def test_order_500_then_200_succeeds(
    rsps: responses.RequestsMock, broker: AlpacaPaper, sleep: SleepRecorder
) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json={"message": "down"}, status=500)
    rsps.add(responses.POST, ORDERS, json=_accepted("ord-1", "ms-ref-entry-a"))
    result = _entry(broker)
    assert result.unprotected is False
    assert result.duplicate is False
    posts = _posts(rsps)
    assert len(posts) == 2
    assert _json(posts[0])["order_class"] == "oto"
    assert _json(posts[1])["order_class"] == "oto"
    assert sleep.delays == [1.0]
    for call in rsps.calls:
        _check(call)


# =========================================================================== split protection


def test_qty_below_two_does_not_split(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    # qty = 1 is just outside "qty >= 2". No PATCH and no OCO.
    _account(rsps)
    result = _split(broker, qty=1)
    assert result == OrderResult("", "", False, False, False, "")
    assert not any(c.request.method in {"POST", "PATCH"} for c in rsps.calls)


def test_qty_two_is_the_first_split(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    # h = floor(2 / 2) = 1. Remaining stop = 2 - 1 = 1. Just inside the split.
    _account(rsps)
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1", "qty": "1"})
    rsps.add(responses.POST, ORDERS, json=_accepted("oco-1", "ms-oco"))
    _split(broker, qty=2)
    mutating = [c for c in rsps.calls if c.request.method in {"PATCH", "POST"}]
    assert [c.request.method for c in mutating] == ["PATCH", "POST"]
    assert _json(mutating[0])["qty"] == "1"
    assert _json(mutating[1])["order_class"] == "oco"
    assert _json(mutating[1])["qty"] == "1"


def test_split_patches_remaining_then_posts_oco(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1", "qty": "63"})
    rsps.add(responses.POST, ORDERS, json=_accepted("oco-1", "ms-oco"))
    result = _split(broker, qty=QTY)
    assert result.order_id == "oco-1"
    assert result.client_order_id == "ms-oco"
    assert result.duplicate is False
    assert result.restored is False
    assert result.unprotected is False
    assert result.notice == ""
    mutating = [c for c in rsps.calls if c.request.method in {"PATCH", "POST"}]
    assert [c.request.method for c in mutating] == ["PATCH", "POST"]
    assert urlsplit(mutating[0].request.url).path == "/v2/orders/stop-1"
    assert _json(mutating[0])["qty"] == "63"
    oco = _json(mutating[1])
    assert oco == {
        "symbol": "QNEG",
        "qty": "62",
        "side": "sell",
        "type": "limit",
        "time_in_force": "day",
        "order_class": "oco",
        "take_profit": {"limit_price": "63.50"},
        "stop_loss": {"stop_price": "55.52"},
        "client_order_id": "ms-oco",
    }
    for call in rsps.calls:
        _check(call)


def test_oco_reject_patches_the_original_qty_back(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    # The OCO 422 does not name client_order_id, so it is a reject. The stop
    # qty goes back to 125 and the error names the failed POST.
    _account(rsps)
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1", "qty": "63"})
    rsps.add(
        responses.POST,
        ORDERS,
        json={"message": "oco orders require an existing position"},
        status=422,
    )
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1", "qty": "125"})
    with pytest.raises(HttpError) as ei:
        _split(broker, qty=QTY)
    assert ei.value.status == 422
    assert str(ei.value) == _http("POST", "/v2/orders", 422)
    patches = [c for c in rsps.calls if c.request.method == "PATCH"]
    assert [_json(c)["qty"] for c in patches] == ["63", "125"]
    assert len(_posts(rsps)) == 1
    assert all(urlsplit(c.request.url).path == "/v2/orders/stop-1" for c in patches)


def test_clock_error_is_http_error(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    _account(rsps)
    # 400 is returned, not retried, so the adapter's own status check raises.
    rsps.add(responses.GET, f"{PAPER}/v2/clock", json={"message": "down"}, status=400)
    with pytest.raises(HttpError) as ei:
        broker.clock()
    assert ei.value.status == 400
    assert str(ei.value) == _http("GET", "/v2/clock", 400)


def _duplicate_body() -> dict[str, str]:
    return {"code": "40010001", "message": "client_order_id must be unique"}


def test_oco_duplicate_client_order_id_is_success(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_duplicate_body(), status=422)
    result = broker.submit_oco(
        symbol="QNEG",
        qty=HALF,
        limit_price=T1,
        stop_loss=STOP,
        client_order_id="ms-oco",
    )
    assert result.order_id == ""
    assert result.duplicate is True
    assert result.client_order_id == "ms-oco"


def test_market_sell_duplicate_client_order_id_is_success(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json=_duplicate_body(), status=422)
    result = broker.market_sell(symbol="QNEG", qty=HALF, client_order_id="ms-sell")
    assert result.order_id == ""
    assert result.duplicate is True
    assert result.client_order_id == "ms-sell"


def test_split_duplicate_oco_is_success(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    _account(rsps)
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1", "qty": "63"})
    rsps.add(responses.POST, ORDERS, json=_duplicate_body(), status=422)
    result = _split(broker, qty=QTY)
    assert result.order_id == ""
    assert result.duplicate is True
    assert result.client_order_id == "ms-oco"
    assert result.restored is False
    assert result.unprotected is False
    assert result.notice == ""


def test_oco_400_restores_the_stop_and_names_the_post(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    # 400 is the first status that is a failure. 399 would not be.
    _account(rsps)
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1", "qty": "63"})
    rsps.add(responses.POST, ORDERS, json={"message": "bad"}, status=400)
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1", "qty": "125"})
    with pytest.raises(HttpError) as ei:
        _split(broker, qty=QTY)
    assert ei.value.status == 400
    assert str(ei.value) == _http("POST", "/v2/orders", 400)
    patches = [c for c in rsps.calls if c.request.method == "PATCH"]
    assert [_json(c)["qty"] for c in patches] == ["63", "125"]


def test_patch_400_names_the_request(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    _account(rsps)
    rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"message": "bad"}, status=400)
    with pytest.raises(HttpError) as ei:
        broker.patch_qty("stop-1", REMAINING)
    assert str(ei.value) == _http("PATCH", "/v2/orders/stop-1", 400)


def test_cancel_400_names_the_request(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    _account(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/entry-1", json={"message": "bad"}, status=400)
    with pytest.raises(HttpError) as ei:
        broker.cancel_order("entry-1")
    assert str(ei.value) == _http("DELETE", "/v2/orders/entry-1", 400)


def test_market_sell_400_names_the_request(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json={"message": "bad"}, status=400)
    with pytest.raises(HttpError) as ei:
        broker.market_sell(symbol="QNEG", qty=HALF, client_order_id="ms-sell")
    assert str(ei.value) == _http("POST", "/v2/orders", 400)


def test_oco_400_names_the_request(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json={"message": "bad"}, status=400)
    with pytest.raises(HttpError) as ei:
        broker.submit_oco(
            symbol="QNEG",
            qty=HALF,
            limit_price=T1,
            stop_loss=STOP,
            client_order_id="ms-oco",
        )
    assert str(ei.value) == _http("POST", "/v2/orders", 400)
