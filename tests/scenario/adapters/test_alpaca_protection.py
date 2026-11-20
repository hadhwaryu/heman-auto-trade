"""Protection is put back after a cancel whose next order fails (SPEC §12.3).

``AlpacaPaper.restore_protection`` runs one multi-step action:

1. ``GET /v2/account`` and refuse anything that is not paper ``ACTIVE``.
2. ``DELETE /v2/orders/{cancel_order_id}``.
3. ``POST`` a day market sell of ``sell_qty``.
4. If that POST fails, ``POST`` a sell stop for the original ``stop_qty`` at
   ``stop_price`` with no limit price. The notice contains
   ``🚨 PROTECTION RESTORED <symbol>`` and ``restored`` is true.
5. If the sell POST succeeds, there is no further order.
6. If the DELETE fails, raise ``HttpError`` and do not POST.

A 422 whose body contains ``client_order_id`` is a duplicate success, not a
failure, so it does not restore. The failure below does not contain that text.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

import pytest
import requests
import responses

from scanner.adapters.alpaca_paper import AlpacaPaper, PaperGuardError
from scanner.adapters.http import HttpError, RetryPolicy
from tests.fakes.retry import CapRng, SleepRecorder

KEY = "test-key"
SECRET = "test-secret"
TIMEOUT = 30.0
PAPER = "https://paper-api.alpaca.markets"
ORDERS = f"{PAPER}/v2/orders"
ACCOUNT = f"{PAPER}/v2/account"
POLICY = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=60.0)

# Original resting stop: 10 shares at 55.52.
# The day-3 half is h = floor(10 / 2) = 5. That sell is what fails.
# The restore must send the original 10 at 55.52, not the half and not a new price.
STOP_QTY = 10
SELL_QTY = 5
STOP_PRICE = Decimal("55.52")
RESTORED = "\U0001f6a8 PROTECTION RESTORED QNEG"


def _client(sleep: SleepRecorder) -> AlpacaPaper:
    return AlpacaPaper(
        requests.Session(),
        KEY,
        SECRET,
        policy=POLICY,
        sleep=sleep,
        rng=CapRng(),
        timeout=TIMEOUT,
    )


def _json(call: Any) -> dict[str, Any]:
    raw = call.request.body
    if isinstance(raw, bytes):
        raw = raw.decode()
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


def _check(call: Any) -> None:
    url = str(call.request.url)
    assert urlsplit(url).hostname == "paper-api.alpaca.markets"
    assert call.request.headers["APCA-API-KEY-ID"] == KEY
    assert call.request.headers["APCA-API-SECRET-KEY"] == SECRET
    assert call.request.req_kwargs["timeout"] == TIMEOUT
    assert KEY not in url
    assert SECRET not in url


def _restore(broker: AlpacaPaper) -> Any:
    return broker.restore_protection(
        symbol="QNEG",
        cancel_order_id="oco-1",
        sell_qty=SELL_QTY,
        sell_client_order_id="ms-day3-sell",
        stop_qty=STOP_QTY,
        stop_price=STOP_PRICE,
        restore_client_order_id="ms-restore",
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


def _paper(rsps: responses.RequestsMock) -> None:
    rsps.add(
        responses.GET,
        ACCOUNT,
        json={"account_number": "PA123", "status": "ACTIVE"},
    )


def test_failed_order_after_cancel_restores_the_original_stop(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", status=204)
    rsps.add(responses.POST, ORDERS, json={"message": "insufficient qty"}, status=422)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"id": "stop-2", "status": "new"},
    )
    result = _restore(broker)
    assert result.order_id == "stop-2"
    assert result.client_order_id == "ms-restore"
    assert result.restored is True
    assert result.notice == RESTORED
    mutating = [c for c in rsps.calls if c.request.method in {"DELETE", "POST"}]
    assert [c.request.method for c in mutating] == ["DELETE", "POST", "POST"]
    assert urlsplit(mutating[0].request.url).path == "/v2/orders/oco-1"
    sell = _json(mutating[1])
    assert sell["type"] == "market"
    assert sell["side"] == "sell"
    assert sell["time_in_force"] == "day"
    assert sell["qty"] == "5"
    assert sell["symbol"] == "QNEG"
    assert sell["client_order_id"] == "ms-day3-sell"
    restored = _json(mutating[2])
    assert restored["side"] == "sell"
    assert restored["type"] == "stop"
    assert restored["time_in_force"] == "day"
    assert restored["qty"] == "10"
    assert restored["stop_price"] == "55.52"
    assert "limit_price" not in restored
    assert "order_class" not in restored
    assert restored["symbol"] == "QNEG"
    assert restored["client_order_id"] == "ms-restore"
    assert rsps.calls[0].request.method == "GET"
    for call in rsps.calls:
        _check(call)


def test_exhausted_sell_retries_then_restore_the_original_stop(
    rsps: responses.RequestsMock, broker: AlpacaPaper, sleep: SleepRecorder
) -> None:
    # Three 500s use up the policy. The next POST is the restore, not another sell.
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", status=204)
    for _ in range(POLICY.max_attempts):
        rsps.add(responses.POST, ORDERS, json={"message": "down"}, status=500)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"id": "stop-2", "status": "new"},
    )
    result = _restore(broker)
    assert result.order_id == "stop-2"
    assert result.client_order_id == "ms-restore"
    assert result.restored is True
    assert result.notice == RESTORED
    posts = [c for c in rsps.calls if c.request.method == "POST"]
    assert len(posts) == POLICY.max_attempts + 1
    sell_types = [_json(c)["type"] for c in posts[: POLICY.max_attempts]]
    assert sell_types == ["market"] * POLICY.max_attempts
    assert _json(posts[-1])["type"] == "stop"
    assert _json(posts[-1])["qty"] == "10"
    assert _json(posts[-1])["stop_price"] == "55.52"
    assert sleep.delays == [1.0, 2.0]


def test_successful_sell_after_cancel_does_not_restore(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", status=204)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"id": "sell-1", "status": "new"},
    )
    result = _restore(broker)
    assert result.order_id == "sell-1"
    assert result.client_order_id == "ms-day3-sell"
    assert result.restored is False
    posts = [c for c in rsps.calls if c.request.method == "POST"]
    assert len(posts) == 1
    assert _json(posts[0])["type"] == "market"


def test_a_400_cancel_does_not_sell(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    # 400 is the first failing status. A strict "> 400" check would sell anyway.
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", json={"message": "bad"}, status=400)
    with pytest.raises(HttpError) as ei:
        _restore(broker)
    assert ei.value.status == 400
    assert str(ei.value) == "DELETE /v2/orders/oco-1 failed: HTTP 400"
    assert not any(c.request.method == "POST" for c in rsps.calls)


def test_failed_cancel_does_not_sell_or_restore(
    rsps: responses.RequestsMock, broker: AlpacaPaper, sleep: SleepRecorder
) -> None:
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", json={"message": "not found"}, status=404)
    with pytest.raises(HttpError) as ei:
        _restore(broker)
    assert ei.value.status == 404
    assert str(ei.value) == "DELETE /v2/orders/oco-1 failed: HTTP 404"
    assert not any(c.request.method == "POST" for c in rsps.calls)
    assert sleep.delays == []


def test_non_paper_account_does_not_cancel(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    rsps.add(
        responses.GET,
        ACCOUNT,
        json={"account_number": "A123", "status": "ACTIVE"},
    )
    with pytest.raises(PaperGuardError):
        _restore(broker)
    assert [c.request.method for c in rsps.calls] == ["GET"]


def test_a_400_after_cancel_restores_the_stop(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", status=204)
    rsps.add(responses.POST, ORDERS, json={"message": "invalid"}, status=400)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"id": "stop-2", "status": "new"},
    )
    result = _restore(broker)
    assert result.order_id == "stop-2"
    assert result.client_order_id == "ms-restore"
    assert result.restored is True
    assert result.notice == RESTORED
    posts = [c for c in rsps.calls if c.request.method == "POST"]
    assert _json(posts[1])["type"] == "stop"
    assert _json(posts[1])["qty"] == "10"
    assert _json(posts[1])["stop_price"] == "55.52"


def test_a_duplicate_sell_after_cancel_does_not_restore(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", status=204)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"id": "dup-sell", "message": "client_order_id must be unique"},
        status=422,
    )
    result = _restore(broker)
    assert result.order_id == "dup-sell"
    assert result.client_order_id == "ms-day3-sell"
    assert result.duplicate is True
    assert result.restored is False
    assert "PROTECTION RESTORED" not in result.notice
    assert len([c for c in rsps.calls if c.request.method == "POST"]) == 1


def test_a_failed_restore_is_not_reported_as_restored(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", status=204)
    rsps.add(responses.POST, ORDERS, json={"message": "insufficient qty"}, status=422)
    rsps.add(responses.POST, ORDERS, json={"message": "forbidden"}, status=403)
    with pytest.raises(HttpError) as ei:
        _restore(broker)
    assert ei.value.status == 403
    assert str(ei.value) == "POST /v2/orders failed: HTTP 403"


def test_a_duplicate_restore_order_is_success(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _paper(rsps)
    rsps.add(responses.DELETE, f"{ORDERS}/oco-1", status=204)
    rsps.add(responses.POST, ORDERS, json={"message": "insufficient qty"}, status=422)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"id": "dup-restore", "message": "client_order_id must be unique"},
        status=422,
    )
    result = _restore(broker)
    assert result.order_id == "dup-restore"
    assert result.client_order_id == "ms-restore"
    assert result.duplicate is True
    assert result.restored is False
    assert len([c for c in rsps.calls if c.request.method == "POST"]) == 2


def test_an_exhausted_cancel_does_not_sell(
    rsps: responses.RequestsMock, broker: AlpacaPaper, sleep: SleepRecorder
) -> None:
    _paper(rsps)
    for _ in range(POLICY.max_attempts):
        rsps.add(responses.DELETE, f"{ORDERS}/oco-1", json={"message": "down"}, status=500)
    with pytest.raises(HttpError) as ei:
        _restore(broker)
    assert ei.value.status == 500
    assert sleep.delays == [1.0, 2.0]
    assert not any(c.request.method == "POST" for c in rsps.calls)
