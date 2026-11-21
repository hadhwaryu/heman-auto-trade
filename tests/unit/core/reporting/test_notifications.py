"""SPEC §16.2 notification strings. Prefixes are exact, including emoji code points.

``♻️`` is U+267B U+FE0F. ``⚠️`` is U+26A0 U+FE0F.

Expected import:
    scanner.core.reporting.notifications.notification_text

``notification_text(kind, **details) -> str``

§12.5 shows a renewal as ``♻️ Renewed 2/3`` and §16.2 lists ``♻️ RENEWED``.
The renewal test only requires the emoji prefix and ``2/3`` (PROGRESS).
A positive close is ``🏁 CLOSED +1.5R`` (sign, one decimal, R). A float R
raises TypeError. An unknown kind raises ValueError.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from scanner.core.reporting.notifications import notification_text


@pytest.mark.parametrize(
    ("kind", "expected"),
    [
        ("placed", "✅ PLACED"),
        ("expired", "⌛ EXPIRED"),
        ("filled", "🟢 FILLED"),
        ("t1_hit", "🎯 T1 hit"),
        ("stopped", "🔻 STOPPED"),
        ("no_scan", "⚠️ No scan tonight"),
    ],
)
def test_notification_prefixes_match_section_16_2(kind: str, expected: str) -> None:
    assert notification_text(kind) == expected


def test_rejected_includes_the_reason() -> None:
    assert notification_text("rejected", reason="GAPPED ABOVE LIMIT") == (
        "❌ REJECTED: GAPPED ABOVE LIMIT"
    )


def test_closed_formats_a_positive_r_with_one_decimal() -> None:
    assert notification_text("closed", r=Decimal("1.5")) == "🏁 CLOSED +1.5R"
    assert notification_text("closed", r=Decimal("10")) == "🏁 CLOSED +10.0R"


def test_unprotected_and_restored_name_the_ticker() -> None:
    assert notification_text("unprotected", ticker="QBRK") == "⚠️ UNPROTECTED QBRK"
    assert notification_text("protection_restored", ticker="QBRK") == (
        "🚨 PROTECTION RESTORED QBRK"
    )
    assert notification_text("reconcile_mismatch", details="stop qty") == (
        "🚨 RECONCILE MISMATCH: stop qty"
    )


def test_warning_emoji_uses_the_variation_selector() -> None:
    text = notification_text("no_scan")
    assert "\u26a0\ufe0f" in text


def test_scan_failed_names_the_job_and_the_reason() -> None:
    assert notification_text("scan_failed", job="nightly", reason="data timeout") == (
        "SCAN FAILED: nightly data timeout"
    )


def test_renewed_carries_the_emoji_and_the_fraction() -> None:
    text = notification_text("renewed", done=2, limit=3)
    assert text.startswith("\u267b\ufe0f")
    assert "2/3" in text


def test_unknown_notification_is_rejected() -> None:
    with pytest.raises(ValueError):
        notification_text("nope")


def test_closed_rejects_a_float() -> None:
    with pytest.raises(TypeError):
        notification_text("closed", r=1.5)
