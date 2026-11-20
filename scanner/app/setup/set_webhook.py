"""Point the Telegram bot at the Worker and confirm in the test chat (SPEC §25 item 4).

The bot token stays in the request path and never in an error message. Redirects are
not followed, so the token cannot be sent on to another host.
"""

from __future__ import annotations

import os
import sys

import requests

from scanner.app.config import load_config

TELEGRAM_BASE = "https://api.telegram.org"
DONE = "\u2705 Setup complete"


def set_webhook(
    session: requests.Session,
    *,
    token: str,
    webhook_secret: str,
    worker_url: str,
    chat_id: str,
    timeout: float,
) -> None:
    if not worker_url.startswith("https://"):
        raise ValueError("worker URL must be https")
    hook = session.post(
        f"{TELEGRAM_BASE}/bot{token}/setWebhook",
        json={"url": worker_url, "secret_token": webhook_secret},
        timeout=timeout,
        allow_redirects=False,
    )
    if hook.status_code != 200:
        raise RuntimeError(f"setWebhook failed: HTTP {hook.status_code}")
    if not hook.json().get("ok"):
        raise RuntimeError("setWebhook failed")
    message = session.post(
        f"{TELEGRAM_BASE}/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": DONE},
        timeout=timeout,
        allow_redirects=False,
    )
    if message.status_code != 200 or not message.json().get("ok"):
        raise RuntimeError(f"test chat message failed: HTTP {message.status_code}")


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    webhook_secret = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "")
    worker_url = os.environ.get("WORKER_URL", "")
    chat_id = os.environ.get("TELEGRAM_TEST_CHAT_ID", "")
    missing = [
        name
        for name, value in (
            ("TELEGRAM_BOT_TOKEN", token),
            ("TELEGRAM_WEBHOOK_SECRET", webhook_secret),
            ("WORKER_URL", worker_url),
            ("TELEGRAM_TEST_CHAT_ID", chat_id),
        )
        if not value
    ]
    if missing:
        print("missing " + ", ".join(missing), file=sys.stderr)
        return 1
    timeout = float(load_config()["data"]["http_timeout_seconds"])
    set_webhook(
        requests.Session(),
        token=token,
        webhook_secret=webhook_secret,
        worker_url=worker_url,
        chat_id=chat_id,
        timeout=timeout,
    )
    print(DONE)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
