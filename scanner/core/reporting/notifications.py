"""SPEC §16.2 notification message strings (pure core)."""

from __future__ import annotations

from decimal import Decimal

_PREFIXES: dict[str, str] = {
    "placed": "✅ PLACED",
    "expired": "⌛ EXPIRED",
    "filled": "🟢 FILLED",
    "t1_hit": "🎯 T1 hit",
    "stopped": "🔻 STOPPED",
    "no_scan": "⚠️ No scan tonight",
}


def notification_text(kind: str, **details: object) -> str:
    if kind in _PREFIXES:
        return _PREFIXES[kind]
    if kind == "rejected":
        reason = str(details.get("reason", ""))
        return f"❌ REJECTED: {reason}"
    if kind == "closed":
        r = details.get("r")
        if not isinstance(r, Decimal):
            raise TypeError("r must be Decimal")
        sign = "+" if r >= 0 else ""
        return f"🏁 CLOSED {sign}{format(r, '.1f')}R"
    if kind == "unprotected":
        ticker = str(details.get("ticker", ""))
        return f"⚠️ UNPROTECTED {ticker}"
    if kind == "protection_restored":
        ticker = str(details.get("ticker", ""))
        return f"🚨 PROTECTION RESTORED {ticker}"
    if kind == "reconcile_mismatch":
        text = str(details.get("details", ""))
        return f"🚨 RECONCILE MISMATCH: {text}"
    if kind == "scan_failed":
        job = str(details.get("job", ""))
        reason = str(details.get("reason", ""))
        return f"SCAN FAILED: {job} {reason}"
    if kind == "renewed":
        done_raw = details.get("done", 0)
        limit_raw = details.get("limit", 0)
        if not isinstance(done_raw, (int, str)):
            raise TypeError("done must be int or str")
        if not isinstance(limit_raw, (int, str)):
            raise TypeError("limit must be int or str")
        return f"♻️ Renewed {int(done_raw)}/{int(limit_raw)}"
    raise ValueError(f"unknown notification kind: {kind}")
