"""T5 catalyst detection on the synthetic fixture suite (TASKS.md T5 Done-when; SPEC §7).

The dry-run file still xfails these outcomes. This test runs the plugins on the same
bars and records, so a wrong reject reason or a listed name left unexplained fails here.
"""

from __future__ import annotations

from functools import cache

import pytest

from scanner.core.strategies.catalyst import dep, ep2
from scanner.core.strategies.catalyst.ep_detect import scan_dep, scan_session
from tests.fakes.breakout import context
from tests.fakes.catalyst import AS_OF_TS, load_synthetic_catalyst
from tests.regression.test_features_on_synthetic import CFG, EXPECTED, SCAN, history, table

DRY = EXPECTED["expected_dry_run"]


@cache
def _records() -> dict[str, object]:
    return load_synthetic_catalyst()


@cache
def ep_found() -> dict[str, object]:
    rec = _records()
    return scan_session(
        table(),
        history(),
        as_of=SCAN,
        as_of_ts=AS_OF_TS,
        earnings=rec["earnings"],  # type: ignore[arg-type]
        filings=rec["filings"],  # type: ignore[arg-type]
        disclosures=rec["disclosures"],  # type: ignore[arg-type]
        news=rec["news"],  # type: ignore[arg-type]
        growth=rec["growth"],  # type: ignore[arg-type]
        classifier=rec["classifier"],  # type: ignore[arg-type]
        cfg=CFG,
    )


@cache
def dep_found() -> dict[str, object]:
    rec = _records()
    return scan_dep(
        table(),
        history(),
        as_of=SCAN,
        as_of_ts=AS_OF_TS,
        earnings=rec["earnings"],  # type: ignore[arg-type]
        filings=rec["filings"],  # type: ignore[arg-type]
        disclosures=rec["disclosures"],  # type: ignore[arg-type]
        news=rec["news"],  # type: ignore[arg-type]
        growth=rec["growth"],  # type: ignore[arg-type]
        classifier=rec["classifier"],  # type: ignore[arg-type]
        cfg=CFG,
    )


def _plugin_ctx():
    rec = _records()
    return context(
        "catalyst.ep2",
        history(),
        earnings=rec["earnings"],
        filings=rec["filings"],
        disclosures=rec["disclosures"],
        news=rec["news"],
        growth=rec["growth"],
        classifier=rec["classifier"],
        as_of_ts=AS_OF_TS,
        upcoming_sessions=[SCAN],
    )


@pytest.mark.parametrize("ticker", ["QNEG", "QHOT", "QSYM", "QUNX", "QSML"])
def test_synthetic_ep_status_matches_the_fixture(ticker: str) -> None:
    want = DRY["ep"][ticker]
    got = ep_found()[ticker]
    assert got.status == want["status"]  # type: ignore[attr-defined]
    assert got.failed_rule == want["failed_rule"]  # type: ignore[attr-defined]
    assert set(want["tags"]) <= set(got.tags)  # type: ignore[attr-defined]
    if want["catalyst"] is not None:
        assert got.catalyst == want["catalyst"]  # type: ignore[attr-defined]


def test_qhot_qsml_qsym_and_qunx_are_not_ep2_tickets() -> None:
    found = {c.ticker for c in ep2.PLUGIN.detect(table(), _plugin_ctx())}
    assert "QNEG" in found
    assert not found & {"QHOT", "QSYM", "QUNX", "QSML"}


def test_synthetic_dep_status_is_base_ready_or_failed() -> None:
    found = dep_found()
    assert found["QDEL"].status == "BASE READY"  # type: ignore[attr-defined]
    assert found["QFLD"].status == "FAILED"  # type: ignore[attr-defined]
    tickets = {c.ticker for c in dep.PLUGIN.detect(table(), _plugin_ctx())}
    assert "QDEL" in tickets
    assert "QFLD" not in tickets
