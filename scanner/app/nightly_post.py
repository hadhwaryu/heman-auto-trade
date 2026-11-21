"""Nightly Telegram posting (SPEC §16).

Two entry points:
- ``post_nightly`` — low-level HTTP send of rendered HTML messages (T10 dry-run /
  contract path). Reads bot token and chat ids from the environment.
- ``post_nightly_message`` — orchestration hook used by ``scanner.app.nightly``
  (T12). Accepts a messenger + optional ``render`` callable; without a render
  hook it posts a short placeholder so ``workflow_dispatch`` can prove delivery
  before the full scan builds a ``NightlyView``.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any, Protocol

import requests

from scanner.app.config import load_config
from scanner.core.reporting.render import RenderedMessage


class _Messenger(Protocol):
    def send(self, chat_id: str, text: str) -> None: ...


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


def post_nightly_message(
    *,
    messenger: _Messenger,
    chat_id: str,
    session_day: date,
    config: Mapping[str, Any],
    render: Callable[..., str] | None = None,
) -> str:
    """Post the nightly message text via ``messenger``.

    ``render`` is the hook that turns a finished scan into HTML. Until the full
    nightly scan pipeline wires ``render_nightly``, a dated placeholder is sent
    so Actions can prove delivery to the test chat.
    """
    del config  # full pipeline will read telegram/reporting thresholds here
    if render is not None:
        text = render(session_day=session_day)
    else:
        text = (
            f"⚠️ Nightly placeholder {session_day.isoformat()} "
            "(scan → NightlyView → render_nightly not wired yet)"
        )
    messenger.send(chat_id, text)
    return text
