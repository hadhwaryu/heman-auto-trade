"""Post rendered nightly messages to Telegram (SPEC §16 dry-run path)."""

from __future__ import annotations

import os
from typing import Any

import requests

from scanner.app.config import load_config
from scanner.core.reporting.render import RenderedMessage


def post_nightly(
    messages: tuple[RenderedMessage, ...],
    *,
    dry_run: bool,
    is_session: bool,
    session: requests.Session,
) -> int:
    if not is_session:
        return 0

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        return 1

    chat_var = "TELEGRAM_TEST_CHAT_ID" if dry_run else "TELEGRAM_CHAT_ID"
    chat_id = os.environ.get(chat_var, "")
    if not chat_id:
        return 1

    timeout = float(load_config()["data"]["http_timeout_seconds"])
    url = f"https://api.telegram.org/bot{token}/sendMessage"

    for message in messages:
        body: dict[str, Any] = {
            "chat_id": chat_id,
            "text": message.text,
            "parse_mode": message.parse_mode,
        }
        if message.reply_markup is not None:
            body["reply_markup"] = message.reply_markup
        try:
            response = session.post(
                url,
                json=body,
                timeout=timeout,
                allow_redirects=False,
            )
        except (requests.ConnectionError, requests.Timeout):
            return 1
        if response.status_code >= 400:
            return 1
        try:
            payload = response.json()
        except ValueError:
            return 1
        if not payload.get("ok"):
            return 1

    return 0
