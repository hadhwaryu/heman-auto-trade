"""A scripted Alpaca paper + market-data HTTP simulator for `responses` (SPEC §12, §25).

Bodies follow the shapes of recorded Alpaca v2 responses (account, clock, latest trade,
orders with legs, positions, error bodies with `code`/`message`). Every request is recorded
so tests can assert exact payloads, order of operations and the hosts that were called.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

import responses

PAPER_HOST = "paper-api.alpaca.markets"
DATA_HOST = "data.alpaca.markets"

OTO_REJECT_MESSAGE = "stop_limit entry is not supported for oto orders"
DUP_REJECT_MESSAGE = "client_order_id must be unique"
OCO_REJECT_MESSAGE = "oco orders require an existing position"
PATCH_REJECT_MESSAGE = "cannot replace a leg of an oco order"


@dataclass
class Call:
    method: str
    host: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    body: Any


def _order(
    oid: str,
    body: dict[str, Any],
    status: str = "accepted",
    legs: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": oid,
        "client_order_id": body.get("client_order_id"),
        "created_at": "2026-10-03T14:00:00.123456Z",
        "submitted_at": "2026-10-03T14:00:00.123456Z",
        "filled_at": None,
        "asset_class": "us_equity",
        "symbol": body.get("symbol"),
        "qty": body.get("qty"),
        "filled_qty": "0",
        "filled_avg_price": None,
        "order_class": body.get("order_class", ""),
        "order_type": body.get("type"),
        "type": body.get("type"),
        "side": body.get("side"),
        "time_in_force": body.get("time_in_force"),
        "limit_price": body.get("limit_price"),
        "stop_price": body.get("stop_price"),
        "status": status,
        "extended_hours": False,
        "legs": legs,
    }


@dataclass
class FakeAlpaca:
    """Configurable broker. Defaults: paper ACTIVE account, market closed, everything accepted."""

    symbol: str = "SPY"
    account_number: str = "PA3ABCDEFGH1"
    account_status: str = "ACTIVE"
    account_http: int = 200
    account_error_body: dict[str, Any] | None = None
    is_open: bool = False
    last_price: float = 571.234
    oto_http: int = 200
    dup_mode: str = "rejected_422"  # rejected_422 | returned_existing | created_duplicate
    order_a_status: str = "accepted"
    position_qty: int | None = None  # None -> 404
    fill_after_polls: int | None = 1  # None -> never fills
    oco_http: int = 200
    patch_http: int = 200
    calls: list[Call] = field(default_factory=list)
    _dup_posts: int = 0
    _buy_polls: int = 0
    _orders: dict[str, dict[str, Any]] = field(default_factory=dict)

    # ------------------------------------------------------------------ wiring

    def register(self, rsps: responses.RequestsMock) -> None:
        for method in (responses.GET, responses.POST, responses.PATCH, responses.DELETE):
            rsps.add_callback(
                method,
                re.compile(rf"https://{re.escape(PAPER_HOST)}/.*"),
                callback=self._handle,
            )
        rsps.add_callback(
            responses.GET,
            re.compile(rf"https://{re.escape(DATA_HOST)}/.*"),
            callback=self._handle,
        )

    # ------------------------------------------------------------------ queries for tests

    @property
    def run_calls(self) -> list[Call]:
        return list(self.calls)

    def mutating(self) -> list[Call]:
        return [c for c in self.calls if c.method in {"POST", "PATCH", "DELETE"}]

    def posts(self, suffix: str | None = None) -> list[Call]:
        out = [c for c in self.calls if c.method == "POST" and c.path == "/v2/orders"]
        if suffix is not None:
            out = [c for c in out if str(c.body.get("client_order_id", "")).endswith(suffix)]
        return out

    def deleted_ids(self) -> list[str]:
        return [c.path.rsplit("/", 1)[1] for c in self.calls if c.method == "DELETE"]

    def patches(self) -> list[Call]:
        return [c for c in self.calls if c.method == "PATCH"]

    def index(self, pred: Any) -> int:
        for i, c in enumerate(self.calls):
            if pred(c):
                return i
        raise AssertionError("no matching call")

    def buy_polls(self) -> int:
        return self._buy_polls

    # ------------------------------------------------------------------ handler

    def _handle(self, request: Any) -> tuple[int, dict[str, str], str]:
        parts = urlsplit(request.url)
        body: Any = None
        if request.body:
            raw = request.body.decode() if isinstance(request.body, bytes) else request.body
            body = json.loads(raw)
        self.calls.append(
            Call(
                method=request.method,
                host=parts.hostname or "",
                path=parts.path,
                query=parse_qs(parts.query),
                headers=dict(request.headers),
                body=body,
            )
        )
        if parts.hostname == DATA_HOST:
            return self._data(parts.path)
        return self._trading(request.method, parts.path, body)

    @staticmethod
    def _json(status: int, payload: Any) -> tuple[int, dict[str, str], str]:
        return status, {"Content-Type": "application/json"}, json.dumps(payload)

    def _data(self, path: str) -> tuple[int, dict[str, str], str]:
        if path == f"/v2/stocks/{self.symbol}/trades/latest":
            return self._json(
                200,
                {
                    "symbol": self.symbol,
                    "trade": {
                        "t": "2026-10-02T19:59:59.912Z",
                        "x": "V",
                        "p": self.last_price,
                        "s": 100,
                        "c": ["@"],
                        "i": 52983525029461,
                        "z": "B",
                    },
                },
            )
        return self._json(404, {"code": 40410000, "message": "not found"})

    def _trading(self, method: str, path: str, body: Any) -> tuple[int, dict[str, str], str]:
        if method == "GET" and path == "/v2/account":
            if self.account_http != 200:
                return self._json(
                    self.account_http,
                    self.account_error_body or {"code": 40110000, "message": "forbidden"},
                )
            return self._json(
                200,
                {
                    "id": "e6fe16f3-64a4-4921-8928-cadf02f92f98",
                    "account_number": self.account_number,
                    "status": self.account_status,
                    "currency": "USD",
                    "cash": "100000",
                    "equity": "100000",
                    "buying_power": "200000",
                    "pattern_day_trader": False,
                    "trading_blocked": False,
                },
            )
        if method == "GET" and path == "/v2/clock":
            return self._json(
                200,
                {
                    "timestamp": "2026-10-03T10:00:00.000000-04:00",
                    "is_open": self.is_open,
                    "next_open": "2026-10-05T09:30:00-04:00",
                    "next_close": "2026-10-05T16:00:00-04:00",
                },
            )
        if method == "GET" and path == f"/v2/positions/{self.symbol}":
            if self.position_qty is None:
                return self._json(404, {"code": 40410000, "message": "position does not exist"})
            return self._json(
                200,
                {
                    "asset_id": "b0b6dd9d-8b9b-48a9-ba46-b9d54906e415",
                    "symbol": self.symbol,
                    "qty": str(self.position_qty),
                    "qty_available": str(self.position_qty),
                    "avg_entry_price": "560.10",
                    "side": "long",
                },
            )
        if method == "POST" and path == "/v2/orders":
            return self._post_order(body)
        if method == "GET" and path.startswith("/v2/orders/"):
            oid = path.rsplit("/", 1)[1]
            if oid == "buy-1":
                self._buy_polls += 1
                filled = (
                    self.fill_after_polls is not None and self._buy_polls >= self.fill_after_polls
                )
                order = dict(self._orders[oid])
                order["status"] = "filled" if filled else "new"
                if filled:
                    order["filled_qty"] = "1"
                    order["filled_avg_price"] = "571.25"
                return self._json(200, order)
            if oid in self._orders:
                return self._json(200, self._orders[oid])
            return self._json(404, {"code": 40410000, "message": "order not found"})
        if method == "PATCH" and path.startswith("/v2/orders/"):
            if self.patch_http != 200:
                return self._json(
                    self.patch_http, {"code": 42210000, "message": PATCH_REJECT_MESSAGE}
                )
            oid = path.rsplit("/", 1)[1]
            replaced = dict(self._orders.get(oid, {"id": oid}))
            replaced.update({"id": f"{oid}-r", "stop_price": body.get("stop_price")})
            self._orders[replaced["id"]] = replaced
            return self._json(200, replaced)
        if method == "DELETE" and path.startswith("/v2/orders/"):
            return 204, {}, ""
        return self._json(404, {"code": 40400000, "message": f"unexpected {method} {path}"})

    def _post_order(self, body: dict[str, Any]) -> tuple[int, dict[str, str], str]:
        coid = str(body.get("client_order_id", ""))
        if coid.endswith("-oto"):
            if self.oto_http == 422:
                return self._json(422, {"code": 42210000, "message": OTO_REJECT_MESSAGE})
            if self.oto_http != 200:
                return self._json(self.oto_http, {"code": 50010000, "message": "internal error"})
            return self._store(_order("oto-1", body))
        if coid.endswith("-dup"):
            self._dup_posts += 1
            if self._dup_posts == 1:
                return self._store(_order("dup-a", body, status=self.order_a_status))
            if self.dup_mode == "rejected_422":
                return self._json(422, {"code": 40010001, "message": DUP_REJECT_MESSAGE})
            if self.dup_mode == "returned_existing":
                return self._json(200, self._orders["dup-a"])
            return self._store(_order("dup-b", body, status=self.order_a_status))
        if coid.endswith("-buy"):
            return self._store(_order("buy-1", body, status="accepted"))
        if coid.endswith("-oco"):
            if self.oco_http == 422:
                return self._json(422, {"code": 42210000, "message": OCO_REJECT_MESSAGE})
            if self.oco_http != 200:
                return self._json(self.oco_http, {"code": 50010000, "message": "internal error"})
            stop_leg = _order(
                "oco-1-stop",
                {
                    "symbol": body.get("symbol"),
                    "qty": body.get("qty"),
                    "side": "sell",
                    "type": "stop",
                    "time_in_force": "day",
                    "stop_price": body.get("stop_loss", {}).get("stop_price"),
                },
                status="held",
            )
            self._orders["oco-1-stop"] = stop_leg
            parent = _order(
                "oco-1",
                {**body, "limit_price": body.get("take_profit", {}).get("limit_price")},
                legs=[stop_leg],
            )
            return self._store(parent)
        if coid.endswith("-sell"):
            return self._store(_order("sell-1", body))
        return self._json(422, {"code": 40010000, "message": "unexpected order"})

    def _store(self, order: dict[str, Any]) -> tuple[int, dict[str, str], str]:
        self._orders[order["id"]] = order
        return self._json(200, order)
