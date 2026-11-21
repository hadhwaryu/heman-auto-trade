"""Handle approval dispatch: dry-run notices or reject when nothing is pending.

Never reads Alpaca keys. Dry-run approvals update local state only.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import requests

from scanner.app.config import load_config
from scanner.app.dry_run_pending_store import load_pending, update_pending_state

TELEGRAM_BASE = "https://api.telegram.org"
REJECTED = "\u274c REJECTED: no pending approval"
DRY_RUN_APPROVED = "\u2705 DRY-RUN approved — no broker order placed"
DRY_RUN_SKIPPED = "\u23ed\ufe0f DRY-RUN skipped — no broker order placed"


def notify_text(
    session: requests.Session,
    *,
    token: str,
    chat_id: str,
    text: str,
    timeout: float,
) -> None:
    response = session.post(
        f"{TELEGRAM_BASE}/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text},
        timeout=timeout,
        allow_redirects=False,
    )
    if response.status_code != 200 or not response.json().get("ok"):
        raise RuntimeError(f"telegram notice failed: HTTP {response.status_code}")


def notify_rejected(
    session: requests.Session,
    *,
    token: str,
    chat_id: str,
    timeout: float,
) -> None:
    notify_text(session, token=token, chat_id=chat_id, text=REJECTED, timeout=timeout)


def approval_id_from_event(event: dict[str, Any]) -> str:
    payload = event.get("client_payload")
    if not isinstance(payload, dict):
        raise ValueError("client_payload must be an object")
    approval_id = str(payload.get("approval_id", "")).strip()
    if not approval_id:
        raise ValueError("approval id is required")
    return approval_id


def action_from_event(event: dict[str, Any]) -> str:
    payload = event.get("client_payload")
    if not isinstance(payload, dict):
        return "approve"
    action = str(payload.get("action", "approve")).strip().lower()
    return action if action in {"approve", "skip"} else "approve"


def chat_id_from_event(event: dict[str, Any], fallback: str) -> str:
    """Prefer the chat that tapped (Worker sends chat_id); else Actions secret."""
    payload = event.get("client_payload")
    if isinstance(payload, dict):
        tapped = str(payload.get("chat_id", "")).strip()
        if tapped:
            return tapped
    return fallback


def main() -> int:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    fallback_chat = os.environ.get("TELEGRAM_CHAT_ID", "")
    event_path = os.environ.get("GITHUB_EVENT_PATH", "")
    state_root = Path(os.environ.get("DRY_RUN_STATE_ROOT", "state"))
    missing = [
        name
        for name, value in (
            ("TELEGRAM_BOT_TOKEN", token),
            ("TELEGRAM_CHAT_ID", fallback_chat),
            ("GITHUB_EVENT_PATH", event_path),
        )
        if not value
    ]
    if missing:
        print("missing " + ", ".join(missing), file=sys.stderr)
        return 1
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    approval_id = approval_id_from_event(event)
    action = action_from_event(event)
    chat_id = chat_id_from_event(event, fallback_chat)
    timeout = float(load_config()["data"]["http_timeout_seconds"])
    session = requests.Session()
    pending = load_pending(state_root, approval_id)
    if pending is None or pending.kind != "dry_run" or pending.state != "PENDING":
        notify_rejected(session, token=token, chat_id=chat_id, timeout=timeout)
        print(REJECTED)
        return 0
    if action == "skip":
        update_pending_state(state_root, approval_id, "SKIPPED")
        notify_text(session, token=token, chat_id=chat_id, text=DRY_RUN_SKIPPED, timeout=timeout)
        print(DRY_RUN_SKIPPED)
        return 0
    update_pending_state(state_root, approval_id, "APPROVED")
    notify_text(session, token=token, chat_id=chat_id, text=DRY_RUN_APPROVED, timeout=timeout)
    print(DRY_RUN_APPROVED)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
