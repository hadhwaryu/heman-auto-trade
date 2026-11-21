"""SPEC §16.4 schema, dedupe, and the holiday that sends nothing.

Expected import:
    scanner.core.reporting.schema.SCHEMA_VERSION
    scanner.core.reporting.schema.ReportValidationError
    scanner.core.reporting.schema.ReportDraft
    scanner.core.reporting.schema.ReportTicket
    scanner.core.reporting.schema.build_nightly_report
    scanner.core.reporting.schema.validate_nightly_report
    scanner.core.reporting.schema.report_relpath

Dedupe key is ticker + strategy + pivot, compared as Decimal, first row kept.
A holiday (``is_session=False``) returns None. ``report_relpath`` is
``reports/YYYY-MM-DD.json``. Schema version is 1. A document with a newer
version, a missing version, an unknown top-level key, a bad date, a non-enum
level or trend, a float money field, a negative shadow count, or a duplicate
dedupe key raises ReportValidationError. ``finnhub.growth`` may be null.
Empty lists are valid. Money fields are strings; qty, schema_version and
shadow counts are ints.
"""

from __future__ import annotations

import copy
from datetime import date
from decimal import Decimal

import pytest

from scanner.core.reporting.schema import (
    SCHEMA_VERSION,
    ReportDraft,
    ReportTicket,
    ReportValidationError,
    build_nightly_report,
    report_relpath,
    validate_nightly_report,
)

D = Decimal


def _ticket(**overrides: object) -> ReportTicket:
    fields: dict[str, object] = {
        "ticker": "QNEG",
        "strategy": "EP2",
        "pivot": D("12.40"),
        "tier": "High",
        "checklist": (("gap", True),),
        "confidence_total": D("80"),
        "confidence_parts": (("news", D("20")),),
        "buy_stop": D("12.40"),
        "limit": D("12.80"),
        "stop_loss": D("11"),
        "t1": D("15.20"),
        "t2": D("16"),
        "reward_to_risk": D("2.5"),
        "catalyst": "earnings",
        "headlines": (("Firm lifts guidance", "https://example.test/qneg"),),
        "finnhub_actual": D("1.20"),
        "finnhub_estimate": D("0.90"),
        "finnhub_growth": D("0.15"),
    }
    fields.update(overrides)
    return ReportTicket(**fields)  # type: ignore[arg-type]


def _draft(*tickets: ReportTicket) -> ReportDraft:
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
        tickets=tickets or (_ticket(),),
        forming=(),
        movers=(),
        positions=(),
        actions=(),
        shadow_tonight=0,
    )


def _minimal() -> dict[str, object]:
    return {
        "schema_version": 1,
        "date": "2026-11-20",
        "breadth50": "0",
        "level": "DEFENSIVE",
        "uptrend_ratio": None,
        "index_trend": "DOWN",
        "sector_thirds": {"bottom": [], "middle": [], "top": []},
        "open_risk": "0",
        "risk_budget": "0",
        "tickets": [],
        "forming": [],
        "movers": [],
        "positions": [],
        "actions": [],
        "shadow_counts": {"tonight": 0},
    }


def test_schema_version_is_1_and_the_path_is_dated() -> None:
    assert SCHEMA_VERSION == 1
    assert report_relpath(date(2026, 11, 20)) == "reports/2026-11-20.json"


def test_minimal_v1_document_validates_and_growth_may_be_null() -> None:
    validate_nightly_report(_minimal())
    doc = build_nightly_report(
        _draft(_ticket(finnhub_growth=None)),
        is_session=True,
    )
    assert doc is not None
    assert doc["tickets"][0]["finnhub"]["growth"] is None
    validate_nightly_report(doc)


def test_holiday_builds_no_report() -> None:
    assert build_nightly_report(_draft(), is_session=False) is None


def test_dedupe_keeps_the_first_ticker_strategy_pivot() -> None:
    first = _ticket(catalyst="earnings")
    second = _ticket(catalyst="news")
    doc = build_nightly_report(_draft(first, second), is_session=True)
    assert doc is not None
    assert len(doc["tickets"]) == 1
    assert doc["tickets"][0]["catalyst"] == "earnings"
    # 12.400 is the same pivot as 12.40.
    same = build_nightly_report(
        _draft(_ticket(), _ticket(pivot=D("12.400"), catalyst="news")),
        is_session=True,
    )
    assert same is not None
    assert len(same["tickets"]) == 1
    other_strategy = build_nightly_report(
        _draft(_ticket(), _ticket(strategy="DEP")),
        is_session=True,
    )
    other_pivot = build_nightly_report(
        _draft(_ticket(), _ticket(pivot=D("12.41"))),
        is_session=True,
    )
    assert other_strategy is not None and len(other_strategy["tickets"]) == 2
    assert other_pivot is not None and len(other_pivot["tickets"]) == 2


@pytest.mark.parametrize(
    "mutate",
    [
        "version",
        "missing_version",
        "unknown",
        "date",
        "level",
        "trend",
        "float_money",
        "shadow",
        "duplicate",
    ],
)
def test_invalid_report_is_rejected(mutate: str) -> None:
    doc = _minimal()
    if mutate == "version":
        doc["schema_version"] = 2
    elif mutate == "missing_version":
        del doc["schema_version"]
    elif mutate == "unknown":
        doc["extra"] = 1
    elif mutate == "date":
        doc["date"] = "2026-13-01"
    elif mutate == "level":
        doc["level"] = "half"
    elif mutate == "trend":
        doc["index_trend"] = "SIDEWAYS"
    elif mutate == "float_money":
        doc["open_risk"] = 1.5
    elif mutate == "shadow":
        doc["shadow_counts"] = {"tonight": -1}
    else:
        ticket = {
            "ticker": "QNEG",
            "strategy": "EP2",
            "pivot": "12.40",
            "tier": "High",
            "checklist": [],
            "confidence": {"total": "80"},
            "levels": {
                "buy_stop": "12.40",
                "limit": "12.80",
                "stop_loss": "11.00",
                "t1": "15.20",
                "t2": "16.00",
                "reward_to_risk": "2.5",
            },
            "catalyst": "earnings",
            "headlines": [],
            "finnhub": {"actual": "1.20", "estimate": "0.90", "growth": None},
        }
        doc["tickets"] = [ticket, copy.deepcopy(ticket)]
    with pytest.raises(ReportValidationError):
        validate_nightly_report(doc)


def test_float_pivot_is_rejected() -> None:
    with pytest.raises(TypeError):
        _ticket(pivot=12.4)  # type: ignore[arg-type]
