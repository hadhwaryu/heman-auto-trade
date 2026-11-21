"""Job failure notices (SPEC §16.2, §21)."""

from __future__ import annotations


def format_scan_failed(job: str, reason: str) -> str:
    return f"SCAN FAILED: {job} {reason}"
