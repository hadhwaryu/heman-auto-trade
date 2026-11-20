"""Property tests for the paper adapter (SPEC §12.1, §12.3, §12.6, §22)."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any
from urllib.parse import urlsplit

import requests
import responses
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from scanner.adapters.alpaca_paper import AlpacaPaper, PaperGuardError
from scanner.adapters.http import RetryPolicy
from tests.fakes.retry import CapRng, SleepRecorder

PAPER = "https://paper-api.alpaca.markets"
ORDERS = f"{PAPER}/v2/orders"
ACCOUNT = f"{PAPER}/v2/account"
KEY = "test-key"
SECRET = "test-secret"
POLICY = RetryPolicy(max_attempts=2, base_seconds=1.0, max_seconds=60.0)
_ACCOUNT = st.text(
    alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789",
    min_size=0,
    max_size=12,
)


def _broker(timeout: float = 30.0) -> AlpacaPaper:
    return AlpacaPaper(
        requests.Session(),
        KEY,
        SECRET,
        policy=POLICY,
        sleep=SleepRecorder(),
        rng=CapRng(),
        timeout=timeout,
    )


def _entry(broker: AlpacaPaper, **overrides: Any) -> Any:
    fields: dict[str, Any] = {
        "symbol": "QNEG",
        "qty": 10,
        "stop_price": Decimal("58.18"),
        "limit_price": Decimal("59.52"),
        "stop_loss": Decimal("55.52"),
        "client_order_id": "ms-prop-a",
        "fallback_client_order_id": "ms-prop-aprime",
        "oto_rejected": False,
    }
    fields.update(overrides)
    return broker.submit_entry(**fields)


@settings(max_examples=25, deadline=None)
@given(account=_ACCOUNT, status=_ACCOUNT)
def test_non_paper_account_never_posts(account: str, status: str) -> None:
    assume(not (account.startswith("PA") and status == "ACTIVE"))
    with responses.RequestsMock() as rsps:
        rsps.add(
            responses.GET,
            ACCOUNT,
            json={"account_number": account, "status": status},
        )
        try:
            _entry(_broker())
        except PaperGuardError:
            pass
        else:
            raise AssertionError("a non-paper account must raise before an order")
        assert all(c.request.method != "POST" for c in rsps.calls)


@settings(max_examples=20, deadline=None)
@given(
    stop_cents=st.integers(min_value=100, max_value=20_000),
    extra_cents=st.integers(min_value=1, max_value=500),
    qty=st.integers(min_value=1, max_value=400),
    timeout=st.sampled_from((5.0, 30.0)),
)
def test_entry_prices_are_decimal_strings_on_the_paper_host(
    stop_cents: int, extra_cents: int, qty: int, timeout: float
) -> None:
    stop = Decimal(stop_cents) / Decimal(100)
    limit = Decimal(stop_cents + extra_cents) / Decimal(100)
    loss = Decimal(max(100, stop_cents - 1)) / Decimal(100)
    with responses.RequestsMock() as rsps:
        rsps.add(
            responses.GET,
            ACCOUNT,
            json={"account_number": "PA999", "status": "ACTIVE"},
        )
        rsps.add(
            responses.POST,
            ORDERS,
            json={"id": "ord", "client_order_id": "ms-prop-a", "status": "new"},
        )
        result = _entry(
            _broker(timeout),
            qty=qty,
            stop_price=stop,
            limit_price=limit,
            stop_loss=loss,
        )
        assert result.unprotected is False
        post = next(c for c in rsps.calls if c.request.method == "POST")
        raw = post.request.body
        body = json.loads(raw.decode() if isinstance(raw, bytes) else raw)
        assert body["stop_price"] == format(stop, "f")
        assert body["limit_price"] == format(limit, "f")
        assert body["stop_loss"]["stop_price"] == format(loss, "f")
        assert "limit_price" not in body["stop_loss"]
        assert body["qty"] == str(qty)
        assert isinstance(body["stop_price"], str)
        assert body["order_class"] == "oto"
        assert body["type"] == "stop_limit"
        assert body["time_in_force"] == "day"
        assert urlsplit(post.request.url).hostname == "paper-api.alpaca.markets"
        assert "https://api.alpaca.markets" not in post.request.url
        assert post.request.req_kwargs["timeout"] == timeout
        assert post.request.headers["APCA-API-KEY-ID"] == KEY


@settings(max_examples=15, deadline=None)
@given(
    prefix=st.text(alphabet="abc ", max_size=8),
    suffix=st.text(alphabet="xyz ", max_size=8),
)
def test_422_containing_client_order_id_does_not_fall_back(prefix: str, suffix: str) -> None:
    message = f"{prefix}client_order_id{suffix}"
    with responses.RequestsMock() as rsps:
        rsps.add(
            responses.GET,
            ACCOUNT,
            json={"account_number": "PA123", "status": "ACTIVE"},
        )
        rsps.add(responses.POST, ORDERS, json={"message": message}, status=422)
        result = _entry(_broker())
        assert result.duplicate is True
        assert result.unprotected is False
        posts = [c for c in rsps.calls if c.request.method == "POST"]
        assert len(posts) == 1
