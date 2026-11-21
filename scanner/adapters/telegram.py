"""Telegram Bot API sendMessage adapter (SPEC §16, §21)."""

from __future__ import annotations

import random
from collections.abc import Callable
from typing import Any

import requests

from scanner.adapters.http import HttpError, RetryPolicy, request_with_retry


class TelegramMessenger:
    def __init__(
        self,
        session: requests.Session,
        token: str,
        *,
        policy: RetryPolicy,
        sleep: Callable[[float], None],
        rng: random.Random,
        timeout: float,
    ) -> None:
        self._session = session
        self._token = token
        self._policy = policy
        self._sleep = sleep
        self._rng = rng
        self._timeout = timeout
        self._url = f"https://api.telegram.org/bot{token}/sendMessage"

    def send(
        self,
        chat_id: str,
        text: str,
        *,
        parse_mode: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> int:
        body: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
        }
        if reply_markup is not None:
            body["reply_markup"] = reply_markup
        safe_url = "https://api.telegram.org/bot/sendMessage"
        try:
            response = request_with_retry(
                self._session,
                "POST",
                self._url,
                policy=self._policy,
                sleep=self._sleep,
                rng=self._rng,
                timeout=self._timeout,
                json=body,
                allow_redirects=False,
            )
        except HttpError as exc:
            raise HttpError("POST", safe_url, exc.status) from exc
        if response.status_code >= 400:
            raise HttpError("POST", safe_url, response.status_code)
        payload = response.json()
        if not payload.get("ok"):
            raise HttpError("POST", safe_url, response.status_code)
        result = payload.get("result") or {}
        return int(result["message_id"])
