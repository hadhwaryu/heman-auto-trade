"""Post one dry-run FOCUS ticket to the Telegram test chat (no broker).

Fails closed if required secrets are missing. Persists a pending approval under
``DRY_RUN_STATE_ROOT`` (default ``state``) for a later approve/skip tap.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import requests

from scanner.app.config import load_config
from scanner.app.dry_run_pending_store import save_pending
from scanner.app.dry_run_ticket_message import DryRunTicket, render_dry_run_message

TELEGRAM_BASE = "https://api.telegram.org"

DEFAULT_TICKET = DryRunTicket(
    approval_id="dry-qbrk-1",
    ticker="QBRK",
    strategy="BRK",
    buy="52.50",
    stop="47.50",
    target="55.00",
    shares=100,
)


def required_env() -> tuple[str, ...]:
    return ("TELEGRAM_BOT_TOKEN", "TELEGRAM_TEST_CHAT_ID", "APPROVAL_HMAC_SECRET")


def main() -> int:
    env = {name: os.environ.get(name, "") for name in required_env()}
    missing = [name for name, value in env.items() if not value]
    if missing:
        print("missing " + ", ".join(missing), file=sys.stderr)
        return 1

    state_root = Path(os.environ.get("DRY_RUN_STATE_ROOT", "state"))
    timeout = float(load_config()["data"]["http_timeout_seconds"])
    payload = render_dry_run_message(
        DEFAULT_TICKET,
        hmac_secret=env["APPROVAL_HMAC_SECRET"],
    )

    session = requests.Session()
    response = session.post(
        f"{TELEGRAM_BASE}/bot{env['TELEGRAM_BOT_TOKEN']}/sendMessage",
        json={
            "chat_id": env["TELEGRAM_TEST_CHAT_ID"],
            "parse_mode": payload["parse_mode"],
            "text": payload["text"],
            "reply_markup": payload["reply_markup"],
        },
        timeout=timeout,
        allow_redirects=False,
    )
    if response.status_code != 200 or not response.json().get("ok"):
        print(
            f"telegram sendMessage failed: HTTP {response.status_code}",
            file=sys.stderr,
        )
        return 1

    save_pending(state_root, DEFAULT_TICKET)
    print(f"dry-run ticket posted: {DEFAULT_TICKET.approval_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
