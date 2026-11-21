"""Render a dry-run FOCUS ticket with HMAC-signed Telegram buttons.

Pure helpers: no network. Secrets are used only to sign callback data and must
never appear in the message text.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DryRunTicket:
    approval_id: str
    ticker: str
    strategy: str
    buy: str
    stop: str
    target: str
    shares: int


# Telegram inline keyboard callback_data is at most 64 bytes. Full SHA-256 hex is
# already 64 bytes, so button payloads use a truncated MAC (still HMAC-SHA256).
CALLBACK_HMAC_HEX_LEN = 16


def sign_approval_id(secret: str, approval_id: str) -> str:
    return hmac.new(
        secret.encode("utf-8"),
        approval_id.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def callback_mac(secret: str, approval_id: str) -> str:
    return sign_approval_id(secret, approval_id)[:CALLBACK_HMAC_HEX_LEN]


def callback_data(action: str, approval_id: str, secret: str) -> str:
    if action not in {"approve", "skip", "chart"}:
        raise ValueError(f"unsupported action: {action}")
    if action == "chart":
        return f"chart:{approval_id}"
    data = f"{action}:{approval_id}:{callback_mac(secret, approval_id)}"
    if len(data.encode("utf-8")) > 64:
        raise ValueError("callback_data exceeds Telegram's 64-byte limit")
    return data


def render_dry_run_message(ticket: DryRunTicket, *, hmac_secret: str) -> dict[str, Any]:
    text = (
        "<b>DRY-RUN ticket</b> (no broker)\n"
        f"<pre>"
        f"{ticket.ticker}  {ticket.strategy}\n"
        f"BUY {ticket.buy}  STOP {ticket.stop}\n"
        f"TGT {ticket.target}  SH {ticket.shares}\n"
        f"</pre>"
        f"id <code>{ticket.approval_id}</code>"
    )
    return {
        "parse_mode": "HTML",
        "text": text,
        "reply_markup": {
            "inline_keyboard": [
                [
                    {
                        "text": "✅ Approve",
                        "callback_data": callback_data("approve", ticket.approval_id, hmac_secret),
                    },
                    {
                        "text": "⏭ Skip",
                        "callback_data": callback_data("skip", ticket.approval_id, hmac_secret),
                    },
                    {
                        "text": "📈 Chart",
                        "callback_data": callback_data("chart", ticket.approval_id, hmac_secret),
                    },
                ]
            ]
        },
    }
