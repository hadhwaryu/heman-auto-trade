"""Non-xfail contract for ``scanner.app.dry_run.run_dry_run`` (TASKS T0/T4, SPEC §8).

``tests/regression/test_dry_run.py`` stays ``xfail`` until the full fixture suite
matches. This file is the import that must fail until the function exists, then
lock the contract keys and the QBRK / QFAI PAPER BRK alerts on the synthetic
fixture (scan date 2026-09-25).

Contract, from the regression module and TASKS.md:

    run_dry_run(fixture_dir: Path) -> dict

    keys: scan_date, alerts[{ticker, strategy, state, tags}],
          rejected, forming, movers, ep, dep
"""

from __future__ import annotations

from pathlib import Path

FIX = Path(__file__).resolve().parents[2] / "fixtures" / "synthetic"
SCAN_DATE = "2026-09-25"
CONTRACT_KEYS = {"scan_date", "alerts", "rejected", "forming", "movers", "ep", "dep"}


def test_run_dry_run_contract_keys_and_scan_date() -> None:
    from scanner.app.dry_run import run_dry_run

    result = run_dry_run(FIX)
    assert set(result) >= CONTRACT_KEYS
    assert result["scan_date"] == SCAN_DATE


def test_qbrk_and_qfai_have_one_paper_brk_alert() -> None:
    """QBRK.md / QFAI.md: clean momentum breakout → one PAPER BRK alert each."""
    from scanner.app.dry_run import run_dry_run

    result = run_dry_run(FIX)
    for ticker in ("QBRK", "QFAI"):
        got = [
            alert
            for alert in result["alerts"]
            if alert["ticker"] == ticker and alert["strategy"] == "BRK"
        ]
        assert len(got) == 1, ticker
        assert got[0]["state"] == "PAPER"
        assert isinstance(got[0]["tags"], list)
