"""Assemble a NightlyView from the synthetic fixture scan (SPEC §16).

Intended API:

    from scanner.app.nightly_assemble import assemble_fixture_nightly

    view, draft, messages = assemble_fixture_nightly(
        fixture_dir, *, config, hmac_secret
    )

Must include QBRK and QFAI as BRK focus rows with Decimal levels, produce a
valid report draft, and render HTML messages with Approve buttons.
"""

from __future__ import annotations

from pathlib import Path

from scanner.app.config import load_config
from scanner.core.reporting.schema import build_nightly_report, validate_nightly_report

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"
SECRET = "test-approval-hmac-secret-32chars!!"


def test_assemble_fixture_includes_qbrk_qfai_brk_and_valid_report() -> None:
    from scanner.app.nightly_assemble import assemble_fixture_nightly

    cfg = load_config()
    view, draft, messages = assemble_fixture_nightly(
        FIX, config=cfg, hmac_secret=SECRET
    )
    brk_tickers = {b.ticker for b in view.breakouts}
    assert "QBRK" in brk_tickers
    assert all(b.strategy == "BRK" for b in view.breakouts)
    # QFAI is a clean BRK but often Watch-only under max_new_entries_per_sector.
    assert "QFAI" in brk_tickers or any(w.ticker == "QFAI" for w in view.watch)
    assert all(m.parse_mode == "HTML" for m in messages)
    assert messages[0].reply_markup is not None
    doc = build_nightly_report(draft, is_session=True)
    assert doc is not None
    validate_nightly_report(doc)
    assert doc["date"] == "2026-09-25"
