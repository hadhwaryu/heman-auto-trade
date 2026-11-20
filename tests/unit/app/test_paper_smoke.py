"""Paper smoke (SPEC §20.2): one far limit, then cancel, and only on a paper account.

No live broker call. Keys are the fakes ``test-key`` and ``test-secret``.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import requests
import responses

from scanner.adapters.http import HttpError, RetryPolicy
from scanner.app.paper_smoke import main, resting_limit, run_paper_smoke
from tests.fakes.retry import CapRng, SleepRecorder

PAPER = "https://paper-api.alpaca.markets"
DATA = "https://data.alpaca.markets"
ACCOUNT = f"{PAPER}/v2/account"
CLOCK = f"{PAPER}/v2/clock"
ORDERS = f"{PAPER}/v2/orders"
LATEST = f"{DATA}/v2/stocks/SPY/trades/latest"
BY_CLIENT = f"{PAPER}/v2/orders:by_client_order_id"
KEY = "test-key"
SECRET = "test-secret"
POLICY = RetryPolicy(max_attempts=2, base_seconds=1.0, max_seconds=30.0)
ROOT = Path(__file__).resolve().parents[3]


def test_module_has_no_live_broker_url() -> None:
    text = (ROOT / "scanner" / "app" / "paper_smoke.py").read_text(encoding="utf-8")
    assert "https://api.alpaca.markets" not in text
    assert "ALPACA_BASE_URL" not in text


def test_resting_limit_floors_to_the_cent() -> None:
    assert resting_limit(Decimal("10.01"), Decimal("2")) == Decimal("5.00")


def test_resting_limit_rejects_a_non_positive_price() -> None:
    with pytest.raises(ValueError, match="positive"):
        resting_limit(Decimal("0.01"), Decimal("2"))


def _run(**overrides: Any) -> str:
    fields: dict[str, Any] = {
        "session": requests.Session(),
        "key_id": KEY,
        "secret": SECRET,
        "symbol": "SPY",
        "far_mult": Decimal("2"),
        "policy": POLICY,
        "sleep": SleepRecorder(),
        "rng": CapRng(),
        "timeout": 30.0,
    }
    fields.update(overrides)
    return run_paper_smoke(**fields)


def _paper(rsps: responses.RequestsMock, *, number: str = "PA123") -> None:
    body = {"account_number": number, "status": "ACTIVE"}
    rsps.add(responses.GET, ACCOUNT, json=body)
    rsps.add(responses.GET, ACCOUNT, json=body)
    rsps.add(
        responses.GET,
        CLOCK,
        json={"timestamp": "2026-11-21T03:30:00+00:00"},
    )


def _price(rsps: responses.RequestsMock, price: str = "500") -> None:
    rsps.add(responses.GET, LATEST, json={"trade": {"p": price}})


def _order_body(call: Any) -> dict[str, Any]:
    raw = call.request.body
    if isinstance(raw, bytes):
        raw = raw.decode()
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


@responses.activate
def test_non_paper_account_places_no_order() -> None:
    responses.add(
        responses.GET,
        ACCOUNT,
        json={"account_number": "123", "status": "ACTIVE"},
    )
    with pytest.raises(Exception, match="paper"):
        _run()
    assert not any(call.request.method == "POST" for call in responses.calls)


@responses.activate
def test_places_one_far_limit_and_cancels_it() -> None:
    _paper(responses)
    _price(responses)
    responses.add(responses.POST, ORDERS, json={"id": "order-1", "status": "new"})
    responses.add(responses.DELETE, f"{ORDERS}/order-1", status=204)
    order_id = _run()
    assert order_id == "order-1"
    post = next(call for call in responses.calls if call.request.method == "POST")
    body = _order_body(post)
    assert body == {
        "symbol": "SPY",
        "qty": "1",
        "side": "buy",
        "type": "limit",
        "time_in_force": "day",
        "limit_price": "250.00",
        "client_order_id": "ms-smoke-SPY-2026-11-20",
    }
    assert post.request.headers["APCA-API-KEY-ID"] == KEY
    assert post.request.headers["APCA-API-SECRET-KEY"] == SECRET
    delete = [call for call in responses.calls if call.request.method == "DELETE"]
    assert len(delete) == 1
    assert delete[0].request.url.endswith("/v2/orders/order-1")


@responses.activate
def test_a_failed_price_read_places_no_order() -> None:
    responses.add(responses.GET, ACCOUNT, json={"account_number": "PA123", "status": "ACTIVE"})
    responses.add(responses.GET, CLOCK, json={"timestamp": "2026-11-21T03:30:00+00:00"})
    responses.add(responses.GET, LATEST, json={"message": "no"}, status=401)
    with pytest.raises(HttpError):
        _run()
    assert not any(call.request.method == "POST" for call in responses.calls)


@responses.activate
def test_duplicate_client_order_id_cancels_the_existing_order() -> None:
    _paper(responses)
    _price(responses)
    responses.add(
        responses.POST,
        ORDERS,
        json={"message": "client_order_id must be unique"},
        status=422,
    )
    responses.add(responses.GET, BY_CLIENT, json={"id": "order-existing"})
    responses.add(responses.DELETE, f"{ORDERS}/order-existing", status=204)
    assert _run() == "order-existing"
    posts = [call for call in responses.calls if call.request.method == "POST"]
    assert len(posts) == 1


def test_main_names_the_missing_keys(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ALPACA_API_KEY_ID", raising=False)
    monkeypatch.delenv("ALPACA_API_SECRET_KEY", raising=False)
    assert main() == 1
    assert "ALPACA_API_KEY_ID" in capsys.readouterr().err


@responses.activate
def test_main_prints_the_cancelled_order(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("ALPACA_API_KEY_ID", KEY)
    monkeypatch.setenv("ALPACA_API_SECRET_KEY", SECRET)
    _paper(responses)
    _price(responses)
    responses.add(responses.POST, ORDERS, json={"id": "order-1", "status": "new"})
    responses.add(responses.DELETE, f"{ORDERS}/order-1", status=204)
    assert main() == 0
    assert capsys.readouterr().out.strip() == "paper smoke cancelled order-1"
