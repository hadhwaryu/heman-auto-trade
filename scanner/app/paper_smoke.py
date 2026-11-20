"""Place and cancel one far-from-market paper order (SPEC §20.2).

The broker host is the paper constant. A non-paper account raises before any order.
The limit is the last trade divided by ``setup.verify_far_mult``, floored to the cent,
so the order rests and the cancel removes it.
"""

from __future__ import annotations

import os
import random
import sys
from datetime import datetime
from decimal import ROUND_FLOOR, Decimal
from typing import Any
from zoneinfo import ZoneInfo

import requests

from scanner.adapters.alpaca_paper import PAPER_BASE, AlpacaPaper
from scanner.adapters.http import HttpError, RetryPolicy, request_with_retry
from scanner.app.config import load_config

DATA_BASE = "https://data.alpaca.markets"
_CENT = Decimal("0.01")
_NY = ZoneInfo("America/New_York")


def resting_limit(price: Decimal, far_mult: Decimal) -> Decimal:
    limit = (price / far_mult).quantize(_CENT, rounding=ROUND_FLOOR)
    if limit <= 0:
        raise ValueError("far limit must be a positive price")
    return limit


def _headers(key_id: str, secret: str) -> dict[str, str]:
    return {"APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret}


def _client_order_id(symbol: str, now: datetime) -> str:
    day = now.astimezone(_NY).date().isoformat()
    return f"ms-smoke-{symbol}-{day}"


def _send(
    session: requests.Session,
    method: str,
    url: str,
    *,
    policy: RetryPolicy,
    sleep: Any,
    rng: random.Random,
    timeout: float,
    headers: dict[str, str],
    json: dict[str, Any] | None = None,
    params: dict[str, str] | None = None,
) -> requests.Response:
    return request_with_retry(
        session,
        method,
        url,
        policy=policy,
        sleep=sleep,
        rng=rng,
        timeout=timeout,
        headers=headers,
        json=json,
        params=params,
    )


def run_paper_smoke(
    session: requests.Session,
    key_id: str,
    secret: str,
    *,
    symbol: str,
    far_mult: Decimal,
    policy: RetryPolicy,
    sleep: Any,
    rng: random.Random,
    timeout: float,
) -> str:
    headers = _headers(key_id, secret)
    broker = AlpacaPaper(
        session,
        key_id,
        secret,
        policy=policy,
        sleep=sleep,
        rng=rng,
        timeout=timeout,
    )
    now = broker.clock()
    client_order_id = _client_order_id(symbol, now)
    price_response = _send(
        session,
        "GET",
        f"{DATA_BASE}/v2/stocks/{symbol}/trades/latest",
        policy=policy,
        sleep=sleep,
        rng=rng,
        timeout=timeout,
        headers=headers,
        params={"feed": "iex"},
    )
    if price_response.status_code != 200:
        raise HttpError("GET", price_response.url, price_response.status_code)
    price = Decimal(str(price_response.json()["trade"]["p"]))
    limit = resting_limit(price, far_mult)
    payload = {
        "symbol": symbol,
        "qty": "1",
        "side": "buy",
        "type": "limit",
        "time_in_force": "day",
        "limit_price": str(limit),
        "client_order_id": client_order_id,
    }
    placed = _send(
        session,
        "POST",
        f"{PAPER_BASE}/v2/orders",
        policy=policy,
        sleep=sleep,
        rng=rng,
        timeout=timeout,
        headers=headers,
        json=payload,
    )
    if placed.status_code == 422 and "client_order_id" in placed.text:
        found = _send(
            session,
            "GET",
            f"{PAPER_BASE}/v2/orders:by_client_order_id",
            policy=policy,
            sleep=sleep,
            rng=rng,
            timeout=timeout,
            headers=headers,
            params={"client_order_id": client_order_id},
        )
        if found.status_code != 200:
            raise HttpError("GET", found.url, found.status_code)
        order_id = str(found.json()["id"])
    elif placed.status_code >= 400:
        raise HttpError("POST", f"{PAPER_BASE}/v2/orders", placed.status_code)
    else:
        order_id = str(placed.json()["id"])
    broker.cancel_order(order_id)
    return order_id


def main() -> int:
    key_id = os.environ.get("ALPACA_API_KEY_ID", "")
    secret = os.environ.get("ALPACA_API_SECRET_KEY", "")
    if not key_id or not secret:
        print(
            "ALPACA_API_KEY_ID and ALPACA_API_SECRET_KEY must be set",
            file=sys.stderr,
        )
        return 1
    cfg = load_config()
    setup = cfg["setup"]
    data = cfg["data"]
    policy = RetryPolicy.from_config(cfg)
    order_id = run_paper_smoke(
        requests.Session(),
        key_id,
        secret,
        symbol=str(setup["verify_probe_symbol"]),
        far_mult=Decimal(str(setup["verify_far_mult"])),
        policy=policy,
        sleep=lambda _seconds: None,
        rng=random.SystemRandom(),
        timeout=float(data["http_timeout_seconds"]),
    )
    print(f"paper smoke cancelled {order_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
