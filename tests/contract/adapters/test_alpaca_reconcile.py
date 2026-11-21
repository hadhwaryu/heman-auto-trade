"""Alpaca list + stop-market repair used by reconcile (SPEC §14)."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

import pytest
import requests
import responses

from scanner.adapters.alpaca_paper import AlpacaPaper
from scanner.adapters.http import RetryPolicy
from tests.fakes.retry import CapRng, SleepRecorder

PAPER = "https://paper-api.alpaca.markets"
ACCOUNT = f"{PAPER}/v2/account"
ORDERS = f"{PAPER}/v2/orders"
POSITIONS = f"{PAPER}/v2/positions"
FILLS = f"{PAPER}/v2/account/activities/FILL"
KEY = "test-key"
SECRET = "test-secret"
POLICY = RetryPolicy(max_attempts=3, base_seconds=1.0, max_seconds=60.0)


@pytest.fixture
def sleep() -> SleepRecorder:
    return SleepRecorder()


@pytest.fixture
def rsps() -> Any:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


@pytest.fixture
def broker(sleep: SleepRecorder) -> AlpacaPaper:
    return AlpacaPaper(
        requests.Session(),
        KEY,
        SECRET,
        policy=POLICY,
        sleep=sleep,
        rng=CapRng(),
        timeout=30.0,
    )


def _account(rsps: responses.RequestsMock) -> None:
    rsps.add(
        responses.GET,
        ACCOUNT,
        json={"account_number": "PA123", "status": "ACTIVE"},
        status=200,
    )


def test_list_positions_orders_and_fills(rsps: responses.RequestsMock, broker: AlpacaPaper) -> None:
    _account(rsps)
    rsps.add(
        responses.GET,
        POSITIONS,
        json=[{"symbol": "QBRK", "qty": "10", "avg_entry_price": "58.20"}],
        status=200,
    )
    _account(rsps)
    rsps.add(
        responses.GET,
        f"{ORDERS}?status=all",
        json=[{"id": "o1", "symbol": "QBRK", "side": "sell", "qty": "10", "type": "stop"}],
        status=200,
    )
    _account(rsps)
    rsps.add(
        responses.GET,
        f"{ORDERS}?status=all&after=2026-09-25T00:00:00Z",
        json=[],
        status=200,
    )
    _account(rsps)
    rsps.add(
        responses.GET,
        FILLS,
        json=[{"symbol": "QBRK", "qty": "10", "side": "buy", "price": "58.20"}],
        status=200,
    )
    _account(rsps)
    rsps.add(
        responses.GET,
        f"{FILLS}?after=x",
        json={"not": "a list"},
        status=200,
    )

    assert broker.list_positions()[0]["symbol"] == "QBRK"
    assert broker.list_orders()[0]["id"] == "o1"
    assert broker.list_orders(after="2026-09-25T00:00:00Z") == []
    assert broker.list_fills()[0]["symbol"] == "QBRK"
    assert broker.list_fills(after="x") == []


def test_list_positions_non_list_body_returns_empty(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.GET, POSITIONS, json={"positions": []}, status=200)
    assert broker.list_positions() == []


def test_place_stop_market_posts_stop_sell(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.POST, ORDERS, json={"id": "stop-new", "client_order_id": "ms-x"}, status=200)
    result = broker.place_stop_market(
        symbol="QBRK",
        qty=100,
        stop_price=Decimal("55.52"),
        client_order_id="ms-x",
    )
    assert result.order_id == "stop-new"
    assert result.duplicate is False
    body = json.loads(rsps.calls[-1].request.body)
    assert body == {
        "symbol": "QBRK",
        "qty": "100",
        "side": "sell",
        "type": "stop",
        "time_in_force": "day",
        "stop_price": "55.52",
        "client_order_id": "ms-x",
    }
    assert urlsplit(str(rsps.calls[-1].request.url)).hostname == "paper-api.alpaca.markets"


def test_place_stop_market_duplicate_is_success(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(
        responses.POST,
        ORDERS,
        json={"id": "dup", "message": "client_order_id already exists"},
        status=422,
    )
    result = broker.place_stop_market(
        symbol="QBRK",
        qty=100,
        stop_price=Decimal("55.52"),
        client_order_id="ms-x",
    )
    assert result.duplicate is True


def test_list_orders_non_list_body_returns_empty(
    rsps: responses.RequestsMock, broker: AlpacaPaper
) -> None:
    _account(rsps)
    rsps.add(responses.GET, f"{ORDERS}?status=open", json={"orders": []}, status=200)
    assert broker.list_orders(status="open") == []
