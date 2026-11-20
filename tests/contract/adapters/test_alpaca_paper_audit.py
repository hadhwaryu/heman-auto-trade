"""Audit edges for the paper adapter (SPEC §12.1, §12.3, §12.6)."""

from __future__ import annotations

import pytest
import responses

from scanner.adapters.alpaca_paper import PaperGuardError
from scanner.adapters.http import HttpError
from tests.contract.adapters.test_alpaca_paper import (
    ACCOUNT,
    ORDERS,
    POLICY,
    STOP,
    T1,
    _account,
    _check,
    _client,
    _entry,
    _json,
    _posts,
    _split,
)
from tests.fakes.retry import SleepRecorder


@pytest.fixture
def sleep() -> SleepRecorder:
    return SleepRecorder()


def test_a_real_split_refuses_a_live_account(sleep: SleepRecorder) -> None:
    with responses.RequestsMock() as rsps:
        _account(rsps, number="A123")
        with pytest.raises(PaperGuardError):
            _split(_client(sleep))
        assert [c.request.method for c in rsps.calls] == ["GET"]


@pytest.mark.parametrize("method", ["clock", "oco", "patch", "cancel", "sell"])
def test_each_broker_method_checks_the_paper_guard(sleep: SleepRecorder, method: str) -> None:
    broker = _client(sleep)
    with responses.RequestsMock() as rsps:
        _account(rsps, number="A123")
        with pytest.raises(PaperGuardError):
            if method == "clock":
                broker.clock()
            elif method == "oco":
                broker.submit_oco(
                    symbol="QNEG",
                    qty=62,
                    limit_price=T1,
                    stop_loss=STOP,
                    client_order_id="ms-oco",
                )
            elif method == "patch":
                broker.patch_qty("stop-1", 63)
            elif method == "cancel":
                broker.cancel_order("entry-1")
            else:
                broker.market_sell(symbol="QNEG", qty=62, client_order_id="ms-sell")
        assert [c.request.method for c in rsps.calls] == ["GET"]


@pytest.mark.parametrize(
    "body",
    [
        {"account_number": None, "status": "ACTIVE"},
        {"account_number": "PA123", "status": None},
    ],
)
def test_null_account_fields_are_not_paper(sleep: SleepRecorder, body: dict) -> None:
    with responses.RequestsMock() as rsps:
        rsps.add(responses.GET, ACCOUNT, json=body)
        with pytest.raises(PaperGuardError):
            _entry(_client(sleep))
        assert [c.request.method for c in rsps.calls] == ["GET"]


def test_zero_shares_does_not_split(sleep: SleepRecorder) -> None:
    with responses.RequestsMock() as rsps:
        _account(rsps)
        result = _split(_client(sleep), qty=0)
        assert result.order_id == ""
        assert result.client_order_id == ""
        assert result.unprotected is False
        assert result.duplicate is False
        assert result.restored is False
        assert result.notice == ""
        assert not any(c.request.method in {"POST", "PATCH"} for c in rsps.calls)


def test_duplicate_fallback_order_is_success(sleep: SleepRecorder) -> None:
    with responses.RequestsMock() as rsps:
        _account(rsps)
        rsps.add(
            responses.POST,
            ORDERS,
            json={"message": "stop_limit entry is not supported for oto orders"},
            status=422,
        )
        rsps.add(
            responses.POST,
            ORDERS,
            json={"id": "dup-2", "code": 40010001, "message": "client_order_id must be unique"},
            status=422,
        )
        result = _entry(_client(sleep))
        assert result.order_id == "dup-2"
        assert result.client_order_id == "ms-ref-entry-aprime"
        assert result.duplicate is True
        posts = _posts(rsps)
        assert len(posts) == 2
        assert _json(posts[1])["client_order_id"] == "ms-ref-entry-aprime"
        assert "order_class" not in _json(posts[1])


def test_rejected_fallback_does_not_echo_secrets(sleep: SleepRecorder) -> None:
    with responses.RequestsMock() as rsps:
        _account(rsps)
        rsps.add(
            responses.POST,
            ORDERS,
            json={"message": "stop_limit entry is not supported for oto orders"},
            status=422,
        )
        rsps.add(responses.POST, ORDERS, json={"message": "bad test-secret"}, status=403)
        with pytest.raises(HttpError) as ei:
            _entry(_client(sleep))
        assert ei.value.status == 403
        assert str(ei.value) == "POST /v2/orders failed: HTTP 403"
        assert "test-secret" not in str(ei.value)
        assert "test-key" not in str(ei.value)
        assert len(_posts(rsps)) == 2
        assert sleep.delays == []


def test_oco_403_restores_the_full_stop_qty(sleep: SleepRecorder) -> None:
    broker = _client(sleep)
    with responses.RequestsMock() as rsps:
        _account(rsps)
        rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1"})
        rsps.add(responses.POST, ORDERS, json={"message": "forbidden"}, status=403)
        rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1"})
        with pytest.raises(HttpError) as ei:
            _split(broker)
        assert ei.value.status == 403
        assert str(ei.value) == "POST /v2/orders failed: HTTP 403"
        patches = [c for c in rsps.calls if c.request.method == "PATCH"]
        assert [_json(c)["qty"] for c in patches] == ["63", "125"]
        assert len(_posts(rsps)) == 1
        assert sleep.delays == []


def test_exhausted_oco_retries_then_restore_the_stop_qty(sleep: SleepRecorder) -> None:
    broker = _client(sleep)
    with responses.RequestsMock() as rsps:
        _account(rsps)
        rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1"})
        for _ in range(POLICY.max_attempts):
            rsps.add(responses.POST, ORDERS, json={"message": "down"}, status=500)
        rsps.add(responses.PATCH, f"{ORDERS}/stop-1", json={"id": "stop-1"})
        with pytest.raises(HttpError) as ei:
            _split(broker)
        assert ei.value.status == 500
        assert str(ei.value) == "POST /v2/orders failed: HTTP 500"
        posts = _posts(rsps)
        assert len(posts) == POLICY.max_attempts
        assert all(_json(c)["order_class"] == "oco" for c in posts)
        patches = [c for c in rsps.calls if c.request.method == "PATCH"]
        assert [_json(c)["qty"] for c in patches] == ["63", "125"]
        assert sleep.delays == [1.0, 2.0]
        for call in rsps.calls:
            _check(call)
