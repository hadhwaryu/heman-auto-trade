"""verify_apis.check_alpaca: paper guard + the five §25 broker behavior probes.

SPEC §2.1/§12.1.2 (paper only, hard-coded base URL), §12.3 (a vs a', OCO, PATCH legs,
after-hours tif=day queue), §12.6 (duplicate client_order_id), §25 item 1.

Hand-computed probe prices for the default fake (last trade p = 571.234, far_mult = 2):
    far_up    = ceil_cent(571.234 x 2)  = ceil_cent(1142.468) = 1142.47
    far_down  = floor_cent(571.234 / 2) = floor_cent(285.617) = 285.61
    OTO limit = far_up + 0.01 = 1142.48
    PATCH     = far_down + 0.01 = 285.62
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

from scanner.app.setup.verify_apis import ALPACA_DATA_BASE, ALPACA_PAPER_BASE, Check, check_alpaca
from tests.fakes.alpaca_http import (
    DUP_REJECT_MESSAGE,
    OCO_REJECT_MESSAGE,
    OTO_REJECT_MESSAGE,
    FakeAlpaca,
)
from tests.fakes.clock import FrozenClock

KEY_ID = "PKFAKEKEYID0000000001"
SECRET = "fakeSecretKeyValue0000000000000000000001"
RUN = "20261003140000"
ANSWER_KEYS = {
    "oto_stop_limit",
    "oco_on_position",
    "patch_oco_stop_leg",
    "after_hours_day_queue",
    "duplicate_client_order_id",
}

OTO_BODY = {
    "symbol": "SPY",
    "qty": "1",
    "side": "buy",
    "type": "stop_limit",
    "time_in_force": "day",
    "stop_price": "1142.47",
    "limit_price": "1142.48",
    "order_class": "oto",
    "stop_loss": {"stop_price": "285.61"},
    "client_order_id": f"ms-verify-{RUN}-oto",
}
DUP_BODY = {
    "symbol": "SPY",
    "qty": "1",
    "side": "buy",
    "type": "limit",
    "time_in_force": "day",
    "limit_price": "285.61",
    "client_order_id": f"ms-verify-{RUN}-dup",
}
BUY_BODY = {
    "symbol": "SPY",
    "qty": "1",
    "side": "buy",
    "type": "market",
    "time_in_force": "day",
    "client_order_id": f"ms-verify-{RUN}-buy",
}
OCO_BODY = {
    "symbol": "SPY",
    "qty": "1",
    "side": "sell",
    "type": "limit",
    "time_in_force": "day",
    "order_class": "oco",
    "take_profit": {"limit_price": "1142.47"},
    "stop_loss": {"stop_price": "285.61"},
    "client_order_id": f"ms-verify-{RUN}-oco",
}
SELL_BODY = {
    "symbol": "SPY",
    "qty": "1",
    "side": "sell",
    "type": "market",
    "time_in_force": "day",
    "client_order_id": f"ms-verify-{RUN}-sell",
}


@pytest.fixture
def rsps() -> Iterator[responses.RequestsMock]:
    with responses.RequestsMock(assert_all_requests_are_fired=False) as mock:
        yield mock


class Sleeper:
    def __init__(self) -> None:
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def _run(
    rsps: responses.RequestsMock,
    fake: FakeAlpaca,
    far_mult: Decimal = Decimal("2"),
    fill_wait_seconds: int = 30,
    sleeper: Sleeper | None = None,
) -> tuple[dict[str, Check], dict[str, Any], list[Check]]:
    fake.register(rsps)
    checks, answers = check_alpaca(
        requests.Session(),
        KEY_ID,
        SECRET,
        fake.symbol,
        far_mult,
        RUN,
        FrozenClock(datetime(2026, 10, 3, 14, 0, tzinfo=UTC)),
        sleeper if sleeper is not None else Sleeper(),
        fill_wait_seconds,
    )
    return {c.name: c for c in checks}, dict(answers), list(checks)


def _assert_hosts(rsps: responses.RequestsMock, fake: FakeAlpaca) -> None:
    # Every broker request goes to the hard-coded paper base; data host only for the last trade.
    for call in rsps.calls:
        url = call.request.url
        allowed = (ALPACA_PAPER_BASE + "/", ALPACA_DATA_BASE + "/")
        assert url.startswith(allowed), url
    for c in fake.calls:
        if c.host == "data.alpaca.markets":
            assert c.method == "GET"
            assert c.path == "/v2/stocks/SPY/trades/latest"
            assert c.query.get("feed") == ["iex"]


def _assert_no_floats(fake: FakeAlpaca) -> None:
    def walk(v: Any) -> None:
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        else:
            assert not isinstance(v, float), f"float in payload: {v!r}"

    for c in fake.calls:
        if c.body is not None:
            walk(c.body)


def test_constants_are_the_paper_and_data_hosts() -> None:
    assert ALPACA_PAPER_BASE == "https://paper-api.alpaca.markets"
    assert ALPACA_DATA_BASE == "https://data.alpaca.markets"


# --------------------------------------------------------------------------- paper guard


@pytest.mark.parametrize(
    ("account_number", "status"),
    [
        ("3AB12345", "ACTIVE"),  # live-style account number
        ("PA3ABCDEFGH1", "ACCOUNT_CLOSED"),  # paper but not active
        ("pa3abcdefgh1", "ACTIVE"),  # prefix must be exactly "PA"
        ("", "ACTIVE"),
    ],
)
def test_non_paper_or_inactive_account_stops_everything(
    rsps: responses.RequestsMock, account_number: str, status: str
) -> None:
    fake = FakeAlpaca(account_number=account_number, account_status=status)
    by_name, answers, checks = _run(rsps, fake)
    assert by_name["alpaca:paper_account"].status == "FAIL"
    assert [(c.method, c.path) for c in fake.calls] == [("GET", "/v2/account")]
    assert fake.mutating() == []
    assert answers == dict.fromkeys(ANSWER_KEYS)
    assert all(c.status != "PASS" for c in checks)


def test_account_http_error_stops_everything(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(account_http=401)
    by_name, answers, _ = _run(rsps, fake)
    assert by_name["alpaca:paper_account"].status == "FAIL"
    assert len(fake.calls) == 1
    assert fake.mutating() == []
    assert answers == dict.fromkeys(ANSWER_KEYS)


def test_paper_account_passes_and_headers_on_every_request(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca()
    by_name, _, _ = _run(rsps, fake)
    assert by_name["alpaca:paper_account"].status == "PASS"
    assert fake.calls[0].path == "/v2/account"
    for c in fake.calls:
        assert c.headers.get("APCA-API-KEY-ID") == KEY_ID
        assert c.headers.get("APCA-API-SECRET-KEY") == SECRET
    _assert_hosts(rsps, fake)


# --------------------------------------------------------------------------- market closed


def test_market_closed_full_probe(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(is_open=False, position_qty=None)
    by_name, answers, _ = _run(rsps, fake)

    assert answers == {
        "oto_stop_limit": True,
        "duplicate_client_order_id": "rejected_422",
        "after_hours_day_queue": True,
        "oco_on_position": None,
        "patch_oco_stop_leg": None,
    }
    assert by_name["alpaca:oto_stop_limit"].status == "PASS"
    assert by_name["alpaca:duplicate_client_order_id"].status == "PASS"
    assert by_name["alpaca:after_hours_queue"].status == "PASS"
    assert by_name["alpaca:oco_on_position"].status == "SKIP"
    assert by_name["alpaca:patch_oco_stop_leg"].status == "SKIP"
    assert "open market" in by_name["alpaca:oco_on_position"].detail

    # exact order payloads
    assert [c.body for c in fake.posts("-oto")] == [OTO_BODY]
    assert [c.body for c in fake.posts("-dup")] == [DUP_BODY, DUP_BODY]
    assert fake.posts("-buy") == []
    assert fake.posts("-oco") == []
    assert fake.posts("-sell") == []
    assert fake.patches() == []
    # probe orders cleaned up: OTO entry and order A
    assert sorted(fake.deleted_ids()) == ["dup-a", "oto-1"]
    _assert_hosts(rsps, fake)
    _assert_no_floats(fake)


def test_reads_clock_and_last_trade(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca()
    _run(rsps, fake)
    paths = [(c.method, c.host, c.path) for c in fake.calls]
    assert ("GET", "paper-api.alpaca.markets", "/v2/clock") in paths
    assert ("GET", "data.alpaca.markets", "/v2/stocks/SPY/trades/latest") in paths
    # clock and price are read before any order is placed
    first_post = fake.index(lambda c: c.method == "POST")
    assert fake.index(lambda c: c.path == "/v2/clock") < first_post
    assert fake.index(lambda c: c.host == "data.alpaca.markets") < first_post


def test_prices_round_away_from_risk_for_another_price(rsps: responses.RequestsMock) -> None:
    # p = 100.01, far_mult = 1.5:
    #   far_up   = ceil_cent(150.015)      = 150.02
    #   far_down = floor_cent(66.67333...) = 66.67
    fake = FakeAlpaca(last_price=100.01)
    _run(rsps, fake, far_mult=Decimal("1.5"))
    oto = fake.posts("-oto")[0].body
    assert oto["stop_price"] == "150.02"
    assert oto["limit_price"] == "150.03"
    assert oto["stop_loss"] == {"stop_price": "66.67"}
    assert fake.posts("-dup")[0].body["limit_price"] == "66.67"


def test_exact_cent_price_stays_on_grid(rsps: responses.RequestsMock) -> None:
    # p = 200.00, far_mult = 2: far_up = 400.00, far_down = 100.00 (no rounding needed)
    fake = FakeAlpaca(last_price=200.0)
    _run(rsps, fake)
    oto = fake.posts("-oto")[0].body
    for value, expected in (
        (oto["stop_price"], Decimal("400.00")),
        (oto["limit_price"], Decimal("400.01")),
        (oto["stop_loss"]["stop_price"], Decimal("100.00")),
    ):
        assert isinstance(value, str)
        assert Decimal(value) == expected
        assert Decimal(value) % Decimal("0.01") == 0


# --------------------------------------------------------------------------- OTO answer


def test_oto_422_is_an_answer_not_a_failure(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(oto_http=422)
    by_name, answers, _ = _run(rsps, fake)
    check = by_name["alpaca:oto_stop_limit"]
    assert answers["oto_stop_limit"] is False
    assert check.status == "PASS"
    assert OTO_REJECT_MESSAGE in check.detail
    assert "fallback" in check.detail.lower()
    assert "oto-1" not in fake.deleted_ids()


@pytest.mark.parametrize("http", [400, 403, 500])
def test_oto_other_status_fails(rsps: responses.RequestsMock, http: int) -> None:
    fake = FakeAlpaca(oto_http=http)
    by_name, answers, _ = _run(rsps, fake)
    assert by_name["alpaca:oto_stop_limit"].status == "FAIL"
    assert str(http) in by_name["alpaca:oto_stop_limit"].detail
    assert answers["oto_stop_limit"] is None


def test_accepted_oto_is_cancelled(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca()
    _run(rsps, fake)
    assert fake.deleted_ids().count("oto-1") == 1
    post_i = fake.index(lambda c: c.method == "POST" and c.body["client_order_id"].endswith("oto"))
    del_i = fake.index(lambda c: c.method == "DELETE" and c.path.endswith("/oto-1"))
    assert post_i < del_i


# --------------------------------------------------------------------------- duplicate id


def test_duplicate_rejected_422(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(dup_mode="rejected_422")
    by_name, answers, _ = _run(rsps, fake)
    check = by_name["alpaca:duplicate_client_order_id"]
    assert answers["duplicate_client_order_id"] == "rejected_422"
    assert check.status == "PASS"
    assert check.data["status"] == 422
    assert check.data["message"] == DUP_REJECT_MESSAGE


def test_duplicate_returned_existing(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(dup_mode="returned_existing")
    by_name, answers, _ = _run(rsps, fake)
    assert answers["duplicate_client_order_id"] == "returned_existing"
    assert by_name["alpaca:duplicate_client_order_id"].status == "PASS"
    assert by_name["alpaca:duplicate_client_order_id"].data["status"] == 200
    assert "dup-a" in fake.deleted_ids()


def test_duplicate_created_second_order_is_also_cancelled(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(dup_mode="created_duplicate")
    by_name, answers, _ = _run(rsps, fake)
    assert answers["duplicate_client_order_id"] == "created_duplicate"
    assert by_name["alpaca:duplicate_client_order_id"].status == "PASS"
    assert by_name["alpaca:duplicate_client_order_id"].data["status"] == 200
    deleted = fake.deleted_ids()
    assert "dup-a" in deleted
    assert "dup-b" in deleted


# --------------------------------------------------------------------------- after hours


@pytest.mark.parametrize("status", ["accepted", "new", "pending_new"])
def test_after_hours_queued_statuses(rsps: responses.RequestsMock, status: str) -> None:
    fake = FakeAlpaca(is_open=False, order_a_status=status)
    by_name, answers, _ = _run(rsps, fake)
    assert answers["after_hours_day_queue"] is True
    assert by_name["alpaca:after_hours_queue"].status == "PASS"


@pytest.mark.parametrize("status", ["rejected", "canceled", "expired"])
def test_after_hours_not_queued_is_an_answer(rsps: responses.RequestsMock, status: str) -> None:
    fake = FakeAlpaca(is_open=False, order_a_status=status)
    by_name, answers, _ = _run(rsps, fake)
    assert answers["after_hours_day_queue"] is False
    assert by_name["alpaca:after_hours_queue"].status == "PASS"
    assert status in by_name["alpaca:after_hours_queue"].detail


def test_after_hours_skipped_when_market_open(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(is_open=True, position_qty=None, fill_after_polls=1)
    by_name, answers, _ = _run(rsps, fake)
    assert by_name["alpaca:after_hours_queue"].status == "SKIP"
    assert "market open" in by_name["alpaca:after_hours_queue"].detail
    assert answers["after_hours_day_queue"] is None
    assert "dup-a" in fake.deleted_ids()


# --------------------------------------------------------------------------- OCO + PATCH


def test_market_open_buys_one_share_runs_oco_patch_and_sells_it(
    rsps: responses.RequestsMock,
) -> None:
    fake = FakeAlpaca(is_open=True, position_qty=None, fill_after_polls=2)
    sleeper = Sleeper()
    by_name, answers, _ = _run(rsps, fake, sleeper=sleeper)

    assert answers["oco_on_position"] is True
    assert answers["patch_oco_stop_leg"] is True
    assert by_name["alpaca:oco_on_position"].status == "PASS"
    assert by_name["alpaca:patch_oco_stop_leg"].status == "PASS"

    assert [c.body for c in fake.posts("-buy")] == [BUY_BODY]
    assert [c.body for c in fake.posts("-oco")] == [OCO_BODY]
    assert [c.body for c in fake.posts("-sell")] == [SELL_BODY]
    # PATCH targets the OCO's stop leg, read with nested=true
    nested = [c for c in fake.calls if c.method == "GET" and c.path == "/v2/orders/oco-1"]
    assert nested
    assert nested[0].query.get("nested") == ["true"]
    patches = fake.patches()
    assert [(c.path, c.body) for c in patches] == [
        ("/v2/orders/oco-1-stop", {"stop_price": "285.62"})
    ]
    # polling: waited for the fill with sleep(1) between polls, within the budget
    assert fake.buy_polls() >= 2
    assert fake.buy_polls() <= 30
    assert sleeper.calls
    assert all(s == 1 for s in sleeper.calls)
    assert len(sleeper.calls) <= 30

    # order of operations: buy filled -> OCO -> PATCH -> cancel OCO -> sell
    def post_i(suffix: str) -> int:
        return fake.index(
            lambda c: c.method == "POST" and c.body["client_order_id"].endswith(suffix)
        )

    buy_i = post_i("-buy")
    oco_i = post_i("-oco")
    patch_i = fake.index(lambda c: c.method == "PATCH")
    del_oco_i = fake.index(lambda c: c.method == "DELETE" and c.path == "/v2/orders/oco-1")
    sell_i = post_i("-sell")
    assert buy_i < oco_i < patch_i < del_oco_i < sell_i
    _assert_hosts(rsps, fake)
    _assert_no_floats(fake)


@pytest.mark.parametrize("is_open", [True, False])
def test_existing_position_is_used_and_never_sold(
    rsps: responses.RequestsMock, is_open: bool
) -> None:
    fake = FakeAlpaca(is_open=is_open, position_qty=5)
    _, answers, _ = _run(rsps, fake)
    assert fake.posts("-buy") == []
    assert [c.body for c in fake.posts("-oco")] == [OCO_BODY]
    assert answers["oco_on_position"] is True
    assert answers["patch_oco_stop_leg"] is True
    assert "oco-1" in fake.deleted_ids()
    # never sell a pre-existing position
    assert fake.posts("-sell") == []
    assert not any(
        c.body.get("side") == "sell" and c.body.get("type") == "market" for c in fake.posts()
    )


def test_probe_buy_never_fills(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(is_open=True, position_qty=None, fill_after_polls=None)
    sleeper = Sleeper()
    by_name, answers, _ = _run(rsps, fake, fill_wait_seconds=5, sleeper=sleeper)
    for name in ("alpaca:oco_on_position", "alpaca:patch_oco_stop_leg"):
        assert by_name[name].status == "FAIL"
        assert "did not fill" in by_name[name].detail
    assert answers["oco_on_position"] is None
    assert answers["patch_oco_stop_leg"] is None
    assert 1 <= fake.buy_polls() <= 5
    assert len(sleeper.calls) <= 5
    assert all(s == 1 for s in sleeper.calls)
    assert "buy-1" in fake.deleted_ids()  # the probe buy is cancelled
    assert fake.posts("-oco") == []
    assert fake.posts("-sell") == []  # nothing was bought, so nothing is sold


def test_oco_422_is_an_answer_and_patch_skipped(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(is_open=True, position_qty=None, fill_after_polls=1, oco_http=422)
    by_name, answers, _ = _run(rsps, fake)
    assert answers["oco_on_position"] is False
    assert by_name["alpaca:oco_on_position"].status == "PASS"
    assert OCO_REJECT_MESSAGE in by_name["alpaca:oco_on_position"].detail
    assert by_name["alpaca:patch_oco_stop_leg"].status == "SKIP"
    assert answers["patch_oco_stop_leg"] is None
    assert fake.patches() == []
    assert "oco-1" not in fake.deleted_ids()
    assert [c.body for c in fake.posts("-sell")] == [SELL_BODY]  # bought -> sold back


def test_oco_other_status_fails(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(is_open=False, position_qty=2, oco_http=500)
    by_name, answers, _ = _run(rsps, fake)
    assert by_name["alpaca:oco_on_position"].status == "FAIL"
    assert answers["oco_on_position"] is None
    assert by_name["alpaca:patch_oco_stop_leg"].status == "SKIP"
    assert answers["patch_oco_stop_leg"] is None


def test_patch_422_is_an_answer(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(is_open=False, position_qty=1, patch_http=422)
    by_name, answers, _ = _run(rsps, fake)
    assert answers["patch_oco_stop_leg"] is False
    assert by_name["alpaca:patch_oco_stop_leg"].status == "PASS"
    assert "oco-1" in fake.deleted_ids()


def test_answers_have_exactly_the_five_keys(rsps: responses.RequestsMock) -> None:
    _, answers, _ = _run(rsps, FakeAlpaca())
    assert set(answers) == ANSWER_KEYS


def test_every_post_body_is_json_with_string_qty(rsps: responses.RequestsMock) -> None:
    fake = FakeAlpaca(is_open=True, position_qty=None, fill_after_polls=1)
    _run(rsps, fake)
    for call in rsps.calls:
        if call.request.method in {"POST", "PATCH"}:
            body = json.loads(call.request.body)
            if "qty" in body:
                assert body["qty"] == "1"
