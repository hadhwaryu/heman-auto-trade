"""setup-telegram-discover (SPEC §25 item 2): print the chat IDs of the groups the bot is in.

Reads getUpdates, which only works before the webhook is set. Never prints the token.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from typing import Any

import requests

TELEGRAM_BASE = "https://api.telegram.org"
_CHAT_SOURCES = ("message", "edited_message", "channel_post", "my_chat_member")
_TIMEOUT = 30


class WebhookActiveError(Exception):
    """getUpdates is unavailable while a webhook is set (HTTP 409)."""


def extract_chats(updates: Mapping[str, Any]) -> list[dict[str, Any]]:
    chats: dict[int, dict[str, Any]] = {}
    for update in updates.get("result", []):
        for source in _CHAT_SOURCES:
            chat = (update.get(source) or {}).get("chat")
            if chat:
                title = chat.get("title") or chat.get("first_name") or ""
                chats[int(chat["id"])] = {
                    "id": int(chat["id"]),
                    "title": str(title),
                    "type": str(chat.get("type", "")),
                }
    return sorted(chats.values(), key=lambda c: c["title"])


def fetch_updates(session: requests.Session, token: str) -> dict[str, Any]:
    try:
        response = session.get(f"{TELEGRAM_BASE}/bot{token}/getUpdates", timeout=_TIMEOUT)
    except requests.RequestException as exc:
        raise RuntimeError(f"getUpdates failed: {type(exc).__name__}") from None
    if response.status_code == 409:
        raise WebhookActiveError("getUpdates is unavailable while a webhook is set")
    if response.status_code != 200:
        raise RuntimeError(f"getUpdates failed: HTTP {response.status_code}")
    body: dict[str, Any] = response.json()
    return body


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    session: requests.Session | None = None,
) -> int:
    argparse.ArgumentParser(description="SPEC §25 setup-telegram-discover").parse_args(argv)
    env = os.environ if env is None else env
    token = env.get("TELEGRAM_BOT_TOKEN", "")
    if not token:
        print("TELEGRAM_BOT_TOKEN is not set", file=sys.stderr)
        return 1
    session = requests.Session() if session is None else session
    try:
        updates = fetch_updates(session, token)
    except WebhookActiveError:
        print(
            "A webhook is set, so getUpdates is blocked. Chat IDs can only be discovered "
            "before setup-set-webhook runs.",
            file=sys.stderr,
        )
        return 1
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    chats = extract_chats(updates)
    if not chats:
        print("No chats found. Send /start in each group (Scanner, Scanner Test), then rerun.")
        return 0
    for chat in chats:
        print(f"{chat['title']} ({chat['type']}): {chat['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
