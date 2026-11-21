"""Minimal Telegram sendMessage helper for job orchestration (until T10 Messenger)."""

from __future__ import annotations

from typing import Any

import requests


def send_message(
    session: requests.Session,
    *,
    token: str,
    chat_id: str,
    text: str,
    timeout: float,
) -> None:
    response = session.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text},
        timeout=timeout,
        allow_redirects=False,
    )
    if response.status_code != 200:
        raise RuntimeError(f"telegram sendMessage failed: HTTP {response.status_code}")
    body: dict[str, Any] = response.json()
    if not body.get("ok"):
        raise RuntimeError("telegram sendMessage failed: ok=false")
