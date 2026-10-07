"""verify_apis.check_alpaca: probe cleanup is guaranteed and checked (SPEC §12.1 item 4, §25).

Added after review: every probe order is cancelled even when a later step raises; a failed
cancel or a failed sell-back is reported as FAIL; an OCO is never probed against shares
already held by working orders; a broker clock error fails closed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
import requests
import responses

from scanner.app.setup.verify_apis import Check, check_alpaca
from tests.fakes.alpaca_http import FakeAlpaca
from tests.fakes.clock import FrozenClock

RUN = "20261003140000"


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


class TweakedAlpaca(FakeAlpaca):
    """FakeAlpaca with extra failure knobs for cleanup paths."""

    def __init__(self, **kw: Any) -> None:
        self.delete_http: int = kw.pop("delete_http", 204)
        self.sell_http: int = kw.pop("sell_http", 200)
        self.clock_http: int = kw.pop("clock_http", 200)
        self.oco_without_stop_leg: bool = kw.pop("oco_without_stop_leg", False)
        self.qty_available: int | None = kw.pop("qty_available", None)
        super().__init__(**kw)

    def _trading(self, method: str, path: str, body: Any) -> tuple[int, dict[str, str], str]:
        if method == "GET" and path == "/v2/clock" and self.clock_http != 200:
            return self._json(self.clock_http, {"code": 50010000, "message": "unavailable"})
        if method == "DELETE" and self.delete_http != 204:
            return self._json(self.delete_http, {"code": 50010000, "message": "cancel failed"})
        if (
            method == "POST"
            and path == "/v2/orders"
            and str(body.get("client_order_id", "")).endswith("-sell")
            and self.sell_http != 200
        ):
            return self._json(self.sell_http, {"code": 40310000, "message": "insufficient qty"})
        status, headers, text = super()._trading(method, path, body)
        if (
            method == "GET"
            and path == f"/v2/positions/{self.symbol}"
            and status == 200
            and self.qty_available is not None
        ):
            data = json.loads(text)
            data["qty_available"] = str(self.qty_available)
            text = json.dumps(data)
        if self.oco_without_stop_leg and method == "GET" and path == "/v2/orders/oco-1":
            data = json.loads(text)
            data["legs"] = []
            text = json.dumps(data)
        return status, headers, text


def _run(rsps: responses.RequestsMock, fake: FakeAlpaca) -> tuple[dict[str, Check], dict]:
    fake.register(rsps)
    checks, answers = check_alpaca(
        requests.Session(),
        "PKKEY",
        "SECRETVALUE",
        fake.symbol,
        Decimal("2"),
        RUN,
        FrozenClock(datetime(2026, 10, 3, 14, 0, tzinfo=UTC)),
        lambda _s: None,
        5,
    )
    return {c.name: c for c in checks}, dict(answers)


def test_clock_error_fails_closed_without_any_order(rsps: responses.RequestsMock) -> None:
    fake = TweakedAlpaca(clock_http=500)
    by, answers = _run(rsps, fake)
    assert by["alpaca:paper_account"].status == "PASS"
    assert by["alpaca:error"].status == "FAIL"
    assert "500" in by["alpaca:error"].detail
    assert fake.mutating() == []
    assert set(answers.values()) == {None}


def test_missing_stop_leg_still_cancels_oco_and_sells_probe_share(
    rsps: responses.RequestsMock,
) -> None:
    fake = TweakedAlpaca(is_open=True, position_qty=None, oco_without_stop_leg=True)
    by, answers = _run(rsps, fake)
    assert answers["oco_on_position"] is True
    assert by["alpaca:patch_oco_stop_leg"].status == "FAIL"
    assert answers["patch_oco_stop_leg"] is None
    assert "oco-1" in fake.deleted_ids()
    assert len(fake.posts("-sell")) == 1
    assert "alpaca:cleanup" not in by


def test_exception_mid_probe_cleans_up_everything(rsps: responses.RequestsMock) -> None:
    # The nested GET of the OCO returns HTML, so .json() raises after the OCO was placed
    # and the probe share was bought. Cleanup must still cancel the OCO and sell the share.
    fake = FakeAlpaca(is_open=True, position_qty=None)
    fake.register(rsps)
    rsps.get(
        "https://paper-api.alpaca.markets/v2/orders/oco-1",
        body="<html>gateway timeout</html>",
        status=200,
    )
    # responses matches the most recently added callback last; force ours first.
    rsps.registered().insert(0, rsps.registered().pop())
    checks, answers = check_alpaca(
        requests.Session(), "PKKEY", "SECRETVALUE", "SPY", Decimal("2"), RUN,
        FrozenClock(datetime(2026, 10, 3, 14, 0, tzinfo=UTC)), lambda _s: None, 5,
    )  # fmt: skip
    by = {c.name: c for c in checks}
    assert by["alpaca:error"].status == "FAIL"
    assert "oco-1" in fake.deleted_ids()
    assert len(fake.posts("-sell")) == 1
    assert "alpaca:cleanup" not in by
    assert answers["oco_on_position"] is True


def test_failed_cancel_is_reported(rsps: responses.RequestsMock) -> None:
    fake = TweakedAlpaca(is_open=False, delete_http=500)
    by, _ = _run(rsps, fake)
    cleanup = by["alpaca:cleanup"]
    assert cleanup.status == "FAIL"
    # both probe orders that could not be cancelled are named for manual cleanup
    assert "oto-1" in cleanup.detail
    assert "dup-a" in cleanup.detail


def test_failed_sell_back_is_reported(rsps: responses.RequestsMock) -> None:
    fake = TweakedAlpaca(is_open=True, position_qty=None, sell_http=403)
    by, _ = _run(rsps, fake)
    assert by["alpaca:cleanup"].status == "FAIL"
    assert "probe share not sold" in by["alpaca:cleanup"].detail
    assert "403" in by["alpaca:cleanup"].detail


def test_clean_run_has_no_cleanup_check(rsps: responses.RequestsMock) -> None:
    by, _ = _run(rsps, TweakedAlpaca(is_open=True, position_qty=None))
    assert "alpaca:cleanup" not in by
    assert "alpaca:error" not in by


@pytest.mark.parametrize("is_open", [True, False])
def test_position_with_no_free_shares_is_skipped(
    rsps: responses.RequestsMock, is_open: bool
) -> None:
    # qty 5 but all held by working orders: an OCO would be rejected for quantity, which
    # would wrongly record "OCO unsupported". Skip instead, and never buy or sell.
    fake = TweakedAlpaca(is_open=is_open, position_qty=5, qty_available=0)
    by, answers = _run(rsps, fake)
    for name in ("alpaca:oco_on_position", "alpaca:patch_oco_stop_leg"):
        assert by[name].status == "SKIP"
        assert "free shares" in by[name].detail
    assert answers["oco_on_position"] is None
    assert fake.posts("-oco") == []
    assert fake.posts("-buy") == []
    assert fake.posts("-sell") == []


def test_position_with_one_free_share_is_used(rsps: responses.RequestsMock) -> None:
    fake = TweakedAlpaca(is_open=False, position_qty=5, qty_available=1)
    _, answers = _run(rsps, fake)
    assert answers["oco_on_position"] is True
    assert len(fake.posts("-oco")) == 1
    assert fake.posts("-sell") == []


class FlakySellAlpaca(TweakedAlpaca):
    """The first `held_polls` sell-backs fail as if the OCO legs still held the share."""

    def __init__(self, held_polls: int, **kw: Any) -> None:
        self.held_polls = held_polls
        self.sell_tries = 0
        super().__init__(**kw)

    def _trading(self, method: str, path: str, body: Any) -> tuple[int, dict[str, str], str]:
        if (
            method == "POST"
            and path == "/v2/orders"
            and str(body.get("client_order_id", "")).endswith("-sell")
        ):
            self.sell_tries += 1
            if self.sell_tries <= self.held_polls:
                return self._json(403, {"code": 40310000, "message": "insufficient qty"})
        return super()._trading(method, path, body)


def test_sell_back_retries_while_oco_cancel_settles(rsps: responses.RequestsMock) -> None:
    # Two rejected sells (shares still held by the cancelling OCO), then success on try 3.
    fake = FlakySellAlpaca(held_polls=2, is_open=True, position_qty=None)
    sleeps: list[float] = []
    fake.register(rsps)
    checks, _ = check_alpaca(
        requests.Session(), "PKKEY", "SECRETVALUE", "SPY", Decimal("2"), RUN,
        FrozenClock(datetime(2026, 10, 3, 14, 0, tzinfo=UTC)), sleeps.append, 5,
    )  # fmt: skip
    assert "alpaca:cleanup" not in {c.name for c in checks}
    assert fake.sell_tries == 3
    assert len(fake.posts("-sell")) == 3
    assert sleeps.count(1) >= 2


def test_sell_back_gives_up_after_the_wait_budget(rsps: responses.RequestsMock) -> None:
    fake = FlakySellAlpaca(held_polls=99, is_open=True, position_qty=None)
    by, _ = _run(rsps, fake)  # wait budget 5
    assert fake.sell_tries == 5
    assert by["alpaca:cleanup"].status == "FAIL"
    assert "probe share not sold (HTTP 403)" in by["alpaca:cleanup"].detail
