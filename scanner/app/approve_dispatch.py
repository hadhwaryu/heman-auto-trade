"""A tap with no stored ticket is rejected. No broker call (SPEC §12.1, §12.2).

Pending approvals arrive with a later task. Until then the dispatch still answers
Telegram, and it never reads the Alpaca keys.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import requests

from scanner.app.config import load_config

TELEGRAM_BASE = "https://api.telegram.org"
REJECTED = "\u274c REJECTED: no pending approval"


def notify_rejected(
    session: requests.Session,
    *,
    token: str,
    chat_id: str,
    timeout: float,
) -> None:
    response = session.post(
        f"{TELEGRAM_BASE}/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": REJECTED},
        timeout=timeout,
        allow_redirects=False,
    )
    if response.status_code != 200 or not response.json().get("ok"):
        raise RuntimeError(f"reject notice failed: HTTP {response.status_code}")


def approval_id_from_event(event: dict[str, Any]) -> str:
    payload = event.get("client_payload")
    if not isinstance(payload, dict):
        raise ValueError("client_payload must be an object")
    approval_id = str(payload.get("approval_id", "")).strip()
    if not approval_id:
        raise ValueError("approval id is required")
    return approval_id


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    missing = [
        name
        for name, value in (
            ("TELEGRAM_BOT_TOKEN", token),
            ("TELEGRAM_CHAT_ID", chat_id),
            ("GITHUB_EVENT_PATH", event_path),
        )
        if not value
    ]
    if missing:
        print("missing " + ", ".join(missing), file=sys.stderr)
        return 1
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    approval_id_from_event(event)
    timeout = float(load_config()["data"]["http_timeout_seconds"])
    notify_rejected(requests.Session(), token=token, chat_id=chat_id, timeout=timeout)
    print(REJECTED)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
