"""SPEC §16.2 / §21: SCAN FAILED: <job> <reason> on any job failure."""

from __future__ import annotations

from scanner.app.failure_notice import format_scan_failed


def test_format_includes_job_and_reason() -> None:
    assert format_scan_failed("nightly", "timeout") == "SCAN FAILED: nightly timeout"


def test_format_preserves_multiword_reason() -> None:
    assert (
        format_scan_failed("preopen", "broker 429 after retries")
        == "SCAN FAILED: preopen broker 429 after retries"
    )
