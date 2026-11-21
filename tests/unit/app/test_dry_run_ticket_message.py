"""Dry-run FOCUS ticket render and HMAC button data (R1, R2, R7)."""

from __future__ import annotations

import hashlib
import hmac

from scanner.app.dry_run_ticket_message import (
    DryRunTicket,
    callback_data,
    render_dry_run_message,
    sign_approval_id,
)

HMAC_SECRET = "test-hmac-secret-for-dry-run"
BOT_TOKEN = "123456:AA-fake-bot-token-value-xxxxxxxx"
ALPACA_KEY = "PKTESTfakefakefakefake"
APPROVAL_ID = "dry-qbrk-1"


def _ticket() -> DryRunTicket:
    return DryRunTicket(
        approval_id=APPROVAL_ID,
        ticker="QBRK",
        strategy="BRK",
        buy="52.50",
        stop="47.50",
        target="55.00",
        shares=100,
    )


def test_message_has_ticket_fields_and_three_buttons() -> None:
    payload = render_dry_run_message(_ticket(), hmac_secret=HMAC_SECRET)
    text = payload["text"]
    assert payload["parse_mode"] == "HTML"
    assert "QBRK" in text
    assert "BRK" in text
    assert "52.50" in text
    assert "47.50" in text
    assert "55.00" in text
    assert "100" in text
    rows = payload["reply_markup"]["inline_keyboard"]
    labels = [button["text"] for row in rows for button in row]
    assert labels == ["✅ Approve", "⏭ Skip", "📈 Chart"]


def test_approve_and_skip_callback_hmac_matches_worker_scheme() -> None:
    full = hmac.new(
        HMAC_SECRET.encode("utf-8"),
        APPROVAL_ID.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    expected = full[:16]
    assert sign_approval_id(HMAC_SECRET, APPROVAL_ID) == full
    assert callback_data("approve", APPROVAL_ID, HMAC_SECRET) == (
        f"approve:{APPROVAL_ID}:{expected}"
    )
    assert callback_data("skip", APPROVAL_ID, HMAC_SECRET) == f"skip:{APPROVAL_ID}:{expected}"

    payload = render_dry_run_message(_ticket(), hmac_secret=HMAC_SECRET)
    rows = payload["reply_markup"]["inline_keyboard"]
    buttons = {b["text"]: b["callback_data"] for row in rows for b in row}
    assert buttons["✅ Approve"] == f"approve:{APPROVAL_ID}:{expected}"
    assert buttons["⏭ Skip"] == f"skip:{APPROVAL_ID}:{expected}"
    assert buttons["📈 Chart"].startswith("chart:")
    for data in buttons.values():
        assert len(data.encode("utf-8")) <= 64


def test_rendered_body_contains_no_secret_values() -> None:
    payload = render_dry_run_message(
        _ticket(),
        hmac_secret=HMAC_SECRET,
    )
    blob = str(payload)
    assert HMAC_SECRET not in blob
    assert BOT_TOKEN not in blob
    assert ALPACA_KEY not in blob
    assert "AA-fake-bot-token" not in blob
