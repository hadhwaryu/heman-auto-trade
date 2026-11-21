"""Alpaca paper trading adapter (SPEC §2.1, §12.1–§12.3, §12.6, §22).

The broker host is a constant. It is not read from config. Every call checks
that the account number starts with PA and the status is ACTIVE before an order.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import requests

from scanner.adapters.http import HttpError, RetryPolicy, request_with_retry

PAPER_BASE = "https://paper-api.alpaca.markets"


class PaperGuardError(Exception):
    """The account is not an active paper account. No order was sent."""


@dataclass(frozen=True)
class OrderResult:
    order_id: str
    client_order_id: str
    unprotected: bool
    duplicate: bool
    restored: bool
    notice: str


def _text(price: Decimal | int) -> str:
    if isinstance(price, int):
        return str(price)
    return str(price)


class AlpacaPaper:
    def __init__(
        self,
        session: requests.Session,
        key_id: str,
        secret: str,
        *,
        policy: RetryPolicy,
        sleep: Callable[[float], None],
        rng: random.Random,
        timeout: float,
    ) -> None:
        self._session = session
        self._policy = policy
        self._sleep = sleep
        self._rng = rng
        self._timeout = timeout
        self._headers = {
            "APCA-API-KEY-ID": key_id,
            "APCA-API-SECRET-KEY": secret,
        }

    def _url(self, path: str) -> str:
        return PAPER_BASE + path

    def _send(
        self, method: str, path: str, *, json: dict[str, Any] | None = None
    ) -> requests.Response:
        return request_with_retry(
            self._session,
            method,
            self._url(path),
            policy=self._policy,
            sleep=self._sleep,
            rng=self._rng,
            timeout=self._timeout,
            headers=self._headers,
            json=json,
        )

    def _require_ok(self, response: requests.Response, method: str, path: str) -> requests.Response:
        if response.status_code >= 400:
            raise HttpError(method, self._url(path), response.status_code)
        return response

    def _guard(self) -> None:
        response = self._send("GET", "/v2/account")
        if response.status_code != 200:
            raise HttpError("GET", self._url("/v2/account"), response.status_code)
        body = response.json()
        number = str(body.get("account_number", ""))
        if not number.startswith("PA") or body.get("status") != "ACTIVE":
            raise PaperGuardError("not an active paper account")

    def clock(self) -> datetime:
        self._guard()
        response = self._require_ok(self._send("GET", "/v2/clock"), "GET", "/v2/clock")
        stamp = datetime.fromisoformat(str(response.json()["timestamp"]))
        return stamp.astimezone(UTC)

    def _order_result(
        self,
        body: dict[str, Any],
        client_order_id: str,
        *,
        unprotected: bool = False,
        duplicate: bool = False,
        restored: bool = False,
        notice: str = "",
    ) -> OrderResult:
        return OrderResult(
            order_id=str(body.get("id", "")),
            client_order_id=str(body.get("client_order_id", client_order_id)),
            unprotected=unprotected,
            duplicate=duplicate,
            restored=restored,
            notice=notice,
        )

    def _post_order(self, payload: dict[str, Any]) -> requests.Response:
        return self._send("POST", "/v2/orders", json=payload)

    def _duplicate(self, response: requests.Response) -> bool:
        if response.status_code != 422:
            return False
        return "client_order_id" in response.text

    def submit_entry(
        self,
        *,
        symbol: str,
        qty: int,
        stop_price: Decimal,
        limit_price: Decimal,
        stop_loss: Decimal,
        client_order_id: str,
        fallback_client_order_id: str,
        oto_rejected: bool,
    ) -> OrderResult:
        self._guard()
        payload: dict[str, Any]
        if oto_rejected:
            # verify_apis decided once that OTO stop-limit is rejected (SPEC §12.3 a′).
            payload = {
                "symbol": symbol,
                "qty": _text(qty),
                "side": "buy",
                "type": "stop_limit",
                "time_in_force": "day",
                "stop_price": _text(stop_price),
                "limit_price": _text(limit_price),
                "client_order_id": fallback_client_order_id,
            }
            sent_id = fallback_client_order_id
        else:
            payload = {
                "symbol": symbol,
                "qty": _text(qty),
                "side": "buy",
                "type": "stop_limit",
                "time_in_force": "day",
                "stop_price": _text(stop_price),
                "limit_price": _text(limit_price),
                "order_class": "oto",
                "stop_loss": {"stop_price": _text(stop_loss)},
                "client_order_id": client_order_id,
            }
            sent_id = client_order_id
        response = self._post_order(payload)
        if self._duplicate(response):
            return self._order_result(
                response.json() if response.content else {},
                sent_id,
                duplicate=True,
            )
        checked = self._require_ok(response, "POST", "/v2/orders")
        if oto_rejected:
            return self._order_result(
                checked.json(),
                sent_id,
                unprotected=True,
                notice=f"⚠️ UNPROTECTED {symbol}",
            )
        return self._order_result(checked.json(), sent_id)

    def submit_oco(
        self,
        *,
        symbol: str,
        qty: int,
        limit_price: Decimal,
        stop_loss: Decimal,
        client_order_id: str,
    ) -> OrderResult:
        self._guard()
        payload = {
            "symbol": symbol,
            "qty": _text(qty),
            "side": "sell",
            "type": "limit",
            "time_in_force": "day",
            "order_class": "oco",
            "take_profit": {"limit_price": _text(limit_price)},
            "stop_loss": {"stop_price": _text(stop_loss)},
            "client_order_id": client_order_id,
        }
        response = self._post_order(payload)
        if self._duplicate(response):
            return self._order_result(response.json(), client_order_id, duplicate=True)
        self._require_ok(response, "POST", "/v2/orders")
        return self._order_result(response.json(), client_order_id)

    def _patch(
        self, order_id: str, qty: int, *, stop_price: Decimal | None = None
    ) -> OrderResult:
        body: dict[str, Any] = {"qty": _text(qty)}
        if stop_price is not None:
            body["stop_price"] = _text(stop_price)
        response = self._require_ok(
            self._send("PATCH", f"/v2/orders/{order_id}", json=body),
            "PATCH",
            f"/v2/orders/{order_id}",
        )
        body = response.json() if response.content else {}
        return self._order_result(body, str(body.get("client_order_id", "")))

    def patch_qty(
        self, order_id: str, qty: int, *, stop_price: Decimal | None = None
    ) -> OrderResult:
        self._guard()
        return self._patch(order_id, qty, stop_price=stop_price)

    def cancel_order(self, order_id: str) -> None:
        self._guard()
        self._require_ok(
            self._send("DELETE", f"/v2/orders/{order_id}"),
            "DELETE",
            f"/v2/orders/{order_id}",
        )

    def market_sell(self, *, symbol: str, qty: int, client_order_id: str) -> OrderResult:
        self._guard()
        payload = {
            "symbol": symbol,
            "qty": _text(qty),
            "side": "sell",
            "type": "market",
            "time_in_force": "day",
            "client_order_id": client_order_id,
        }
        response = self._post_order(payload)
        if self._duplicate(response):
            return self._order_result(response.json(), client_order_id, duplicate=True)
        self._require_ok(response, "POST", "/v2/orders")
        return self._order_result(response.json(), client_order_id)

    def split_protection(
        self,
        *,
        symbol: str,
        stop_order_id: str,
        qty: int,
        t1: Decimal,
        stop_loss: Decimal,
        oco_client_order_id: str,
    ) -> OrderResult:
        if qty < 2:
            self._guard()
            return OrderResult("", "", False, False, False, "")
        half = qty // 2
        self._guard()
        self._patch(stop_order_id, qty - half)
        try:
            response = self._post_order(
                {
                    "symbol": symbol,
                    "qty": _text(half),
                    "side": "sell",
                    "type": "limit",
                    "time_in_force": "day",
                    "order_class": "oco",
                    "take_profit": {"limit_price": _text(t1)},
                    "stop_loss": {"stop_price": _text(stop_loss)},
                    "client_order_id": oco_client_order_id,
                }
            )
        except HttpError:
            self._patch(stop_order_id, qty)
            raise
        if self._duplicate(response):
            return self._order_result(response.json(), oco_client_order_id, duplicate=True)
        if response.status_code >= 400:
            self._patch(stop_order_id, qty)
            raise HttpError("POST", self._url("/v2/orders"), response.status_code)
        self._require_ok(response, "POST", "/v2/orders")
        return self._order_result(response.json(), oco_client_order_id)

    def list_positions(self) -> list[dict[str, Any]]:
        self._guard()
        response = self._require_ok(self._send("GET", "/v2/positions"), "GET", "/v2/positions")
        body = response.json()
        return list(body) if isinstance(body, list) else []

    def list_orders(self, *, status: str = "all", after: str | None = None) -> list[dict[str, Any]]:
        self._guard()
        path = f"/v2/orders?status={status}"
        if after is not None:
            path = f"{path}&after={after}"
        response = self._require_ok(self._send("GET", path), "GET", "/v2/orders")
        body = response.json()
        return list(body) if isinstance(body, list) else []

    def list_fills(self, *, after: str | None = None) -> list[dict[str, Any]]:
        self._guard()
        path = "/v2/account/activities/FILL"
        if after is not None:
            path = f"{path}?after={after}"
        response = self._require_ok(self._send("GET", path), "GET", path.split("?", 1)[0])
        body = response.json()
        return list(body) if isinstance(body, list) else []

    def place_stop_market(
        self,
        *,
        symbol: str,
        qty: int,
        stop_price: Decimal,
        client_order_id: str,
    ) -> OrderResult:
        """§14 auto-repair: re-place a missing stop-market at the recorded price."""
        self._guard()
        payload = {
            "symbol": symbol,
            "qty": _text(qty),
            "side": "sell",
            "type": "stop",
            "time_in_force": "day",
            "stop_price": _text(stop_price),
            "client_order_id": client_order_id,
        }
        response = self._post_order(payload)
        if self._duplicate(response):
            return self._order_result(
                response.json() if response.content else {},
                client_order_id,
                duplicate=True,
            )
        checked = self._require_ok(response, "POST", "/v2/orders")
        return self._order_result(checked.json(), client_order_id)

    def restore_protection(
        self,
        *,
        symbol: str,
        cancel_order_id: str,
        sell_qty: int,
        sell_client_order_id: str,
        stop_qty: int,
        stop_price: Decimal,
        restore_client_order_id: str,
    ) -> OrderResult:
        self._guard()
        cancel = self._send("DELETE", f"/v2/orders/{cancel_order_id}")
        if cancel.status_code >= 400:
            raise HttpError(
                "DELETE", self._url(f"/v2/orders/{cancel_order_id}"), cancel.status_code
            )
        try:
            sell = self._post_order(
                {
                    "symbol": symbol,
                    "qty": _text(sell_qty),
                    "side": "sell",
                    "type": "market",
                    "time_in_force": "day",
                    "client_order_id": sell_client_order_id,
                }
            )
        except HttpError:
            sell = None
        if sell is not None and (sell.status_code < 400 or self._duplicate(sell)):
            body = sell.json() if sell.content else {}
            return self._order_result(
                body,
                sell_client_order_id,
                duplicate=self._duplicate(sell),
            )
        restore = self._post_order(
            {
                "symbol": symbol,
                "qty": _text(stop_qty),
                "side": "sell",
                "type": "stop",
                "time_in_force": "day",
                "stop_price": _text(stop_price),
                "client_order_id": restore_client_order_id,
            }
        )
        if self._duplicate(restore):
            return self._order_result(
                restore.json() if restore.content else {},
                restore_client_order_id,
                duplicate=True,
            )
        checked = self._require_ok(restore, "POST", "/v2/orders")
        return self._order_result(
            checked.json(),
            restore_client_order_id,
            restored=True,
            notice=f"🚨 PROTECTION RESTORED {symbol}",
        )
