"""Dry-run regression over the synthetic fixture suite (TASKS.md T0, T4, T5).

Every test here is xfail(strict) until the pipeline lands in T4/T5. Expected results come
from TASKS.md's fixture table and SPEC §4, §7, §8; the per-stock arithmetic is in
tests/fixtures/synthetic/cases/*.md and is checked by test_synthetic_integrity.py.

Contract (implemented in T4/T5):
    from scanner.app.dry_run import run_dry_run
    run_dry_run(fixture_dir: Path) -> dict with keys
      scan_date, alerts[{ticker, strategy, state, tags}] (display order),
      rejected{ticker: {strategy_or_"UNIVERSE": [failed rule codes]}},
      forming[ticker], movers[ticker],
      ep{ticker: {status, catalyst, tags, failed_rule}},
      dep{ticker: "TRACKING"|"BASE READY"|"FAILED"}
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import pytest

pytestmark = pytest.mark.xfail(strict=True, reason="pipeline lands in T4/T5")

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"
SCAN_DATE = "2026-09-25"
NAMED = [
    "QBRK",
    "QFAI",
    "QERN",
    "QLSE",
    "QVOL",
    "QMEG",
    "QTHN",
    "QEXT",
    "QNEG",
    "QHOT",
    "QSYM",
    "QUNX",
    "QSML",
    "QDEL",
    "QFLD",
]


@cache
def _run() -> dict:
    from scanner.app.dry_run import run_dry_run

    return run_dry_run(FIX)


def result() -> dict:
    return _run()


def fillers() -> list[str]:
    return json.loads((FIX / "expected.json").read_text())["fillers"]


def alerts_for(ticker: str, strategy: str | None = None) -> list[dict]:
    return [
        a
        for a in result()["alerts"]
        if a["ticker"] == ticker and (strategy is None or a["strategy"] == strategy)
    ]


def alert_index(ticker: str, strategy: str) -> int:
    for i, a in enumerate(result()["alerts"]):
        if a["ticker"] == ticker and a["strategy"] == strategy:
            return i
    raise AssertionError(f"no {strategy} alert for {ticker}")


# --------------------------------------------------------------------------- contract
def test_result_has_the_contract_keys_and_scan_date():
    r = result()
    assert {"scan_date", "alerts", "rejected", "forming", "movers", "ep", "dep"} <= set(r)
    assert r["scan_date"] == SCAN_DATE


# --------------------------------------------------------------------------- BRK (T4)
@pytest.mark.parametrize("ticker", ["QBRK", "QFAI", "QERN"])
def test_clean_breakouts_have_a_paper_brk_alert(ticker):
    got = alerts_for(ticker, "BRK")
    assert len(got) == 1
    assert got[0]["state"] == "PAPER"


def test_qern_is_tagged_earnings_soon():
    (a,) = alerts_for("QERN", "BRK")
    assert "EARNINGS SOON" in a["tags"]


@pytest.mark.parametrize("ticker", ["QBRK", "QFAI"])
def test_clean_breakouts_without_near_earnings_are_not_tagged_earnings_soon(ticker):
    (a,) = alerts_for(ticker, "BRK")
    assert "EARNINGS SOON" not in a["tags"]


def test_qern_is_sorted_after_qbrk_and_qfai():
    qern = alert_index("QERN", "BRK")
    assert qern > alert_index("QBRK", "BRK")
    assert qern > alert_index("QFAI", "BRK")


def test_qlse_is_rejected_for_depth_and_listed_in_forming():
    r = result()
    assert "depth" in r["rejected"]["QLSE"]["BRK"]
    assert "QLSE" in r["forming"]
    assert not alerts_for("QLSE", "BRK")


@pytest.mark.parametrize(
    "ticker,rules",
    [
        ("QVOL", ["dry_up"]),
        ("QMEG", ["adr"]),
        ("QEXT", ["not_extended"]),
    ],
)
def test_breakout_rejected_for_exactly_its_designed_rule(ticker, rules):
    assert result()["rejected"][ticker]["BRK"] == rules
    assert not alerts_for(ticker, "BRK")


def test_qthn_is_rejected_by_the_universe_for_price_only():
    r = result()
    assert r["rejected"]["QTHN"] == {"UNIVERSE": ["price"]}
    assert not alerts_for("QTHN")


# --------------------------------------------------------------------------- EP (T5)
def test_qneg_is_a_confirmed_earnings_ep_with_its_tags():
    ep = result()["ep"]["QNEG"]
    assert ep["status"] == "CONFIRMED"
    assert ep["catalyst"] == "EARNINGS"
    assert {"NEGLECTED", "BIG GROWTH", "9M"} <= set(ep["tags"])
    assert ep["failed_rule"] is None


def test_qneg_has_an_ep2_alert():
    got = alerts_for("QNEG", "EP2")
    assert len(got) == 1
    assert got[0]["state"] == "PAPER"


def test_qhot_fails_hold_and_is_tagged_extended():
    ep = result()["ep"]["QHOT"]
    assert ep["status"] == "REJECTED"
    assert ep["failed_rule"] == "hold"
    assert "EXTENDED" in ep["tags"]
    assert not alerts_for("QHOT", "EP2")


def test_qsym_is_listed_as_sympathy():
    ep = result()["ep"]["QSYM"]
    assert ep["status"] == "LISTED"
    assert ep["catalyst"] == "SYMPATHY"


def test_qunx_is_listed_as_unexplained():
    ep = result()["ep"]["QUNX"]
    assert ep["status"] == "LISTED"
    assert ep["catalyst"] == "UNEXPLAINED"


def test_qsml_is_rejected_on_gap():
    ep = result()["ep"]["QSML"]
    assert ep["status"] == "REJECTED"
    assert ep["failed_rule"] == "gap"
    assert not alerts_for("QSML", "EP2")


# --------------------------------------------------------------------------- DEP (T5)
def test_qdel_is_base_ready_with_a_dep_alert():
    assert result()["dep"]["QDEL"] == "BASE READY"
    got = alerts_for("QDEL", "DEP")
    assert len(got) == 1
    assert got[0]["state"] == "PAPER"


def test_qfld_failed_and_has_no_dep_alert():
    assert result()["dep"]["QFLD"] == "FAILED"
    assert not alerts_for("QFLD", "DEP")


# --------------------------------------------------------------------------- global
def test_every_alert_ticker_is_a_named_stock():
    for a in result()["alerts"]:
        assert a["ticker"] in NAMED, a


def test_alert_fields_are_valid():
    for a in result()["alerts"]:
        assert a["strategy"] in ("BRK", "LBO", "VCP", "EP2", "DEP")
        assert a["state"] in ("PAPER", "SHADOW")
        assert isinstance(a["tags"], list)


def test_no_filler_appears_in_any_output():
    r = result()
    f = set(fillers())
    assert len(f) >= 60
    assert not f & {a["ticker"] for a in r["alerts"]}
    assert not f & set(r["forming"])
    assert not f & set(r["movers"])
    assert not f & set(r["ep"])
    assert not f & set(r["dep"])


def test_breakout_and_dep_shaped_stocks_are_not_movers():
    # Day change < 4% and volume < 2 x ADV today for all of these (cases/*.md).
    movers = set(result()["movers"])
    for t in ["QBRK", "QFAI", "QERN", "QLSE", "QVOL", "QMEG", "QEXT", "QDEL", "QFLD", "QTHN"]:
        assert t not in movers, t


def test_no_lbo_or_vcp_alert_for_any_breakout_fixture():
    # Every breakout base is 6-13 sessions: below VCP's 15 and LBO's 31.
    for a in result()["alerts"]:
        assert a["strategy"] not in ("LBO", "VCP"), a
