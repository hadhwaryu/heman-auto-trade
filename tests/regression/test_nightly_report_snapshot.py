"""SPEC §16.4 nightly report snapshot.

Expected import:
    scanner.core.reporting.schema.build_nightly_report
    scanner.core.reporting.schema.dumps_nightly_report
    scanner.core.reporting.schema.validate_nightly_report
    scanner.core.reporting.schema.ReportDraft
    scanner.core.reporting.schema.ReportTicket

``dumps_nightly_report`` is ``json.dumps(..., indent=2, sort_keys=True, ensure_ascii=False)``
plus a trailing newline. Decimal fields are ``format(d, "f")`` strings. None is null.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

from scanner.core.reporting.schema import (
    ReportDraft,
    ReportTicket,
    build_nightly_report,
    dumps_nightly_report,
    validate_nightly_report,
)

SNAP = Path(__file__).resolve().parent / "snapshots" / "t10_nightly_report.json"
D = Decimal


def _draft() -> ReportDraft:
    ticket = ReportTicket(
        ticker="QNEG",
        strategy="EP2",
        pivot=D("12.40"),
        tier="High",
        checklist=(("gap", True),),
        confidence_total=D("80"),
        confidence_parts=(("news", D("20")),),
        buy_stop=D("12.40"),
        limit=D("12.80"),
        stop_loss=D("11.00"),
        t1=D("15.20"),
        t2=D("16.00"),
        reward_to_risk=D("2.5"),
        catalyst="earnings",
        headlines=(("Firm lifts guidance", "https://example.test/qneg"),),
        finnhub_actual=D("1.20"),
        finnhub_estimate=D("0.90"),
        finnhub_growth=D("0.15"),
    )
    return ReportDraft(
        session_date=date(2026, 11, 20),
        breadth50=D("31"),
        level="HALF",
        uptrend_ratio=D("13"),
        index_trend="UP",
        sector_top=("XLK",),
        sector_middle=(),
        sector_bottom=(),
        open_risk=D("250"),
        risk_budget=D("500"),
        tickets=(ticket,),
        forming=(("QFRM", "BRK", ("contraction", "dry-up")),),
        movers=(("QMOV", D("8")),),
        positions=(("QFAI", 100, D("49.99")),),
        actions=(("QFAI", "raise_stop", "tap", "49.99"),),
        shadow_tonight=2,
    )


def test_report_json_matches_the_versioned_snapshot() -> None:
    doc = build_nightly_report(_draft(), is_session=True)
    assert doc is not None
    assert doc["schema_version"] == 1
    assert doc["date"] == "2026-11-20"
    assert doc["breadth50"] == "31"
    assert doc["open_risk"] == "250"
    assert doc["risk_budget"] == "500"
    ticket = doc["tickets"][0]
    assert ticket["pivot"] == "12.40"
    assert ticket["levels"]["buy_stop"] == "12.40"
    assert ticket["levels"]["t1"] == "15.20"
    assert ticket["levels"]["reward_to_risk"] == "2.5"
    assert ticket["finnhub"]["actual"] == "1.20"
    assert ticket["finnhub"]["growth"] == "0.15"
    assert isinstance(doc["positions"][0]["qty"], int)
    assert doc["shadow_counts"] == {"tonight": 2}
    raw = dumps_nightly_report(doc)
    assert raw == SNAP.read_text(encoding="utf-8")
    assert json.loads(raw) == doc
    validate_nightly_report(doc)
    validate_nightly_report(json.loads(raw))
